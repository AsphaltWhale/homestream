"""Deezer fallback provider: search, endpoints, DB apply, auto-pass.

All Deezer traffic is mocked by monkeypatching ``app.metadata_deezer.deezer_get``
— the tests never hit the network and never sleep on the rate-limit throttle.
The provider itself is switched by overriding the cached settings object.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app import metadata as mb
from app import metadata_deezer as dz
from app.config import get_settings
from app.db import SessionLocal
from app.models import Album, Artist, Track

from tests.test_metadata import make_album, mark_all_processed

ALBUM_ID = "14879699"

# Rename targets (artist/title) must be unique across the whole suite: artist
# rows are shared by normalized name, and (artist_id, title_norm) is unique —
# reusing test_metadata.py's "Test Artist"/"The Best Album" would collide.
SEARCH_RESPONSE = {
    "data": [
        {
            "id": 111111,
            "title": "Something Else",
            "artist": {"name": "Some Artist"},
            "record_type": "album",
        },
        {
            "id": int(ALBUM_ID),
            "title": "Deezer Best Album",
            "artist": {"name": "Deezer Artist"},
            "record_type": "album",
        },
    ]
}

ALBUM_RESPONSE = {
    "id": int(ALBUM_ID),
    "title": "Deezer Best Album",
    "release_date": "1997-06-17",
    "artist": {"name": "Deezer Artist"},
    "record_type": "album",
    "genres": {"data": [{"name": "Electronic"}, {"name": "Pop"}]},
}

TRACKS_RESPONSE = {
    "data": [
        {"track_position": 1, "disk_number": 1, "title": "Track One",
         "duration": 200, "artist": {"name": "Deezer Artist"}},
        {"track_position": 2, "disk_number": 1, "title": "Track Two (feat. Guest)",
         "duration": 210, "artist": {"name": "Deezer Artist"}},
    ]
}


def dz_mock(monkeypatch, *, search=SEARCH_RESPONSE, album=ALBUM_RESPONSE,
            tracks=TRACKS_RESPONSE):
    """Install a mocked deezer_get routing by endpoint; returns the call log."""
    calls: list[tuple[str, dict]] = []

    def _fake_get(path, params=None):
        calls.append((path, dict(params or {})))
        if path == "search/album":
            return search
        if path.endswith("/tracks"):
            return tracks
        if path.startswith("album/"):
            return album
        raise AssertionError(f"unexpected Deezer path: {path}")

    monkeypatch.setattr(dz, "deezer_get", _fake_get)
    return calls


@pytest.fixture()
def deezer_provider(monkeypatch):
    """Switch the configured provider to deezer for one test."""
    monkeypatch.setattr(get_settings(), "metadata_provider", "deezer")


# --- search ------------------------------------------------------------------

def test_deezer_search_ranks_candidates(monkeypatch):
    calls = dz_mock(monkeypatch)
    result = dz.search_deezer("Deezer Artist", "Deezer Best Album")
    assert result[0]["id"] == ALBUM_ID
    assert result[0]["provider"] == "deezer"
    assert result[0]["score"] >= 0.9
    assert calls[0][0] == "search/album"
    query = calls[0][1]["q"]
    assert 'artist:"Deezer Artist"' in query
    assert 'album:"Deezer Best Album"' in query


def test_deezer_fetch_flattens_tracks(monkeypatch):
    dz_mock(monkeypatch)
    data = dz.fetch_deezer_tracks(ALBUM_ID)
    tracks = data["tracks"]
    assert [t["title"] for t in tracks] == ["Track One", "Track Two (feat. Guest)"]
    assert tracks[0]["track_no"] == 1
    assert tracks[0]["disc_no"] is None      # single-disc album → no disc noise
    assert tracks[0]["artist_name"] == "Deezer Artist"
    assert tracks[0]["length_ms"] == 200000  # Deezer durations are in seconds
    # release dict is MusicBrainz-shaped so the shared apply logic works
    assert data["release"]["date"] == "1997-06-17"
    assert data["release"]["artist-credit"][0]["name"] == "Deezer Artist"
    assert data["release"]["genre"] == "Electronic, Pop"


# --- endpoints ---------------------------------------------------------------

def test_deezer_identify_endpoint(deezer_provider, monkeypatch, client, auth):
    dz_mock(monkeypatch)
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/identify", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["album_id"] == album_id
    assert body["candidates"][0]["id"] == ALBUM_ID
    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        assert album is not None
        assert album.title == "the best album"          # untouched
        assert album.metadata_provider is None
        assert album.mb_release_group_id is None
    finally:
        db.close()


def test_deezer_apply_rewrites_db(deezer_provider, monkeypatch, client, auth):
    dz_mock(monkeypatch)
    album_id = make_album(artist="the creators", album_title="the best album")
    r = client.post(f"/api/library/albums/{album_id}/apply-metadata",
                    json={"provider": "deezer", "id": ALBUM_ID}, headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["matched_tracks"] == 2
    assert body["album"]["title"] == "Deezer Best Album"
    assert body["album"]["year"] == 1997
    assert body["album"]["artist"] == "Deezer Artist"
    assert [t["title"] for t in body["album"]["tracks"]] == [
        "Track One", "Track Two (feat. Guest)",
    ]
    db = SessionLocal()
    try:
        album = db.get(Album, album_id)
        assert album is not None
        assert album.title_norm == "deezer best album"  # scanner convention
        assert album.metadata_provider == "deezer"
        assert album.mb_release_group_id is None        # MB-only column stays empty
        assert album.enriched_at is not None
        tracks = db.scalars(select(Track).where(Track.album_id == album_id)
                            .order_by(Track.track_no)).all()
        assert [t.track_no for t in tracks] == [1, 2]
        assert db.scalar(select(Artist).where(Artist.name_norm == "the creators")) is None
    finally:
        db.close()


def test_deezer_apply_fills_track_genres(deezer_provider, monkeypatch, client, auth):
    """Album genres fill empty track genres; existing ones are kept."""
    # Own unique mock data: reusing ALBUM_ID would collide with the rename
    # from test_deezer_apply_rewrites_db (unique artist_id + title_norm).
    dz_mock(
        monkeypatch,
        search={"data": [{"id": 777001, "title": "Genre Filler Album",
                          "artist": {"name": "Genre Filler Artist"},
                          "record_type": "album"}]},
        album={"id": 777001, "title": "Genre Filler Album",
               "release_date": "2001",
               "artist": {"name": "Genre Filler Artist"},
               "genres": {"data": [{"name": "Electronic"}, {"name": "Pop"}]}},
        tracks={"data": [
            {"track_position": 1, "disk_number": 1, "title": "Track One",
             "duration": 180, "artist": {"name": "Genre Filler Artist"}},
            {"track_position": 2, "disk_number": 1, "title": "Track Two",
             "duration": 190, "artist": {"name": "Genre Filler Artist"}},
        ]},
    )
    album_id = make_album(artist="genre filler", album_title="genre filler album",
                          track_titles=("Track One", "Track Two"))
    db = SessionLocal()
    try:
        tracks = db.scalars(select(Track).where(Track.album_id == album_id)
                            .order_by(Track.track_no)).all()
        assert tracks[0].genre is None and tracks[1].genre is None
        tracks[0].genre = "Existing Genre"   # must survive the apply
        db.commit()
    finally:
        db.close()
    r = client.post(f"/api/library/albums/{album_id}/apply-metadata",
                    json={"provider": "deezer", "id": "777001"}, headers=auth)
    assert r.status_code == 200, r.text
    db = SessionLocal()
    try:
        tracks = db.scalars(select(Track).where(Track.album_id == album_id)
                            .order_by(Track.track_no)).all()
        assert tracks[0].genre == "Existing Genre"
        assert tracks[1].genre == "Electronic, Pop"   # Deezer genres joined
    finally:
        db.close()


def test_apply_requires_an_id(client, auth):
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/apply-metadata",
                    json={}, headers=auth)
    assert r.status_code == 422
    r = client.post(f"/api/library/albums/{album_id}/apply-metadata",
                    json={"provider": "deezer"}, headers=auth)
    assert r.status_code == 422


def test_legacy_mb_id_rejected_with_deezer_provider(client, auth):
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/apply-metadata",
                    json={"provider": "deezer",
                          "mb_release_group_id": "a1b2c3d4-0000-4000-8000-000000000001"},
                    headers=auth)
    assert r.status_code == 422


def test_unknown_provider_returns_502(monkeypatch, client, auth):
    monkeypatch.setattr(get_settings(), "metadata_provider", "lastfm")
    album_id = make_album()
    r = client.post(f"/api/library/albums/{album_id}/identify", headers=auth)
    assert r.status_code == 502


# --- background auto-pass ----------------------------------------------------

# Unique rename targets again — the MB enrichment test owns
# "Enrich Artist"/"Greatest Hits Vol" in the shared test database.
ENRICH_ALBUM_ID = "43197211"
ENRICH_SEARCH = {
    "data": [
        {
            "id": int(ENRICH_ALBUM_ID),
            "title": "Deezer Greatest Hits",
            "artist": {"name": "Deezer Enrich Artist"},
            "record_type": "compilation",
        }
    ]
}
ENRICH_ALBUM = {
    "id": int(ENRICH_ALBUM_ID),
    "title": "Deezer Greatest Hits",
    "release_date": "2004",
    "artist": {"name": "Deezer Enrich Artist"},
}
ENRICH_TRACKS = {
    "data": [
        {"track_position": 1, "disk_number": 1, "title": "Hit One",
         "duration": 180, "artist": {"name": "Deezer Enrich Artist"}},
        {"track_position": 2, "disk_number": 1, "title": "Hit Two",
         "duration": 190, "artist": {"name": "Deezer Enrich Artist"}},
    ]
}


def test_enrichment_pass_deezer(deezer_provider, monkeypatch):
    mark_all_processed()  # albums from earlier tests must not enter the pass
    calls = dz_mock(monkeypatch, search=ENRICH_SEARCH, album=ENRICH_ALBUM,
                    tracks=ENRICH_TRACKS)
    good_id = make_album(album_title="Deezer Greatest Hits")
    bad_id = make_album(album_title="zzzz unfindable xyzzy")

    result = mb.run_enrichment()
    assert result["started"] is True
    assert result["albums"] == 2
    assert result["enriched"] == 1
    assert result["low_confidence"] == 1
    # 1 search per album + album & tracklist fetch for the confident match
    assert len(calls) == 4

    db = SessionLocal()
    try:
        good = db.get(Album, good_id)
        assert good is not None
        assert good.title == "Deezer Greatest Hits"
        assert good.metadata_provider == "deezer"
        assert good.enriched_at is not None
        bad = db.get(Album, bad_id)
        assert bad is not None
        assert bad.title == "zzzz unfindable xyzzy"  # untouched, but marked
        assert bad.enriched_at is not None
    finally:
        db.close()
