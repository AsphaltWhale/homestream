"""Metadata enrichment (Deezer by default, MusicBrainz selectable).

Jellyfin-style flow for music: after a library scan (or on demand from the
admin UI), search the metadata source for each album and, on a confident
match, rewrite the DB display fields — track titles, track/disc numbers,
album title, year, artist credits — so the library shows proper names
instead of raw file names. Audio files are never modified; if a file changes
on disk later, the scanner resyncs that track from its tags and the album
can simply be identified again.

Deezer is the default source: its public API is reachable from virtually
every network and carries album genres. MusicBrainz — the canonical source
— stays available for networks that allow it via
``HS_METADATA_PROVIDER=musicbrainz`` (see metadata_deezer.py for the
Deezer client). Both providers produce the same candidate/track shapes,
so search, scoring and apply logic are shared.

MusicBrainz etiquette (the service enforces it):
- at most ~1 request/second → global client-side throttle,
- descriptive User-Agent on every request,
- back off and retry on 429/503.

DB conventions follow scanner.py: ``*_norm`` columns are plain ``casefold()``
(so a rescan finds enriched albums instead of duplicating them), artists are
reused by normalized name.
"""
from __future__ import annotations

import datetime as dt
import difflib
import logging
import re
import threading
import time
import unicodedata

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import get_settings
from .scanner import _get_or_create_artist
from .version import __version__

log = logging.getLogger("homestream.metadata")

USER_AGENT = (
    f"Homestream/{__version__} (self-hosted music server; "
    "https://github.com/AsphaltWhale/homestream)"
)
MIN_REQUEST_INTERVAL_S = 1.1   # MB limit: 1 request/second
MAX_RETRIES = 3
REQUEST_TIMEOUT_S = 20.0
AUTO_APPLY_MIN_SCORE = 0.55    # auto-pass skips albums below this match score
MATCH_MIN_SCORE = 0.45         # per-track threshold for title matching

_throttle_lock = threading.Lock()
_last_request_mono = 0.0
_enrich_lock = threading.Lock()
_enrich_running = False


class MetadataError(RuntimeError):
    """An MB request failed, or the result could not be applied."""


# ---------------------------------------------------------------------------
# HTTP client (throttled, retried, honest User-Agent)
# ---------------------------------------------------------------------------

def _throttle() -> None:
    global _last_request_mono
    with _throttle_lock:
        wait = MIN_REQUEST_INTERVAL_S - (time.monotonic() - _last_request_mono)
        if wait > 0:
            time.sleep(wait)
        _last_request_mono = time.monotonic()


def mb_get(path: str, params: dict | None = None) -> dict:
    """GET <metadata_base_url>/<path>?params → parsed JSON.

    Raises MetadataError after retries. Tests monkeypatch this function.
    """
    settings = get_settings()
    url = f"{settings.metadata_base_url.rstrip('/')}/{path.lstrip('/')}"
    query = {"fmt": "json", **(params or {})}
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        _throttle()
        try:
            with httpx.Client(
                timeout=REQUEST_TIMEOUT_S, headers={"User-Agent": USER_AGENT}
            ) as client:
                response = client.get(url, params=query)
            if response.status_code in (429, 503):
                raise httpx.HTTPStatusError(
                    f"rate limited (HTTP {response.status_code})",
                    request=response.request,
                    response=response,
                )
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(1.5 * attempt)
    raise MetadataError(f"MusicBrainz request failed ({path}): {last_error}") from last_error


# ---------------------------------------------------------------------------
# Matching helpers (scoring only — DB *_norm fields use casefold(), see scanner)
# ---------------------------------------------------------------------------

_PAREN_RE = re.compile(r"[\(\[][^)\]]*[\)\]]")
_NUM_PREFIX_RE = re.compile(r"^\s*\d{1,3}\s*[-_.)]?\s*")
_JUNK_WORDS_RE = re.compile(
    r"\b(official|remaster(?:ed)?|explicit|clean|bonus|video|audio|lyrics?|"
    r"version|music|sound|record(?:ing)?|hq|stereo|mono)\b"
)


