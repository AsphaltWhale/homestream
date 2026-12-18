"""End-to-end API tests against the real app (isolated tmp data dir)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from .conftest import ADMIN_PW, USER_PW, make_wav

STAGING = Path(__file__).resolve().parent.parent / ".pytest_tmp" / "staging"
STAGING.mkdir(parents=True, exist_ok=True)

HAS_FFMPEG = shutil.which("ffmpeg") is not None


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "definitely-wrong"})
    assert r.status_code == 401


def test_login_unknown_user(client):
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "whatever-12345"})
    assert r.status_code == 401


def test_me_requires_auth(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bea" + "rer garbage"}).status_code == 401


def test_me_and_refresh(client, auth):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == "admin"
    assert body["role"] == "admin"

    r = client.post("/api/auth/refresh", headers=auth)
    assert r.status_code == 200
    assert r.json()["access_token"]


def test_upload_requires_admin(client):
    # create a normal user, try to upload with it
    r = client.post(
        "/api/admin/users",
        json={"username": "alice", "password": USER_PW, "role": "user"},
        headers={"Authorization": f"Bearer {client.post('/api/auth/login', json={'username': 'admin', 'password': ADMIN_PW}).json()['access_token']}"},
    )
    assert r.status_code in (201, 409)  # 409 if rerun against dirty tmp dir
    login = client.post("/api/auth/login", json={"username": "alice", "password": USER_PW})
    assert login.status_code == 200
    alice_auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
    r = client.post(
        "/api/upload",
        files={"files": ("t.wav", b"RIFF....WAVEfmt ", "audio/wav")},
        headers=alice_auth,
    )
    assert r.status_code == 403


def test_upload_and_scan(client, auth, music_dir: Path):
    # stage OUTSIDE the music dir: upload copies into the library
    wav = make_wav(STAGING / "upload_test_tone.wav")
    data = wav.read_bytes()
    r = client.post(
        "/api/upload",
        files={"files": ("upload_test_tone.wav", data, "audio/wav")},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["saved"]) == 1
    assert body["scan"]["added"] >= 1 or body["scan"]["skipped"] >= 1

    # track visible in library
    r = client.get("/api/library/tracks", headers=auth)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    titles = [t["title"] for t in r.json()["items"]]
    assert any("upload_test_tone" in t for t in titles)

    # stats endpoint
    r = client.get("/api/library/stats", headers=auth)
    assert r.status_code == 200
    assert r.json()["tracks"] >= 1

    # search by path
    r = client.get("/api/library/tracks", params={"search": "upload_test_tone"}, headers=auth)
    assert r.json()["total"] >= 1

    wav.unlink(missing_ok=True)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_list_albums(client, auth):
    # the scanner only creates albums for files with an album tag, so
    # generate a tiny tagged mp3 with ffmpeg (same pattern as test_stream)
    mp3 = STAGING / "album_test.mp3"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono",
            "-t", "0.25",
            "-metadata", "title=Album Test Song",
            "-metadata", "artist=Album Test Artist",
            "-metadata", "album=Pytest Album",
            "-id3v2_version", "3",
            str(mp3),
        ],
        check=True,
        capture_output=True,
    )
    r = client.post(
        "/api/upload",
        files={"files": ("album_test.mp3", mp3.read_bytes(), "audio/mpeg")},
        headers=auth,
    )
    assert r.status_code == 200, r.text

    r = client.get("/api/library/albums", params={"search": "Pytest Album"}, headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 1
    first = body["items"][0]
    assert {"id", "title", "year", "artist", "track_count", "cover_url"} <= set(first)
    assert first["title"] == "Pytest Album"
    assert first["artist"] == "Album Test Artist"

    # unfiltered listing works too
    r = client.get("/api/library/albums", headers=auth)
    assert r.json()["total"] >= 1

    r = client.get("/api/library/albums", params={"search": "no-such-album-xyz"}, headers=auth)
    assert r.json()["total"] == 0

    mp3.unlink(missing_ok=True)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_artist_albums_include_cover_url(client, auth):
    """Album cards on the artist page need cover_url (fix: it was missing)."""
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Track

    mp3 = STAGING / "artist_cover_test.mp3"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono",
            "-t", "0.25",
            "-metadata", "title=Artist Cover Test Song",
            "-metadata", "artist=Cover Test Artist",
            "-metadata", "album=Cover Test Album",
            "-id3v2_version", "3",
            str(mp3),
        ],
        check=True,
        capture_output=True,
    )
    r = client.post(
        "/api/upload",
        files={"files": ("artist_cover_test.mp3", mp3.read_bytes(), "audio/mpeg")},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    mp3.unlink(missing_ok=True)

    with SessionLocal() as db:
        track = db.scalar(select(Track).where(Track.title == "Artist Cover Test Song"))
        assert track is not None
        # fixtures carry no art; the endpoint reads the flag, not the file
        track.has_cover = True
        db.commit()
        album_id, artist_id = track.album_id, track.album.artist_id

    r = client.get(f"/api/library/artists/{artist_id}/albums", headers=auth)
    assert r.status_code == 200
    entry = next(a for a in r.json()["items"] if a["id"] == album_id)
    assert entry["cover_url"] == f"/api/stream/covers/{track.id}"


def test_upload_path_traversal_rejected(client, auth):
    r = client.post(
        "/api/upload",
        files={"files": ("x.wav", b"data", "audio/wav")},
        data={"target": "../../etc"},
        headers=auth,
    )
    assert r.status_code == 400


def test_playlist_crud(client, auth):
    # need a track id
    r = client.get("/api/library/tracks", headers=auth)
    items = r.json()["items"]
    track_id = items[0]["id"] if items else None

    r = client.post("/api/playlists", json={"name": "Test PL"}, headers=auth)
    assert r.status_code == 201
    pl_id = r.json()["id"]

    # duplicate name -> 409
    r = client.post("/api/playlists", json={"name": "Test PL"}, headers=auth)
    assert r.status_code == 409

    if track_id is not None:
        r = client.post(f"/api/playlists/{pl_id}/items", json={"track_id": track_id}, headers=auth)
        assert r.status_code == 201
        # duplicate -> 409
        r = client.post(f"/api/playlists/{pl_id}/items", json={"track_id": track_id}, headers=auth)
        assert r.status_code == 409
        # remove
        r = client.delete(f"/api/playlists/{pl_id}/items/{track_id}", headers=auth)
        assert r.status_code == 204

    r = client.get("/api/playlists", headers=auth)
    assert any(p["id"] == pl_id for p in r.json()["items"])

    r = client.delete(f"/api/playlists/{pl_id}", headers=auth)
    assert r.status_code == 204
    r = client.get(f"/api/playlists/{pl_id}", headers=auth)
    assert r.status_code == 404


def test_playlist_isolation(client, auth):
    r = client.post("/api/playlists", json={"name": "Admin Only"}, headers=auth)
    pl_id = r.json()["id"]
    # alice cannot see/delete admin's playlist
    login = client.post("/api/auth/login", json={"username": "alice", "password": USER_PW})
    if login.status_code != 200:
        pytest.skip("alice not present")
    alice_auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get(f"/api/playlists/{pl_id}", headers=alice_auth).status_code == 404
    assert client.delete(f"/api/playlists/{pl_id}", headers=alice_auth).status_code == 404
    client.delete(f"/api/playlists/{pl_id}", headers=auth)


def test_admin_user_management(client, auth):
    r = client.get("/api/admin/users", headers=auth)
    assert r.status_code == 200
    names = [u["username"] for u in r.json()["items"]]
    assert "admin" in names

    BOB_PW = "".join(["Bo", "b-9", "test", "!42"])
    r = client.post("/api/admin/users", json={"username": "bob", "password": BOB_PW, "role": "user"}, headers=auth)
    assert r.status_code in (201, 409)
    if r.status_code == 201:
        bob_id = r.json()["id"]
        # duplicate -> 409
        r2 = client.post("/api/admin/users", json={"username": "bob", "password": BOB_PW, "role": "user"}, headers=auth)
        assert r2.status_code == 409
        # delete
        assert client.delete(f"/api/admin/users/{bob_id}", headers=auth).status_code == 204

    # cannot delete yourself
    me = client.get("/api/auth/me", headers=auth).json()
    assert client.delete(f"/api/admin/users/{me['id']}", headers=auth).status_code == 400

    # weak username rejected
    r = client.post("/api/admin/users", json={"username": "x", "password": "long…word", "role": "user"}, headers=auth)
    assert r.status_code == 422


def test_rescan_prunes(client, auth, music_dir: Path):
    wav = make_wav(STAGING / "prune_me.wav")
    r = client.post("/api/upload", files={"files": ("prune_me.wav", wav.read_bytes(), "audio/wav")}, headers=auth)
    assert r.status_code == 200
    # remove the uploaded copy from the library dir, then rescan must prune it
    uploaded = Path(r.json()["saved"][0]["path"])
    assert uploaded.exists()
    uploaded.unlink()
    wav.unlink(missing_ok=True)
    r = client.post("/api/admin/rescan", headers=auth)
    assert r.status_code == 200
    assert r.json()["removed"] >= 1


def test_scan_status_endpoint(client, auth):
    # public endpoint, no auth required
    r = client.get("/api/library/scan-status")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"running", "started_at", "last_run_at", "last_stats"}
    assert body["running"] is False

    # after a rescan the state reflects the finished run
    r2 = client.post("/api/admin/rescan", headers=auth)
    assert r2.status_code == 200
    body2 = client.get("/api/library/scan-status").json()
    assert body2["running"] is False
    assert body2["last_run_at"] is not None
    assert body2["last_stats"] is not None