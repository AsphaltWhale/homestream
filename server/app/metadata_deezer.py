"""Deezer metadata provider — the default enrichment source.

Deezer's public JSON API is reachable from virtually every network (unlike
MusicBrainz, which is often firewalled or unreachable) and covers the whole
flow: album search plus a full track list with positions, discs, durations,
per-track artists and album genres. The data is coarser than MusicBrainz
(no release groups, simpler artist credits), which is the trade-off for
reliability. ``HS_METADATA_PROVIDER=musicbrainz`` switches the pipeline
back to the canonical source.

Deezer etiquette mirrors the MusicBrainz client: honest User-Agent on every
request, a global throttle of one request per 0.5 s, and back-off retries
on 429/5xx.
"""
from __future__ import annotations

import logging
import threading
import time

import httpx

from .metadata import MetadataError, _to_int, title_similarity
from .version import __version__

log = logging.getLogger("homestream.metadata.deezer")

USER_AGENT = (
    f"Homestream/{__version__} (self-hosted music server; "
    "https://github.com/AsphaltWhale/homestream)"
)
API_BASE_URL = "https://api.deezer.com"
MIN_REQUEST_INTERVAL_S = 0.5
MAX_RETRIES = 3
REQUEST_TIMEOUT_S = 20.0
SEARCH_LIMIT = 10

_throttle_lock = threading.Lock()
_last_request_mono = 0.0


def _throttle() -> None:
    global _last_request_mono
    with _throttle_lock:
        wait = MIN_REQUEST_INTERVAL_S - (time.monotonic() - _last_request_mono)
        if wait > 0:
            time.sleep(wait)
        _last_request_mono = time.monotonic()


def deezer_get(path: str, params: dict | None = None) -> dict:
    """GET <api_base_url>/<path>?params → parsed JSON.

    Raises MetadataError after retries. Tests monkeypatch this function.
    """
    url = f"{API_BASE_URL}/{path.lstrip('/')}"
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        _throttle()
        try:
            with httpx.Client(
                timeout=REQUEST_TIMEOUT_S, headers={"User-Agent": USER_AGENT}
            ) as client:
                response = client.get(url, params=params or {})
            if response.status_code in (429, 503):
                raise httpx.HTTPStatusError(
                    f"rate limited (HTTP {response.status_code})",
                    request=response.request,
                    response=response,
                )
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict) and data.get("error"):
                err = data["error"]
                message = err.get("message") if isinstance(err, dict) else err
                raise MetadataError(f"Deezer API error: {message}")
            return data
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(1.5 * attempt)
    raise MetadataError(f"Deezer request failed ({path}): {last_error}") from last_error


def _escape(value: str) -> str:
    """Deezer query syntax: double quotes delimit phrases — strip embedded ones."""
    return value.replace('"', "").strip()


def search_deezer(artist: str | None, album_title: str | None) -> list[dict]:
    """Search Deezer albums; candidates sorted by fit to the local album.

    Same candidate shape as the MusicBrainz search (plus ``provider``), so
    the admin UI and the apply flow stay provider-agnostic.
    """
    clauses = []
    if artist and artist.strip():
        clauses.append(f'artist:"{_escape(artist)}"')
    if album_title and album_title.strip():
        clauses.append(f'album:"{_escape(album_title)}"')
    if not clauses:
        return []
    data = deezer_get("search/album", {"q": " ".join(clauses), "limit": SEARCH_LIMIT})
    scored: list[tuple[float, dict]] = []
    for item in data.get("data") or []:
        album_id = item.get("id")
        title = (item.get("title") or "").strip()
        if not album_id or not title:
            continue
        item_artist = ((item.get("artist") or {}).get("name") or "").strip()
        score = round(
            0.3 * title_similarity(artist, item_artist)
            + 0.7 * title_similarity(album_title, title),
            3,
        )
        scored.append((score, {
            "id": str(album_id),
            "provider": "deezer",
            "title": title,
            "artist": item_artist,
            "year": (item.get("release_date") or "")[:4] or None,
            "type": item.get("record_type") or "",
            "score": score,
        }))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [candidate for _score, candidate in scored]


def fetch_deezer_tracks(album_id: str) -> dict:
    """Fetch a Deezer album and flatten its track list.

    Returns the same shape as the MusicBrainz ``fetch_release_tracks``:
    ``{"release": {...}, "tracks": [{"title", "track_no", "disc_no",
    "artist_name", "length_ms"}, ...]}`` ordered by disc/position. The
    ``release`` dict is MusicBrainz-shaped so the shared apply logic
    (title/year/credit handling) works unchanged.
    """
    album = deezer_get(f"album/{album_id}")
    if not isinstance(album, dict) or not album.get("id"):
        raise MetadataError(f"Deezer has no album {album_id}")
    tracks_data = deezer_get(f"album/{album_id}/tracks", {"limit": 200})
    items = tracks_data.get("data") or []
    if not items:
        raise MetadataError(f"Deezer album {album_id} has no usable track list")
    disc_numbers = {_to_int(t.get("disk_number")) for t in items}
    multi_disc = len({d for d in disc_numbers if d}) > 1
    tracks: list[dict] = []
    for item in items:
        title = (item.get("title") or "").strip()
        if not title:
            continue
        duration_s = _to_int(item.get("duration"))
        tracks.append({
            "title": title,
            "track_no": _to_int(item.get("track_position")),
            "disc_no": _to_int(item.get("disk_number")) if multi_disc else None,
            "artist_name": ((item.get("artist") or {}).get("name") or "").strip() or None,
            "length_ms": duration_s * 1000 if duration_s is not None else None,
        })
    if not tracks:
        raise MetadataError(f"Deezer album {album_id} has no usable track list")
    tracks.sort(key=lambda t: (t["disc_no"] or 0, t["track_no"] or 0, t["title"]))
    artist_name = ((album.get("artist") or {}).get("name") or "").strip()
    genre_names = [
        name
        for name in (
            (g.get("name") or "").strip()
            for g in ((album.get("genres") or {}).get("data") or [])
            if isinstance(g, dict)
        )
        if name
    ]
    release = {
        "id": str(album.get("id")),
        "title": (album.get("title") or "").strip(),
        "date": album.get("release_date") or "",
        "artist-credit": [{"name": artist_name, "joinphrase": ""}],
        # Album-level genres (Deezer groups several); None when the album has
        # none. The apply step fills empty track genres from this.
        "genre": ", ".join(genre_names) or None,
    }
    return {"release": release, "tracks": tracks}
