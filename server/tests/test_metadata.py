"""MusicBrainz enrichment: matching helpers, DB apply, API endpoints.

All MB traffic is mocked by monkeypatching ``app.metadata.mb_get`` — the
tests never hit the network and never sleep on the rate-limit throttle.
"""
from __future__ import annotations

import datetime as dt
import time
import uuid

import pytest
from sqlalchemy import select

from app import metadata as mb
from app.db import SessionLocal
from app.models import Album, Artist, Track

RG_ID = "a1b2c3d4-0000-4000-8000-000000000001"

SEARCH_RESPONSE = {
    "count": 2,
    "release-groups": [
        {
            "id": "other-rg-id-0000-0000-000000000000",
            "title": "Something Else",
            "artist-credit": [{"name": "Some Artist", "joinphrase": ""}],
            "primary-type": "Album",
            "first-release-date": "2001",
        },
        {
            "id": RG_ID,
            "title": "The Best Album",
            "artist-credit": [{"name": "Test Artist", "joinphrase": ""}],
            "primary-type": "Album",
            "first-release-date": "1997-09-29",
        },
    ],
}

RELEASE_RESPONSE = {
    "releases": [
        {
            "id": "rel-id-0000-0000",
            "title": "The Best Album",
            "date": "1997-09-29",
            "artist-credit": [{"name": "Test Artist", "joinphrase": ""}],
            "media": [
                {
                    "position": 1,
                    "format": "CD",
                    "tracks": [
                        {
                            "position": 1,
                            "title": "Track One",
                            "length": 200000,
                            "artist-credit": [{"name": "Test Artist", "joinphrase": ""}],
                            "recording": {"id": "rec-1", "title": "Track One"},
                        },
                        {
                            "position": 2,
                            "title": "Track Two (feat. Guest)",
                            "length": 210000,
                            "artist-credit": [{"name": "Test Artist", "joinphrase": ""}],
                            "recording": {"id": "rec-2", "title": "Track Two (feat. Guest)"},
                        },
                    ],
                }
            ],
        }
    ]
}


def mb_mock(monkeypatch, *, search=SEARCH_RESPONSE, release=RELEASE_RESPONSE):
    """Install a mocked mb_get routing by endpoint; returns the call log."""
    calls: list[tuple[str, dict]] = []

    def _fake_get(path, params=None):
        calls.append((path, dict(params or {})))
        if path == "release-group":
            return search
        if path == "release":
            return release
        raise AssertionError(f"unexpected MB path: {path}")

    monkeypatch.setattr(mb, "mb_get", _fake_get)
    return calls


@pytest.fixture()
def fake_mb(monkeypatch):
    """Default mocked MB responses; no network, no rate-limit sleeps."""
    return mb_mock(monkeypatch)


@pytest.fixture()
def mb_provider(monkeypatch):
    """Pin the configured source to MusicBrainz.

    Deezer is the default provider since 0.3.0, so tests exercising the
    MusicBrainz search path must pin the source explicitly (mirrors the
    ``deezer_provider`` fixture in test_metadata_deezer.py).
    """
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "metadata_provider", "musicbrainz")


_track_seq = 0


def make_album(*, artist=None, album_title="the best album",
               track_titles=("01 junk (official audio)", "02 junk (remastered)")) -> int:
    """Create artist+album+tracks rows with junk file-name titles.

    The artist defaults to a unique random name: the DB has a unique
    (artist_id, title_norm) constraint and tests reuse the same album title.
    """
    global _track_seq
    if artist is None:
        artist = f"artist {uuid.uuid4().hex[:8]}"
    db = SessionLocal()
    try:
        artist_row = db.scalar(select(Artist).where(Artist.name_norm == artist.casefold()))
        if artist_row is None:
            artist_row = Artist(name=artist.title(), name_norm=artist.casefold())
            db.add(artist_row)
            db.flush()
        album = Album(title=album_title, title_norm=album_title.casefold(),
                      artist_id=artist_row.id)
        db.add(album)
        db.flush()
        for i, t in enumerate(track_titles, start=1):
            _track_seq += 1
            db.add(Track(path=f"/music/test/{_track_seq}.wav", title=t, track_no=i,
                         album_id=album.id, duration_s=60.0))
        db.commit()
        return album.id
    finally:
        db.close()


