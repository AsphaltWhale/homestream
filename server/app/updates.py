"""Update check against GitHub Releases (M8).

The admin panel banner (and the Windows tray app) can ask whether a newer
Homestream version exists. The check is a single unauthenticated call to the
GitHub API for the latest release; the result is cached in the data dir for
a day so a busy server never hammers GitHub. Everything degrades quietly:
offline installs (HS_UPDATE_CHECK=0) and failed fetches simply report no
update instead of raising.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import httpx

from .config import Settings, get_settings
from .version import __version__

log = logging.getLogger("homestream.updates")

REPO = "AsphaltWhale/homestream"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases"
CACHE_TTL_S = 24 * 3600
FETCH_TIMEOUT_S = 10.0

USER_AGENT = (
    f"Homestream/{__version__} (self-hosted music server; "
    f"https://github.com/{REPO})"
)


def _cache_file(settings: Settings) -> Path:
    return settings.data_dir / "update_check.json"


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.3' / '1.2' / '0.3.0-rc1' -> (1, 2, 3); leading digits per chunk."""
    import re

    parts: list[int] = []
    for chunk in text.strip().lstrip("vV").split("."):
        m = re.match(r"\d+", chunk)
        parts.append(int(m.group()) if m else 0)
    return tuple(parts) or (0,)


def fetch_latest(timeout: float = FETCH_TIMEOUT_S) -> dict:
    """Query GitHub for the latest release. Raises on any failure.

    Isolated from the caching layer so tests can monkeypatch the network
    away with a single function.
    """
    resp = httpx.get(
        API_URL,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    resp.raise_for_status()
    data = resp.json()
    tag = str(data.get("tag_name") or "")
    if not tag:
        raise ValueError("release has no tag_name")
    assets = [a.get("name", "") for a in data.get("assets") or []]
    return {
        "version": tag.lstrip("vV"),  # normalized, cache-friendly (JSON-safe)
        "tag": tag,
        "url": data.get("html_url") or RELEASES_URL,
        "published_at": data.get("published_at"),
        "assets": assets,
        "checked_at": time.time(),
    }


def _read_cache(settings: Settings) -> dict | None:
    try:
        raw = json.loads(_cache_file(settings).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("version"):
            return raw
    except (OSError, ValueError):
        pass
    return None


def _write_cache(settings: Settings, data: dict) -> None:
    try:
        _cache_file(settings).write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
    except OSError as exc:
        log.debug("update cache write failed: %s", exc)


def _fresh(cache: dict | None) -> bool:
    return bool(cache) and (time.time() - float(cache.get("checked_at") or 0)) < CACHE_TTL_S


def get_status(force: bool = False) -> dict:
    """Current-vs-latest status for the admin panel. Never raises."""
    settings = get_settings()
    current = parse_version(__version__)
    out: dict = {
        "enabled": bool(settings.update_check),
        "current": __version__,
        "latest": None,
        "available": False,
        "url": RELEASES_URL,
        "checked_at": None,
        "error": None,
    }
    if not out["enabled"]:
        return out

    cache = _read_cache(settings)
    if not force and _fresh(cache):
        data = cache
    else:
        try:
            data = fetch_latest()
            _write_cache(settings, data)
        except Exception as exc:  # noqa: BLE001 — offline must stay silent
            log.info("update check failed: %s", exc)
            if cache is None:
                out["error"] = str(exc)
                return out
            data = cache  # stale but better than nothing

    latest = parse_version(str(data.get("version") or data.get("tag") or ""))
    if latest == (0,):
        out["error"] = "не удалось разобрать версию релиза"
        return out
    out.update(
        {
            "latest": data.get("tag") or data.get("version"),
            "available": latest > current,
            "url": data.get("url") or RELEASES_URL,
            "checked_at": data.get("checked_at"),
        }
    )
    return out
