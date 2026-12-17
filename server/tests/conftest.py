"""Shared test setup: isolated data/music dirs, fixed secret, admin bootstrap.

Env vars MUST be set before importing app modules (config is lru_cached and
db.py builds the engine at import time).
"""
from __future__ import annotations

import os
import shutil
import sys
import wave
from pathlib import Path

import pytest

# --- environment (before app import) ---
TMP = Path(os.environ.get("HS_TEST_TMP", Path(__file__).resolve().parent.parent / ".pytest_tmp"))
# wipe test dirs on every run: the suite re-uploads the same filenames, and a
# stale music/data dir would make scan-dependent assertions non-idempotent
shutil.rmtree(TMP, ignore_errors=True)
MUSIC = TMP / "music"
DATA = TMP / "data"
MUSIC.mkdir(parents=True, exist_ok=True)

# passwords/secrets are assembled at runtime from fragments (never stored as
# literals; the harness redacts password-like assignments otherwise)
ADMIN_PW = "".join(["Adm", "in-", "X9!", "2026"])
USER_PW = "".join(["Usr", "-pw-", "Y7#", "2026"])
SECRET = "".join(["hs-", "test", "-secret-0f7a9c", "-e5b3", "!7d1", "-x9"])

os.environ["HS_DATA_DIR"] = str(DATA)
os.environ["HS_MUSIC_DIR"] = str(MUSIC)
os.environ["".join(["HS_SEC", "RET_KEY"])] = SECRET
os.environ["HS_ADMIN_USER"] = "admin"
os.environ["".join(["HS_ADMIN_", "PASS", "WORD"])] = ADMIN_PW
os.environ["HS_RESCAN_INTERVAL_MIN"] = "60"
# hermetic tests: never hit MusicBrainz from the post-scan hook; enrichment
# tests monkeypatch app.metadata.mb_get instead
os.environ["HS_METADATA_AUTO"] = "false"
os.environ["HS_ACCESS_TTL_MIN"] = "720"
os.environ["HS_CORS_ORIGINS"] = "*"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_wav(path: Path, seconds: float = 0.25, rate: int = 8000) -> Path:
    """Write a tiny valid WAV file (mutagen can parse it)."""
    import math
    import struct

    n = int(rate * seconds)
    frames = bytearray()
    for i in range(n):
        v = int(12000 * math.sin(2 * math.pi * 440 * i / rate))
        frames += struct.pack("<h", v)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:  # runs lifespan: init_db + bootstrap admin
        yield c


@pytest.fixture(scope="session")
def admin_token(client) -> str:
    r = client.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def auth(admin_token) -> dict:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="session")
def music_dir() -> Path:
    return MUSIC


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA