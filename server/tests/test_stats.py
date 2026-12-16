"""M6 listening stats: play recording + dedup, history/summary/top endpoints.

Plays are recorded by the streaming endpoints themselves, so these tests
drive /api/stream/... and then read the stats endpoints. Assertions are
delta-based and use a dedicated uploaded track, so they don't depend on
test execution order. Artist/album rows are seeded directly via the DB
(and removed again in teardown) because the scanner only creates them
from file tags.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from .conftest import make_wav

STAGING = Path(__file__).resolve().parent.parent / ".pytest_tmp" / "staging"
STAGING.mkdir(parents=True, exist_ok=True)

ANDROID_UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) ExoPlayerTest/1.0"}


@pytest.fixture(scope="session")
def stats_track(client, auth, music_dir) -> dict:
    """Upload + scan one dedicated wav used by the stats tests."""
    wav = make_wav(STAGING / "stats_track.wav", seconds=0.5)
    with open(wav, "rb") as fh:
        r = client.post(
            "/api/upload",
            files=[("files", ("stats_track.wav", fh, "audio/wav"))],
            headers=auth,
        )
    assert r.status_code == 200, r.text
    r = client.get("/api/library/tracks", params={"search": "stats_track"}, headers=auth)
    items = r.json()["items"]
    assert len(items) == 1, items
    return items[0]


def _plays_of(client, auth, track_id: int) -> list[dict]:
    """History entries for one track (newest first)."""
    r = client.get("/api/history", params={"limit": 200}, headers=auth)
    assert r.status_code == 200
    body = r.json()
    return [it for it in body["items"] if it["id"] == track_id]


@pytest.fixture
def no_dedup(monkeypatch):
    """Disable the anti-spam dedup window for the duration of a test."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "play_dedup_s", 0)


def test_history_requires_auth(client):
    assert client.get("/api/history").status_code == 401


def test_original_records_play_and_dedups(client, auth, stats_track, monkeypatch):
    from app.config import get_settings

    tid = stats_track["id"]
    settings = get_settings()
    monkeypatch.setattr(settings, "play_dedup_s", 3600)

    before = len(_plays_of(client, auth, tid))
    # a full request plus a Range re-request within the window => one play
    assert (
        client.get(
            f"/api/stream/{tid}/original", headers={**auth, **ANDROID_UA}
        ).status_code
        == 200
    )
    assert client.get(
        f"/api/stream/{tid}/original",
        headers={**auth, **ANDROID_UA, "Range": "bytes=0-1023"},
    ).status_code == 206
    after = _plays_of(client, auth, tid)
    assert len(after) == before + 1
    play = after[0]
    assert play["source"] == "original"
    assert play["client"] == "android"  # ExoPlayer UA
    assert play["played_at"].endswith("Z")

    # window elapsed (dedup off) => the next request counts again
    monkeypatch.setattr(settings, "play_dedup_s", 0)
    assert client.get(f"/api/stream/{tid}/original", headers=auth).status_code == 200
    after2 = _plays_of(client, auth, tid)
    assert len(after2) == before + 2
    assert after2[0]["client"] == "web"  # default TestClient UA


def test_hls_master_records_play(client, auth, stats_track, no_dedup):
    tid = stats_track["id"]
    before = len(_plays_of(client, auth, tid))
    r = client.get(f"/api/stream/{tid}/hls/master.m3u8", headers=auth)
    assert r.status_code == 200
    after = _plays_of(client, auth, tid)
    assert len(after) == before + 1
    assert after[0]["source"] == "hls"


def test_history_pagination(client, auth):
    r = client.get("/api/history", params={"limit": 1}, headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) <= 1
    assert body["total"] >= len(body["items"])
    r2 = client.get("/api/history", params={"limit": 10, "offset": 10_000}, headers=auth)
    assert r2.status_code == 200
    assert r2.json()["items"] == []


def test_summary(client, auth, stats_track, no_dedup):
    tid = stats_track["id"]

    def _all() -> dict:
        r = client.get("/api/stats/summary", headers=auth)
        assert r.status_code == 200
        return r.json()

    before = _all()
    assert client.get(f"/api/stream/{tid}/original", headers=auth).status_code == 200
    after = _all()
    assert after["plays"] == before["plays"] + 1
    assert after["listening_s"] >= before["listening_s"] + stats_track["duration_s"] - 0.01
    assert after["unique_tracks"] >= 1  # replaying the same track doesn't add a new one

    # daily breakdown within the last year must contain today (UTC)
    r = client.get("/api/stats/summary", params={"days": 365}, headers=auth)
    assert r.status_code == 200
    daily = r.json()["daily"]
    today = datetime.now(timezone.utc).date().isoformat()
    assert any(d["date"] == today and d["plays"] >= 1 for d in daily)


