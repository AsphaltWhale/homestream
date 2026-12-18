"""M7 smart playlists and radio: computed queries + genre support.

The seeded library is created and removed inside each test (test_api's
rescan tests prune tracks whose files don't exist, so seeded rows must not
outlive the test that created them).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Album, Artist, PlayHistory, Track

# --- seeding helpers ---------------------------------------------------------

ROCKER = "Smart Rocker"
OTHER = "Smart Other"
JAZZ = "Smart Jazz"


def _naive_utc(delta: timedelta = timedelta(0)) -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) - delta


def seed_library(db) -> dict:
    """Two-rock-artist library with genres, years and known track ids.

    s1-s3: Smart Rocker / Smart Album One (1995), genre SmartRock
    s4:    Smart Rocker / Smart Album Two (2005), genre SmartRock
    s5:    Smart Other  / Smart Other Album,      genre SmartRock
    s6:    Smart Jazz   / Smart Jazz Album,       genre SmartJazz
    """
    ids: dict = {}

    def artist(name: str) -> Artist:
        a = Artist(name=name, name_norm=name.casefold())
        db.add(a)
        db.flush()
        return a

    def album(title: str, a: Artist, year: int | None) -> Album:
        al = Album(title=title, title_norm=title.casefold(), artist_id=a.id, year=year)
        db.add(al)
        db.flush()
        return al

    def track(key: str, title: str, a: Artist, al: Album, genre: str,
              added: datetime | None = None) -> Track:
        t = Track(
            path=f"smart://{key}", title=title, artist_id=a.id, album_id=al.id,
            genre=genre, duration_s=100.0,
        )
        if added is not None:
            t.added_at = added
        db.add(t)
        db.flush()
        ids[key] = t.id
        return t

    rocker, other, jazz = artist(ROCKER), artist(OTHER), artist(JAZZ)
    alb1 = album("Smart Album One", rocker, 1995)
    alb2 = album("Smart Album Two", rocker, 2005)
    alb3 = album("Smart Other Album", other, 2000)
    alb4 = album("Smart Jazz Album", jazz, 2000)
    track("s1", "Smart One", rocker, alb1, "SmartRock")
    track("s2", "Smart Two", rocker, alb1, "SmartRock")
    track("s3", "Smart Three", rocker, alb1, "SmartRock")
    track("s4", "Smart Four", rocker, alb2, "SmartRock")
    track("s5", "Smart Five", other, alb3, "SmartRock")
    track("s6", "Smart Six", jazz, alb4, "SmartJazz")
    db.commit()
    return ids


def cleanup_library(db, ids: dict) -> None:
    db.execute(PlayHistory.__table__.delete().where(PlayHistory.track_id.in_(ids.values())))
    db.execute(Track.__table__.delete().where(Track.id.in_(ids.values())))
    db.execute(Album.__table__.delete().where(Album.title_norm.like("smart %")))
    db.execute(Artist.__table__.delete().where(Artist.name_norm.in_(
        [ROCKER.casefold(), OTHER.casefold(), JAZZ.casefold()])))
    db.commit()


@pytest.fixture()
def lib():
    db = SessionLocal()
    try:
        ids = seed_library(db)
    finally:
        db.close()
    yield ids
    db = SessionLocal()
    try:
        cleanup_library(db, ids)
    finally:
        db.close()


def _ids(body: dict) -> list[int]:
    return [it["id"] for it in body["items"]]


# --- genres ------------------------------------------------------------------

def test_genres_list(client, auth, lib):
    r = client.get("/api/smart/genres", headers=auth)
    assert r.status_code == 200
    genres = {g["genre"]: g["count"] for g in r.json()["items"]}
    assert genres.get("smartrock", 0) >= 5   # case-insensitive grouping
    assert genres.get("smartjazz", 0) >= 1


def test_decades_list(client, auth, lib):
    r = client.get("/api/smart/decades", headers=auth)
    assert r.status_code == 200
    decades = {d["decade"]: d["count"] for d in r.json()["items"]}
    assert decades.get(1990, 0) >= 3   # 1995 album (s1-s3)
    assert decades.get(2000, 0) >= 3   # 2000/2005 albums (s4-s6)


# --- smart track queries -----------------------------------------------------

def test_smart_genre_filter(client, auth, lib):
    r = client.get(
        "/api/smart/tracks", params={"kind": "genre", "genre": "smartrock"}, headers=auth
    )
    assert r.status_code == 200, r.text
    got = _ids(r.json())
    assert {lib[k] for k in ("s1", "s2", "s3", "s4", "s5")} <= set(got)
    assert lib["s6"] not in got               # different genre
    # missing genre parameter is a validation error
    r2 = client.get("/api/smart/tracks", params={"kind": "genre"}, headers=auth)
    assert r2.status_code == 422


def test_smart_decade(client, auth, lib):
    r = client.get(
        "/api/smart/tracks", params={"kind": "decade", "decade": 1990}, headers=auth
    )
    assert r.status_code == 200, r.text
    got = set(_ids(r.json()))
    assert {lib["s1"], lib["s2"], lib["s3"]} <= got   # 1995 album
    assert lib["s4"] not in got                        # 2005 album
    r2 = client.get("/api/smart/tracks", params={"kind": "decade"}, headers=auth)
    assert r2.status_code == 422


def test_smart_new_ordering(client, auth):
    """kind=new follows added_at, newest first (explicit timestamps here)."""
    db = SessionLocal()
    try:
        old = Track(path="smart://new-old", title="Smart New Old",
                    added_at=_naive_utc(timedelta(hours=2)))
        new = Track(path="smart://new-new", title="Smart New New",
                    added_at=_naive_utc(timedelta(hours=1)))
        db.add_all([old, new])
        db.commit()
        old_id, new_id = old.id, new.id
    finally:
        db.close()
    try:
        r = client.get("/api/smart/tracks", params={"kind": "new", "limit": 500},
                       headers=auth)
        assert r.status_code == 200
        got = _ids(r.json())
        assert new_id in got and old_id in got
        assert got.index(new_id) < got.index(old_id)
    finally:
        db = SessionLocal()
        db.execute(Track.__table__.delete().where(Track.id.in_([old_id, new_id])))
        db.commit()
        db.close()


def test_smart_recent_and_frequent(client, auth, lib):
    """recent/frequent read the user's play history; days filters the window."""
    admin_id = client.get("/api/auth/me", headers=auth).json()["id"]

    db = SessionLocal()
    try:
        # s1: one recent play; s2: two older plays; s3: one very old play
        db.add_all([
            PlayHistory(user_id=admin_id, track_id=lib["s1"],
                        played_at=_naive_utc(timedelta(hours=1))),
            PlayHistory(user_id=admin_id, track_id=lib["s2"],
                        played_at=_naive_utc(timedelta(hours=5))),
            PlayHistory(user_id=admin_id, track_id=lib["s2"],
                        played_at=_naive_utc(timedelta(hours=6))),
            PlayHistory(user_id=admin_id, track_id=lib["s3"],
                        played_at=_naive_utc(timedelta(days=400))),
        ])
        db.commit()
    finally:
        db.close()
    try:
        r = client.get("/api/smart/tracks", params={"kind": "recent"}, headers=auth)
        assert r.status_code == 200
        got = _ids(r.json())
        assert got[0] == lib["s1"]                  # newest last-play first
        assert got.index(lib["s2"]) < got.index(lib["s3"])
        assert "played_at" in r.json()["items"][0]

        r = client.get("/api/smart/tracks", params={"kind": "frequent"}, headers=auth)
        got = _ids(r.json())
        assert got.index(lib["s2"]) < got.index(lib["s1"])  # 2 plays > 1
        assert r.json()["items"][0]["plays"] >= 2

        # the 400-day-old play falls outside a 30-day window
        r = client.get("/api/smart/tracks",
                       params={"kind": "frequent", "days": 30}, headers=auth)
        assert lib["s3"] not in _ids(r.json())
        r = client.get("/api/smart/tracks",
                       params={"kind": "frequent", "days": 730}, headers=auth)
        assert lib["s3"] in _ids(r.json())
    finally:
        db = SessionLocal()
        db.execute(PlayHistory.__table__.delete().where(
            PlayHistory.track_id.in_([lib["s1"], lib["s2"], lib["s3"]])))
        db.commit()
        db.close()