def mark_all_processed() -> None:
    """Mark every album as enriched so the next auto-pass only sees fresh rows."""
    db = SessionLocal()
    try:
        now = dt.datetime.now(dt.timezone.utc)
        for album in db.scalars(select(Album)).all():
            album.enriched_at = now
        db.commit()
    finally:
        db.close()


# --- matching helpers -------------------------------------------------------

def test_normalize_strips_numbers_parens_and_junk():
    assert mb.normalize_title("01 - Song (Official Audio)") == "song"
    assert mb.normalize_title("Song (Remastered 2011)") == "song"
    assert mb.normalize_title("CAFE DU NORD") == "cafe du nord"  # case + accents
    assert mb.normalize_title(None) == ""


def test_similarity():
    assert mb.title_similarity("Song (Official Audio)", "song") == 1.0
    assert mb.title_similarity("nothing here", "song") < 0.5


def test_search_ranks_release_groups_by_fit(fake_mb):
    result = mb.search_release_groups("Test Artist", "The Best Album")
    assert result[0]["id"] == RG_ID
    assert result[0]["score"] >= 0.9
    assert fake_mb[0][0] == "release-group"
    query = fake_mb[0][1]["query"]
    assert 'releasegroup:"The Best Album"' in query
    assert 'artist:"Test Artist"' in query


def test_fetch_flattens_single_disc(fake_mb):
    data = mb.fetch_release_tracks(RG_ID)
    tracks = data["tracks"]
    assert [t["title"] for t in tracks] == ["Track One", "Track Two (feat. Guest)"]
    assert tracks[0]["track_no"] == 1
    assert tracks[0]["disc_no"] is None  # single-disc release → no disc noise
    assert tracks[0]["artist_name"] == "Test Artist"


# --- provider defaults (Deezer is the primary source) ------------------------

def test_default_provider_is_deezer(monkeypatch):
    """Fresh settings without HS_METADATA_PROVIDER pick Deezer."""
    from app.config import Settings

    monkeypatch.delenv("HS_METADATA_PROVIDER", raising=False)
    assert Settings().metadata_provider == "deezer"


def test_search_candidates_dispatches_to_deezer(monkeypatch):
    """With the default source, search goes to Deezer, not MusicBrainz."""
    from app import metadata_deezer
    from app.config import get_settings

    seen: list[tuple] = []
    monkeypatch.setattr(get_settings(), "metadata_provider", "deezer")

    def _fake_search(artist, title):
        seen.append((artist, title))
        return [{"id": "555", "provider": "deezer", "score": 0.9}]

    monkeypatch.setattr(metadata_deezer, "search_deezer", _fake_search)
    result = mb.search_candidates("Some Artist", "Some Album")
    assert result[0]["provider"] == "deezer"
    assert seen == [("Some Artist", "Some Album")]


def test_apply_schema_resolves_provider():
    """Omitted provider: default Deezer, legacy mb id implies MusicBrainz."""
    from app.schemas import ApplyMetadataRequest

    assert ApplyMetadataRequest(id="12345").provider == "deezer"
    assert ApplyMetadataRequest(mb_release_group_id=RG_ID).provider == "musicbrainz"
    explicit = ApplyMetadataRequest(provider="musicbrainz", mb_release_group_id=RG_ID)
    assert explicit.provider == "musicbrainz"


# --- endpoints --------------------------------------------------------------

def test_identify_endpoint_is_read_only(fake_mb, mb_provider, client, auth):
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/identify", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["album_id"] == album_id
    assert body["candidates"][0]["id"] == RG_ID
    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        assert album is not None
        assert album.title == "the best album"          # untouched
        assert album.mb_release_group_id is None
    finally:
        db.close()


def test_identify_requires_auth(client):
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/identify")
    assert r.status_code == 401


