"""M2 streaming tests: Range on original, HLS ladder (needs ffmpeg), covers."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from .conftest import make_wav

STAGING = Path(__file__).resolve().parent.parent / ".pytest_tmp" / "staging"
STAGING.mkdir(parents=True, exist_ok=True)

HAS_FFMPEG = shutil.which("ffmpeg") is not None


@pytest.fixture(scope="session")
def stream_track(client, auth, music_dir) -> dict:
    """Upload + scan one wav, return its track dict."""
    wav = make_wav(STAGING / "stream_1.wav", seconds=0.5)
    with open(wav, "rb") as fh:
        r = client.post(
            "/api/upload",
            files=[("files", ("stream_1.wav", fh, "audio/wav"))],
            headers=auth,
        )
    assert r.status_code == 200, r.text
    assert r.json()["scan"]["added"] >= 1
    r = client.get("/api/library/tracks", params={"search": "stream_1"}, headers=auth)
    items = r.json()["items"]
    assert len(items) == 1, items
    return items[0]


def test_original_stream_full(client, auth, stream_track):
    r = client.get(f"/api/stream/{stream_track['id']}/original", headers=auth)
    assert r.status_code == 200
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-type"].startswith("audio/")
    assert len(r.content) == stream_track["file_size"]


def test_original_stream_range(client, auth, stream_track):
    r = client.get(
        f"/api/stream/{stream_track['id']}/original",
        headers={**auth, "Range": "bytes=0-99"},
    )
    assert r.status_code == 206
    assert r.headers["content-range"].endswith(f"/{stream_track['file_size']}")
    assert len(r.content) == 100
    # suffix range
    r2 = client.get(
        f"/api/stream/{stream_track['id']}/original",
        headers={**auth, "Range": f"bytes=-50"},
    )
    assert r2.status_code == 206
    assert len(r2.content) == 50
    # unsatisfiable
    r3 = client.get(
        f"/api/stream/{stream_track['id']}/original",
        headers={**auth, "Range": "bytes=999999999-"},
    )
    assert r3.status_code == 416


def test_stream_requires_auth(client, stream_track):
    r = client.get(f"/api/stream/{stream_track['id']}/original")
    assert r.status_code == 401
    # token via query param works (for <audio> elements)
    token = client.post("/api/auth/login", json={"username": "admin", "password": __import__("tests.conftest", fromlist=["ADMIN_PW"]).ADMIN_PW}).json()["access_token"]
    r2 = client.get(f"/api/stream/{stream_track['id']}/original", params={"token": token})
    assert r2.status_code == 200


def test_stream_404_missing_track(client, auth):
    r = client.get("/api/stream/999999/original", headers=auth)
    assert r.status_code == 404


def test_cover_404_without_art(client, auth, stream_track):
    r = client.get(f"/api/stream/covers/{stream_track['id']}", headers=auth)
    assert r.status_code == 404


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_hls_master_and_variant(client, auth, stream_track, data_dir):
    tid = stream_track["id"]
    r = client.get(f"/api/stream/{tid}/hls/master.m3u8", headers=auth)
    assert r.status_code == 200
    assert "#EXTM3U" in r.text
    assert "96k/index.m3u8" in r.text
    # bitrate outside ladder -> 404
    r = client.get(f"/api/stream/{tid}/hls/64k/index.m3u8", headers=auth)
    assert r.status_code == 404
    # lazy transcode of the 96k variant
    r = client.get(f"/api/stream/{tid}/hls/96k/index.m3u8", headers=auth)
    assert r.status_code == 200, r.text
    assert "#EXTINF" in r.text
    seg = [l for l in r.text.splitlines() if l.endswith(".ts")][0]
    r2 = client.get(f"/api/stream/{tid}/hls/96k/{seg}", headers=auth)
    assert r2.status_code == 200
    assert len(r2.content) > 0
    # segment traversal guard
    r3 = client.get(f"/api/stream/{tid}/hls/96k/..%2Findex.m3u8", headers=auth)
    assert r3.status_code in (404, 422)
    # cached on disk
    assert (data_dir / "hls" / str(tid) / "96k" / "index.m3u8").exists()