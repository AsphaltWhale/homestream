"""M8 updater: version parsing, GitHub-release cache, /api/admin/updates.

Hermetic: every test that could reach the network monkeypatches
updates.fetch_latest away (the conftest data dir is shared per session, so
the cache file is cleared around each test).
"""
from __future__ import annotations

import json
import time

import pytest

from app import updates
from app.config import get_settings
from app.version import __version__


@pytest.fixture
def clean_cache():
    path = updates._cache_file(get_settings())
    path.unlink(missing_ok=True)
    yield path
    path.unlink(missing_ok=True)


def _fake_release(version: str = "99.0.0") -> dict:
    return {
        "version": version,
        "tag": f"v{version}",
        "url": f"https://github.com/x/y/releases/tag/v{version}",
        "published_at": "2026-01-01T00:00:00Z",
        "assets": [f"Homestream_{version}_x64-setup.exe"],
        "checked_at": time.time(),
    }


# --- version parsing ---------------------------------------------------------

def test_parse_version():
    assert updates.parse_version("v0.4.0") == (0, 4, 0)
    assert updates.parse_version("1.2") == (1, 2)
    assert updates.parse_version("0.3.0-rc1") == (0, 3, 0)
    assert updates.parse_version("v10") == (10,)
    assert updates.parse_version("") == (0,)
    # ordering drives the "available" flag
    assert updates.parse_version("0.10.0") > updates.parse_version("0.9.9")


# --- get_status --------------------------------------------------------------

def test_get_status_reports_newer_release(monkeypatch, clean_cache):
    monkeypatch.setattr(updates, "fetch_latest", lambda timeout=10.0: _fake_release("99.0.0"))
    status = updates.get_status(force=True)
    assert status["enabled"] is True
    assert status["current"] == __version__
    assert status["latest"] == "v99.0.0"
    assert status["available"] is True
    assert status["error"] is None


def test_get_status_no_update_when_behind(monkeypatch, clean_cache):
    monkeypatch.setattr(updates, "fetch_latest", lambda timeout=10.0: _fake_release("0.0.1"))
    status = updates.get_status(force=True)
    assert status["available"] is False
    assert status["latest"] == "v0.0.1"


def test_get_status_disabled_never_fetches(monkeypatch, clean_cache):
    monkeypatch.setattr(get_settings(), "update_check", False)

    def _boom(timeout=10.0):
        raise AssertionError("must not fetch when disabled")

    monkeypatch.setattr(updates, "fetch_latest", _boom)
    status = updates.get_status(force=True)
    assert status == {"enabled": False, "current": __version__, "latest": None,
                      "available": False, "url": updates.RELEASES_URL,
                      "checked_at": None, "error": None}


def test_get_status_offline_without_cache_reports_error(monkeypatch, clean_cache):
    def _offline(timeout=10.0):
        raise OSError("network unreachable")

    monkeypatch.setattr(updates, "fetch_latest", _offline)
    status = updates.get_status(force=True)
    assert status["available"] is False
    assert status["error"]
    assert status["url"] == updates.RELEASES_URL


def test_get_status_offline_falls_back_to_stale_cache(monkeypatch, clean_cache):
    stale = _fake_release("99.0.0")
    stale["checked_at"] = time.time() - updates.CACHE_TTL_S - 60
    clean_cache.write_text(json.dumps(stale), encoding="utf-8")

    def _offline(timeout=10.0):
        raise OSError("network unreachable")

    monkeypatch.setattr(updates, "fetch_latest", _offline)
    status = updates.get_status()
    assert status["available"] is True  # stale cache still answers
    assert status["latest"] == "v99.0.0"


def test_get_status_caches_for_a_day(monkeypatch, clean_cache):
    calls = []
    monkeypatch.setattr(
        updates, "fetch_latest",
        lambda timeout=10.0: calls.append(1) or _fake_release("99.0.0"),
    )
    first = updates.get_status(force=True)
    second = updates.get_status()  # fresh cache → no second fetch
    assert len(calls) == 1
    assert first["available"] == second["available"] is True
    assert clean_cache.exists()


# --- endpoint ----------------------------------------------------------------

def test_updates_endpoint_requires_auth(client):
    assert client.get("/api/admin/updates").status_code == 401


def test_updates_endpoint_admin(monkeypatch, client, auth, clean_cache):
    monkeypatch.setattr(updates, "fetch_latest", lambda timeout=10.0: _fake_release("99.0.0"))
    r = client.get("/api/admin/updates", params={"force": "true"}, headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["current"] == __version__
    assert body["available"] is True
    assert body["latest"] == "v99.0.0"


def test_health_reports_current_version(client):
    r = client.get("/api/health")
    assert r.json()["version"] == __version__