def test_identify_forbidden_for_plain_user(client, auth):
    username = f"viewer{uuid.uuid4().hex[:8]}"
    password = "***".join(["Vw-", "pw-", "Z3", "#26"])
    r = client.post("/api/admin/users",
                    json={"username": username, "password": password}, headers=auth)
    assert r.status_code == 201, r.text
    login = client.post("/api/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/identify",
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_identify_surfaces_mb_failure(monkeypatch, mb_provider, client, auth):
    def _boom(path, params=None):
        raise mb.MetadataError("MB is down")

    monkeypatch.setattr(mb, "mb_get", _boom)
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/identify", headers=auth)
    assert r.status_code == 502


def test_apply_endpoint_rewrites_db(fake_mb, client, auth):
    album_id = make_album(artist="the creators", album_title="the best album")
    r = client.post(f"/api/library/albums/{album_id}/apply-metadata",
                    json={"mb_release_group_id": RG_ID}, headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["matched_tracks"] == 2
    assert body["album"]["title"] == "The Best Album"
    assert body["album"]["year"] == 1997
    assert body["album"]["artist"] == "Test Artist"
    assert [t["title"] for t in body["album"]["tracks"]] == [
        "Track One", "Track Two (feat. Guest)",
    ]
    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        assert album is not None
        assert album.title_norm == "the best album"     # scanner convention
        assert album.mb_release_group_id == RG_ID
        assert album.enriched_at is not None
        tracks = db.scalars(select(Track).where(Track.album_id == album_id)
                            .order_by(Track.track_no)).all()
        assert [t.track_no for t in tracks] == [1, 2]
        assert db.scalar(select(Artist).where(Artist.name_norm == "the creators")) is None
    finally:
        db.close()


# --- background auto-pass ---------------------------------------------------

# Own MB responses for the pass test: the rename target (artist, title) must
# not collide with the album the apply test created.
ENRICH_RG_ID = "c3d4e5f6-0000-4000-8000-000000000003"
ENRICH_SEARCH = {
    "count": 1,
    "release-groups": [
        {
            "id": ENRICH_RG_ID,
            "title": "Greatest Hits Vol",
            "artist-credit": [{"name": "Enrich Artist", "joinphrase": ""}],
            "primary-type": "Compilation",
            "first-release-date": "2004",
        }
    ],
}
ENRICH_RELEASE = {
    "releases": [
        {
            "id": "enrich-rel-0000",
            "title": "Greatest Hits Vol",
            "date": "2004",
            "artist-credit": [{"name": "Enrich Artist", "joinphrase": ""}],
            "media": [
                {
                    "position": 1,
                    "format": "CD",
                    "tracks": [
                        {
                            "position": 1,
                            "title": "Hit One",
                            "length": 180000,
                            "artist-credit": [{"name": "Enrich Artist", "joinphrase": ""}],
                            "recording": {"id": "er-1", "title": "Hit One"},
                        },
                        {
                            "position": 2,
                            "title": "Hit Two",
                            "length": 190000,
                            "artist-credit": [{"name": "Enrich Artist", "joinphrase": ""}],
                            "recording": {"id": "er-2", "title": "Hit Two"},
                        },
                    ],
                }
            ],
        }
    ]
}


def test_enrichment_pass(monkeypatch, mb_provider):
    mark_all_processed()  # albums from earlier tests must not enter the pass
    calls = mb_mock(monkeypatch, search=ENRICH_SEARCH, release=ENRICH_RELEASE)
    good_id = make_album(album_title="Greatest Hits Vol")
    bad_id = make_album(album_title="zzzz unfindable xyzzy")

    result = mb.run_enrichment()
    assert result["started"] is True
    assert result["albums"] == 2
    assert result["enriched"] == 1
    assert result["low_confidence"] == 1
    assert len(calls) == 3  # 1 search per album + 1 release fetch

    db = SessionLocal()
    try:
        good = db.get(Album, good_id)
        assert good is not None
        assert good.title == "Greatest Hits Vol"
        assert good.mb_release_group_id == ENRICH_RG_ID
        assert good.enriched_at is not None
        bad = db.get(Album, bad_id)
        assert bad is not None
        assert bad.title == "zzzz unfindable xyzzy"  # untouched, but marked
        assert bad.enriched_at is not None
    finally:
        db.close()

    again = mb.run_enrichment()  # everything processed → nothing to do
    assert again["albums"] == 0
    assert len(calls) == 3


def test_metadata_status_endpoint(client, auth):
    r = client.get("/api/library/metadata/status", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["running"] is False
    assert "last_stats" in body
    assert isinstance(body["events"], list)


def test_metadata_run_endpoint(client, auth):
    # mark every album processed so the spawned thread does zero MB work
    mark_all_processed()
    r = client.post("/api/library/metadata/run", headers=auth)
    assert r.status_code == 200, r.text
    assert r.json() == {"started": True}
    snap = {}
    for _ in range(50):
        snap = client.get("/api/library/metadata/status", headers=auth).json()
        if not snap["running"]:
            break
        time.sleep(0.1)
    assert snap["running"] is False
    assert snap["last_run_at"] is not None