def test_top_tracks_artists_albums(client, auth, stats_track, no_dedup):
    from app.db import SessionLocal
    from app.models import Album, Artist, PlayHistory, Track, User

    tid = stats_track["id"]
    admin_id = client.get("/api/auth/me", headers=auth).json()["id"]

    assert client.get(f"/api/stream/{tid}/original", headers=auth).status_code == 200

    # tracks: our dedicated track must show up with plays >= 1
    r = client.get("/api/stats/top", params={"kind": "tracks", "limit": 50}, headers=auth)
    assert r.status_code == 200
    items = r.json()["items"]
    mine = [it for it in items if it["id"] == tid]
    assert mine and mine[0]["plays"] >= 1
    assert items == sorted(items, key=lambda it: -it["plays"])

    # artists/albums: seed rows directly (scanner wouldn't create them
    # from an untagged wav) and clean them up afterwards
    with SessionLocal() as s:
        artist = Artist(name="Stats Test Artist", name_norm="stats test artist")
        s.add(artist)
        s.flush()
        album = Album(title="Stats Test Album", title_norm="stats test album", artist_id=artist.id)
        s.add(album)
        s.flush()
        seeded = Track(
            title="Stats Seeded Track",
            path="seeded://stats-test-track",
            artist_id=artist.id,
            album_id=album.id,
            duration_s=100.0,
        )
        s.add(seeded)
        s.flush()
        s.add(
            PlayHistory(
                user_id=admin_id,
                track_id=seeded.id,
                played_at=datetime.now(timezone.utc).replace(tzinfo=None),
                source="original",
                client="web",
            )
        )
        s.commit()
        seeded_id = seeded.id

    try:
        r = client.get(
            "/api/stats/top", params={"kind": "artists", "limit": 50}, headers=auth
        )
        assert r.status_code == 200
        artists = r.json()["items"]
        assert any(a["name"] == "Stats Test Artist" and a["plays"] >= 1 for a in artists)

        r = client.get(
            "/api/stats/top", params={"kind": "albums", "limit": 50}, headers=auth
        )
        assert r.status_code == 200
        albums = r.json()["items"]
        assert any(a["title"] == "Stats Test Album" and a["plays"] >= 1 for a in albums)
    finally:
        with SessionLocal() as s:
            s.query(PlayHistory).filter(PlayHistory.track_id == seeded_id).delete()
            s.query(Track).filter(Track.id == seeded_id).delete()
            s.query(Album).filter(Album.title == "Stats Test Album").delete()
            s.query(Artist).filter(Artist.name == "Stats Test Artist").delete()
            s.commit()

    # invalid kind is rejected
    assert (
        client.get("/api/stats/top", params={"kind": "bogus"}, headers=auth).status_code
        == 422
    )


def test_stats_scoped_per_user(client, auth, stats_track, no_dedup):
    """Each user only sees their own plays."""
    tid = stats_track["id"]
    username = "stats_probe"
    password = "***" + "probe-pw"

    r = client.post(
        "/api/admin/users",
        json={"username": username, "password": password, "role": "user"},
        headers=auth,
    )
    assert r.status_code == 201, r.text
    try:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        probe_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}

        # admin plays the track ...
        assert client.get(f"/api/stream/{tid}/original", headers=auth).status_code == 200
        # ... the probe user sees an empty history ...
        r = client.get("/api/history", params={"limit": 200}, headers=probe_auth)
        assert r.status_code == 200
        assert r.json()["total"] == 0
        # ... until they play it themselves
        assert client.get(f"/api/stream/{tid}/original", headers=probe_auth).status_code == 200
        r = client.get("/api/history", params={"limit": 200}, headers=probe_auth)
        items = r.json()["items"]
        assert len(items) == 1 and items[0]["id"] == tid
    finally:
        r = client.get("/api/admin/users", headers=auth)
        for u in r.json()["items"]:
            if u["username"] == username:
                assert (
                    client.delete(f"/api/admin/users/{u['id']}", headers=auth).status_code
                    == 204
                )