def test_smart_random_and_validation(client, auth, lib):
    r = client.get("/api/smart/tracks",
                   params={"kind": "random", "limit": 5}, headers=auth)
    assert r.status_code == 200
    assert len(r.json()["items"]) <= 5

    assert client.get("/api/smart/tracks", params={"kind": "bogus"},
                      headers=auth).status_code == 422
    assert client.get("/api/smart/tracks").status_code == 401  # auth required


def test_smart_scoped_per_user(client, auth, lib):
    """A user without play history gets an empty recent/frequent selection."""
    username = "smart_probe"
    password = "***" + "probe-pw"
    r = client.post("/api/admin/users",
                    json={"username": username, "password": password, "role": "user"},
                    headers=auth)
    assert r.status_code == 201, r.text
    try:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200
        probe_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
        assert client.get("/api/smart/tracks", params={"kind": "recent"},
                          headers=probe_auth).json()["items"] == []
        assert client.get("/api/smart/tracks", params={"kind": "frequent"},
                          headers=probe_auth).json()["items"] == []
    finally:
        r = client.get("/api/admin/users", headers=auth)
        for u in r.json()["items"]:
            if u["username"] == username:
                client.delete(f"/api/admin/users/{u['id']}", headers=auth)


# --- radio --------------------------------------------------------------------