def normalize_title(title: str | None) -> str:
    """Canonical form for similarity scoring: no diacritics/case/punctuation,
    no parenthesized noise, no leading track number, no junk words. Not used
    for DB columns — those follow the scanner's casefold() convention."""
    text = unicodedata.normalize("NFKD", title or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _PAREN_RE.sub(" ", text)
    text = text.casefold()
    text = _NUM_PREFIX_RE.sub("", text)
    text = _JUNK_WORDS_RE.sub(" ", text)
    text = re.sub(r"[^0-9a-z\u0430-\u044f\u0451]+", " ", text)
    return " ".join(text.split())


def title_similarity(a: str | None, b: str | None) -> float:
    """0..1 similarity of two titles under normalize_title."""
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def _mb_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _credit_name(credit: list | None) -> str | None:
    """Concatenate MB artist-credit parts (handles 'X feat. Y' join phrases)."""
    if not credit:
        return None
    name = "".join(str(part.get("name", "")) for part in credit if isinstance(part, dict))
    name = name.strip()
    return name or None


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _release_year(release: dict) -> int | None:
    match = re.match(r"(\d{4})", str(release.get("date") or ""))
    return int(match.group(1)) if match else None


def _match_score(track, mb_track: dict) -> float:
    """Similarity of a local track to an MB track, with track-number evidence."""
    score = title_similarity(track.title, mb_track["title"])
    local_no = track.track_no
    mb_no = mb_track.get("track_no")
    if local_no and mb_no:
        if local_no == mb_no:
            score = max(score, 0.5 + 0.5 * score)   # numbering agrees — boost
        else:
            score *= 0.8                            # numbering disagrees — damp
    return score


# ---------------------------------------------------------------------------
# MusicBrainz lookups
# ---------------------------------------------------------------------------

def search_release_groups(artist: str | None, album_title: str | None) -> list[dict]:
    """Search MB release-groups; candidates sorted by fit to the local album."""
    clauses = []
    if artist and artist.strip():
        clauses.append(f'artist:"{_mb_escape(artist.strip())}"')
    if album_title and album_title.strip():
        clauses.append(f'releasegroup:"{_mb_escape(album_title.strip())}"')
    if not clauses:
        return []
    data = mb_get("release-group", {"query": " AND ".join(clauses), "limit": 10})
    scored: list[tuple[float, dict]] = []
    for rg in data.get("release-groups", []):
        rg_artist = _credit_name(rg.get("artist-credit")) or ""
        rg_title = rg.get("title") or ""
        if not rg.get("id") or not rg_title:
            continue
        score = round(
            0.3 * title_similarity(artist, rg_artist)
            + 0.7 * title_similarity(album_title, rg_title),
            3,
        )
        scored.append((score, {
            "id": rg["id"],
            "provider": "musicbrainz",
            "title": rg_title,
            "artist": rg_artist,
            "year": (rg.get("first-release-date") or "")[:4] or None,
            "type": rg.get("primary-type") or "",
            "score": score,
        }))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [candidate for _score, candidate in scored]


# ---------------------------------------------------------------------------
# Provider dispatch (HS_METADATA_PROVIDER: musicbrainz | deezer)
# ---------------------------------------------------------------------------

def _active_provider() -> str:
    provider = (get_settings().metadata_provider or "deezer").strip().lower()
    if provider not in ("musicbrainz", "deezer"):
        raise MetadataError(f"Unknown metadata provider: {provider}")
    return provider


def search_candidates(artist: str | None, album_title: str | None) -> list[dict]:
    """Search the configured provider; candidates carry a ``provider`` field."""
    if _active_provider() == "deezer":
        from . import metadata_deezer

        return metadata_deezer.search_deezer(artist, album_title)
    return search_release_groups(artist, album_title)


def fetch_release_tracks(rg_id: str) -> dict:
    """Fetch a release-group's releases with recordings and flatten the first
    one that carries a media/track list.

    Returns ``{"release": {...}, "tracks": [{"title", "track_no", "disc_no",
    "artist_name", "length_ms"}, ...]}`` ordered by disc/position.
    """
    data = mb_get("release", {"rg": rg_id, "inc": "recordings", "limit": 25})
    releases = data.get("releases") or []
    if not releases:
        raise MetadataError(f"MusicBrainz has no releases for {rg_id}")
    release = next((r for r in releases if r.get("media")), releases[0])
    media_list = release.get("media") or []
    multi_disc = len(media_list) > 1
    tracks: list[dict] = []
    for media in media_list:
        disc_no = _to_int(media.get("position")) if multi_disc else None
        for track in media.get("tracks") or []:
            recording = track.get("recording") or {}
            title = (recording.get("title") or track.get("title") or "").strip()
            if not title:
                continue
            track_no = _to_int(track.get("position"))
            if track_no is None:
                track_no = _to_int(track.get("number"))
            tracks.append({
                "title": title,
                "track_no": track_no,
                "disc_no": disc_no if disc_no and disc_no > 0 else None,
                "artist_name": _credit_name(track.get("artist-credit")),
                "length_ms": _to_int(track.get("length")),
            })
    if not tracks:
        raise MetadataError(f"Release {release.get('id')} has no usable track list")
    tracks.sort(key=lambda t: (t["disc_no"] or 0, t["track_no"] or 0, t["title"]))
    return {"release": release, "tracks": tracks}


# ---------------------------------------------------------------------------
# Applying a candidate to the database
# ---------------------------------------------------------------------------

def apply_release_group(db, album_id: int, candidate: dict) -> dict:
    """Fetch the candidate from its provider and rewrite the album's DB rows.

    ``candidate`` needs ``id`` and (optionally) ``provider`` — defaulting to
    the configured one; ``title``/``artist`` are optional overrides (the UI
    passes what the identify search returned). Returns
    ``{"album_id", "matched_tracks", "total_tracks"}``.
    """
    from .models import Album, Track

    album = db.get(Album, album_id)
    if album is None:
        raise MetadataError("Album not found")
    provider = (candidate.get("provider") or "").strip().lower() or _active_provider()
    if provider == "deezer":
        from . import metadata_deezer

        data = metadata_deezer.fetch_deezer_tracks(candidate["id"])
    elif provider == "musicbrainz":
        data = fetch_release_tracks(candidate["id"])
    else:
        raise MetadataError(f"Unknown metadata provider: {provider}")
    release, mb_tracks = data["release"], data["tracks"]

    # Album: canonical title from the release-group, year from the release.
    new_title = (candidate.get("title") or release.get("title") or "").strip() or album.title
    album.title = new_title
    album.title_norm = new_title.casefold()   # scanner convention — keep rescans idempotent
    year = _release_year(release)
    if year:
        album.year = year
    album.metadata_provider = provider
    if provider == "musicbrainz":
        album.mb_release_group_id = candidate.get("id") or album.mb_release_group_id

    # Artist: canonical MB credit. The old artist row is deleted only when
    # nothing references it anymore (other albums/tracks keep using it).
    old_artist = album.artist
    credit_artist = (candidate.get("artist") or "").strip() or _credit_name(release.get("artist-credit"))
    if credit_artist:
        new_artist = _get_or_create_artist(db, credit_artist)
        if new_artist is not None:
            album.artist = new_artist
    if old_artist is not None:
        # autoflush is off — flush so the reference check below sees the new
        # artist_id instead of the stale one still in the database
        db.flush()
    if old_artist is not None and album.artist_id != old_artist.id:
        still_referenced = (
            db.scalar(select(Album.id).where(Album.artist_id == old_artist.id).limit(1)) is not None
            or db.scalar(select(Track.id).where(Track.artist_id == old_artist.id).limit(1)) is not None
        )
        if not still_referenced:
            db.delete(old_artist)

    # Tracks: greedy best match by title similarity (+ number evidence).
    # Unmatched local tracks keep their current title; extra MB tracks ignored.
    album_tracks = db.scalars(select(Track).where(Track.album_id == album_id)).all()
    used: set[int] = set()
    for mb_track in mb_tracks:
        best, best_score = None, 0.0
        for track in album_tracks:
            if track.id in used:
                continue
            score = _match_score(track, mb_track)
            if score > best_score:
                best, best_score = track, score
        if best is None or best_score < MATCH_MIN_SCORE:
            continue
        used.add(best.id)
        best.title = mb_track["title"]
        if mb_track.get("track_no"):
            best.track_no = mb_track["track_no"]
        if mb_track.get("disc_no"):
            best.disc_no = mb_track["disc_no"]
        if mb_track.get("artist_name"):
            track_artist = _get_or_create_artist(db, mb_track["artist_name"])
            if track_artist is not None:
                best.artist = track_artist

    # Genre: providers that carry album-level genres (Deezer) fill the empty
    # track genres — tags stay untouched where they exist.
    genre = (release.get("genre") or "").strip()
    if genre:
        for track in album_tracks:
            if not track.genre:
                track.genre = genre[:128]
    album.enriched_at = dt.datetime.now(dt.timezone.utc)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise MetadataError(
            f"Cannot apply: an album with this title already exists for the artist ({exc.orig})"
        ) from exc
    log.info(
        "Applied %s metadata to album #%s '%s' (%s/%s tracks matched)",
        provider, album.id, new_title, len(used), len(album_tracks),
    )
    return {"album_id": album.id, "matched_tracks": len(used), "total_tracks": len(album_tracks)}


# ---------------------------------------------------------------------------
# Background auto-enrichment
# ---------------------------------------------------------------------------

def enrich_album(db, album) -> str:
    """Search the configured provider for one album and auto-apply a
    confident match.

    Returns "enriched", "no-match" or "low-confidence". Every outcome marks
    the album as processed (enriched_at) so the auto-pass does not retry it
    after each scan; the manual UI endpoints remain available regardless.
    """
    artist_name = album.artist.name if album.artist else None
    try:
        candidates = search_candidates(artist_name, album.title)
        best = candidates[0] if candidates else None
        if best is None:
            return "no-match"
        if float(best.get("score") or 0) < AUTO_APPLY_MIN_SCORE:
            return "low-confidence"
        apply_release_group(db, album.id, best)
        return "enriched"
    finally:
        album.enriched_at = dt.datetime.now(dt.timezone.utc)
        db.commit()


_STATUS_KEYS = {
    "enriched": "enriched",
    "no-match": "no_match",
    "low-confidence": "low_confidence",
}


def _enrichment_pass() -> dict:
    """The actual pass over albums the auto-enrichment has not seen yet.
    The caller must hold the enrich slot."""
    from . import metastate
    from .db import SessionLocal
    from .models import Album

    stats = {"albums": 0, "enriched": 0, "no_match": 0, "low_confidence": 0, "failed": 0}
    db = SessionLocal()
    try:
        albums = db.scalars(
            select(Album)
            .where(Album.enriched_at.is_(None))
            .order_by(Album.added_at, Album.id)
        ).all()
        stats["albums"] = len(albums)
        for album in albums:
            name = album.title
            try:
                status = enrich_album(db, album)
            except MetadataError as exc:
                status = "failed"
                metastate.add_event(status, name, str(exc))
                log.warning("Metadata enrichment failed for '%s': %s", name, exc)
            except Exception:
                status = "failed"
                metastate.add_event(status, name, "unexpected error")
                log.exception("Metadata enrichment crashed for '%s'", name)
            stats[_STATUS_KEYS.get(status, "failed")] += 1
            if status != "failed":
                metastate.add_event(status, name)
    finally:
        db.close()
    return stats


def _claim_slot() -> bool:
    global _enrich_running
    with _enrich_lock:
        if _enrich_running:
            return False
        _enrich_running = True
        return True


def _release_slot() -> None:
    global _enrich_running
    with _enrich_lock:
        _enrich_running = False


def run_enrichment() -> dict:
    """Synchronous enrichment pass (tests, CLI). False-safe if one is running."""
    from . import metastate

    if not _claim_slot():
        return {"started": False, "reason": "already running"}
    try:
        metastate.mark_start()
        stats = _enrichment_pass()
        metastate.mark_finish(stats)
        log.info("Metadata enrichment finished: %s", stats)
        return {"started": True, **stats}
    finally:
        _release_slot()


def start_enrichment_thread() -> bool:
    """Run the enrichment pass in a daemon thread; False if one is active."""
    if not _claim_slot():
        return False

    def _run() -> None:
        from . import metastate

        try:
            metastate.mark_start()
            stats = _enrichment_pass()
            metastate.mark_finish(stats)
            log.info("Metadata enrichment finished: %s", stats)
        except Exception:
            log.exception("Metadata enrichment thread crashed")
            try:
                metastate.mark_finish(None)
            except Exception:
                pass
        finally:
            _release_slot()

    threading.Thread(target=_run, daemon=True, name="meta-enrich").start()
    return True