def test_radio_from_track(client, auth, lib):
    """Queue: seed → same album → rest of artist → same genre → random."""
    r = client.get("/api/smart/radio", params={"track_id": lib["s1"], "limit": 200},
                   headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["seed"]["id"] == lib["s1"]
    got = _ids(body)
    assert len(got) == len(set(got))               # no duplicates
    assert got[0] == lib["s1"]
    assert set(got[1:3]) == {lib["s2"], lib["s3"]}  # album group (shuffled)
    assert got[3] == lib["s4"]                      # artist group = only s4 left
    # same-genre other artist comes before the random filler
    assert got.index(lib["s5"]) < got.index(lib["s6"])


def test_radio_from_artist(client, auth, lib):
    r = client.get("/api/smart/radio",
                   params={"artist_id": _artist_id(ROCKER), "limit": 100},
                   headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["seed"] is None
    got = _ids(body)
    # first group: all four Smart Rocker tracks, before anyone else
    assert set(got[:4]) == {lib["s1"], lib["s2"], lib["s3"], lib["s4"]}
    assert len(got) == len(set(got))


def test_radio_from_album(client, auth, lib):
    db = SessionLocal()
    try:
        alb = db.scalar(select(Album).where(Album.title_norm == "smart album one"))
    finally:
        db.close()
    r = client.get("/api/smart/radio", params={"album_id": alb.id, "limit": 100},
                   headers=auth)
    assert r.status_code == 200, r.text
    got = _ids(r.json())
    assert set(got[:3]) == {lib["s1"], lib["s2"], lib["s3"]}  # album first
    assert lib["s4"] in got                                       # artist follows


def _artist_id(name: str) -> int:
    db = SessionLocal()
    try:
        return db.scalar(select(Artist.id).where(Artist.name == name))
    finally:
        db.close()


def test_radio_validation(client, auth, lib):
    assert client.get("/api/smart/radio", headers=auth).status_code == 422
    assert client.get("/api/smart/radio", params={"track_id": 999_999},
                      headers=auth).status_code == 404
    assert client.get("/api/smart/radio", params={"artist_id": 999_999},
                      headers=auth).status_code == 404
    assert client.get("/api/smart/radio").status_code == 401  # auth required


# --- scanner genre support ----------------------------------------------------

def _read_tags_with(monkeypatch, tmp_path, name, tags):
    """Run read_tags() against a fake mutagen file carrying ``tags``.

    ``tags`` is whatever mutagen would hand back for the format under test:
    an ID3 frame container for MP3, a plain dict for Vorbis comments.
    """
    from app import scanner

    class FakeInfo:
        length = 1.0
        bitrate = 0
        sample_rate = 0
        codec = ""

    class FakeFile:
        info = FakeInfo()
        pictures = None

        def __init__(self):
            self.tags = tags

    monkeypatch.setattr(scanner, "MutagenFile", lambda path, easy=False: FakeFile())
    return scanner.read_tags(tmp_path / name)


def test_read_tags_extracts_genre_id3(monkeypatch, tmp_path):
    """Real MP3 path: mutagen exposes ID3 frame objects keyed by frame ID.

    The scanner opens files with easy=False, so an MP3's tags are ID3 frames
    (TCON/TIT2/…), not a lowercase "genre" key — this is the shape that
    actually occurs on disk, and _tag_value must unwrap the frame's .text.
    """
    from mutagen.id3 import ID3, TCON, TIT2

    id3 = ID3()  # a real mutagen tag container, keyed by frame ID
    id3.add(TCON(encoding=0, text=["Rock"]))
    id3.add(TIT2(encoding=0, text="Some Title"))
    meta = _read_tags_with(monkeypatch, tmp_path, "x.mp3", id3)
    assert meta["genre"] == "Rock"
    assert meta["title"] == "Some Title"


def test_read_tags_extracts_genre_vorbis(monkeypatch, tmp_path):
    """FLAC/OGG/Opus path: Vorbis comments use lowercase keys, list values."""
    meta = _read_tags_with(
        monkeypatch, tmp_path, "x.flac", {"genre": ["Ambient"], "title": ["Vorbis Title"]}
    )
    assert meta["genre"] == "Ambient"
    assert meta["title"] == "Vorbis Title"


def test_scan_paths_stores_genre(monkeypatch, tmp_path):
    """scan_paths persists the genre reported by read_tags."""
    from app import scanner
    from tests.conftest import make_wav

    wav = make_wav(tmp_path / "genre_probe.wav")
    meta = {
        "title": "Genre Probe", "artist": "Genre Probe Artist",
        "album": "Genre Probe Album", "year": None,
        "track_no": None, "disc_no": None, "duration_s": 0.1,
        "bitrate": 0, "sample_rate": 0, "codec": "wav", "has_cover": False,
        "genre": "Ambient",
    }
    monkeypatch.setattr(scanner, "read_tags", lambda path: dict(meta))
    db = SessionLocal()
    try:
        stats = scanner.scan_paths(db, [wav])
        assert stats["added"] == 1
        t = db.scalar(select(Track).where(Track.path == scanner._norm_path(wav)))
        assert t is not None and t.genre == "Ambient"
        track_id = t.id
    finally:
        # scan_paths committed; remove the rows explicitly
        db.execute(Track.__table__.delete().where(Track.id == track_id))
        db.execute(Album.__table__.delete().where(Album.title_norm == "genre probe album"))
        db.execute(Artist.__table__.delete().where(Artist.name_norm == "genre probe artist"))
        db.commit()
        db.close()