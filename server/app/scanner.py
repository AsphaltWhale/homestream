"""Library scanner: reads audio tags via mutagen, upserts into SQLite."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from mutagen import File as MutagenFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Album, Artist, Track

log = logging.getLogger("homestream.scanner")

AUDIO_EXTS = {
    ".flac", ".mp3", ".m4a", ".m4b", ".alac", ".ogg", ".oga", ".opus",
    ".wav", ".wma", ".aac", ".aiff", ".aif", ".ape", ".wv", ".mka",
    ".mp2", ".ac3",
}


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTS


def _tag_value(tags, *keys):
    """Extract first non-empty string value from mutagen tags across key aliases."""
    if tags is None:
        return None
    for key in keys:
        try:
            val = tags[key]
        except (KeyError, TypeError, ValueError):
            # mutagen's VorbisComments raises bare ValueError on missing keys
            continue
        if isinstance(val, list):
            val = val[0] if val else None
        text = getattr(val, "text", val)  # ID3 frames wrap values in .text
        if isinstance(text, list):
            text = text[0] if text else None
        if text not in (None, ""):
            return str(text)
    return None


def _track_number(raw: str | None) -> int | None:
    if not raw:
        return None
    part = raw.split("/")[0].strip()
    try:
        return int(part)
    except ValueError:
        return None


def read_tags(path: Path) -> dict:
    meta = {
        "title": None, "artist": None, "album": None, "year": None,
        "track_no": None, "disc_no": None, "duration_s": 0.0,
        "bitrate": 0, "sample_rate": 0, "codec": "", "has_cover": False,
        "genre": None,
    }
    try:
        f = MutagenFile(path, easy=False)
    except Exception:
        log.warning("Cannot open %s", path, exc_info=True)
        return meta
    if f is None:
        return meta

    info = getattr(f, "info", None)
    if info is not None:
        meta["duration_s"] = float(getattr(info, "length", 0) or 0)
        meta["bitrate"] = int(getattr(info, "bitrate", 0) or 0)
        meta["sample_rate"] = int(getattr(info, "sample_rate", 0) or 0)
        meta["codec"] = str(getattr(info, "codec", "") or type(f).__name__)

    tags = getattr(f, "tags", None)
    meta["title"] = _tag_value(tags, "title", "TIT2", "\xa9nam")
    meta["artist"] = _tag_value(tags, "artist", "TPE1", "\xa9ART", "albumartist")
    meta["album"] = _tag_value(tags, "album", "TALB", "\xa9alb")
    year = _tag_value(tags, "date", "TDRC", "\xa9day", "year")
    if year:
        digits = "".join(ch for ch in year[:4] if ch.isdigit())
        meta["year"] = int(digits) if digits else None
    meta["track_no"] = _track_number(_tag_value(tags, "tracknumber", "TRCK", "trkn"))
    meta["disc_no"] = _track_number(_tag_value(tags, "discnumber", "TPOS", "disk"))
    genre = _tag_value(tags, "genre", "TCON", "\xa9gen")
    if genre:
        meta["genre"] = genre.strip()[:128]

    has_cover = bool(getattr(f, "pictures", None))
    if tags is not None:
        try:
            tag_keys = set(tags.keys())
        except (TypeError, AttributeError):
            tag_keys = set()
        has_cover = has_cover or bool(tag_keys & {"APIC", "cover", "metadata_block_picture"})
    meta["has_cover"] = has_cover
    return meta


def _get_or_create_artist(db: Session, name: str | None) -> Artist | None:
    name = (name or "").strip()
    if not name:
        return None
    norm = name.casefold()
    artist = db.scalar(select(Artist).where(Artist.name_norm == norm))
    if artist is None:
        artist = Artist(name=name, name_norm=norm)
        db.add(artist)
        db.flush()
    return artist


def _get_or_create_album(db: Session, title: str | None, artist: Artist | None, year: int | None) -> Album | None:
    title = (title or "").strip()
    if not title:
        return None
    norm = title.casefold()
    artist_id = artist.id if artist else None
    album = db.scalar(
        select(Album).where(Album.title_norm == norm, Album.artist_id.is_(artist_id) if artist_id is None else Album.artist_id == artist_id)
    )
    if album is None:
        album = Album(title=title, title_norm=norm, artist_id=artist_id, year=year)
        db.add(album)
        db.flush()
    elif year and not album.year:
        album.year = year
    return album


def _norm_path(path: Path) -> str:
    return os.path.normpath(str(path.resolve()))


def scan_paths(db: Session, files: list[Path]) -> dict:
    """Upsert a specific list of files. Returns stats."""
    stats = {"added": 0, "updated": 0, "skipped": 0, "errors": 0}
    for path in files:
        try:
            st = path.stat()
        except OSError:
            stats["errors"] += 1
            continue
        existing = db.scalar(select(Track).where(Track.path == _norm_path(path)))
        if existing and existing.mtime == st.st_mtime and existing.file_size == st.st_size:
            stats["skipped"] += 1
            continue
        meta = read_tags(path)
        artist = _get_or_create_artist(db, meta["artist"])
        album = _get_or_create_album(db, meta["album"], artist, meta["year"])
        title = (meta["title"] or "").strip() or path.stem
        if existing is None:
            db.add(Track(
                path=_norm_path(path), title=title,
                track_no=meta["track_no"], disc_no=meta["disc_no"],
                duration_s=meta["duration_s"], bitrate=meta["bitrate"],
                sample_rate=meta["sample_rate"], codec=meta["codec"],
                file_size=st.st_size, mtime=st.st_mtime, has_cover=meta["has_cover"],
                genre=meta["genre"],
                artist_id=artist.id if artist else None,
                album_id=album.id if album else None,
            ))
            stats["added"] += 1
        else:
            existing.title = title
            existing.track_no = meta["track_no"]
            existing.disc_no = meta["disc_no"]
            existing.duration_s = meta["duration_s"]
            existing.bitrate = meta["bitrate"]
            existing.sample_rate = meta["sample_rate"]
            existing.codec = meta["codec"]
            existing.file_size = st.st_size
            existing.mtime = st.st_mtime
            existing.has_cover = meta["has_cover"]
            existing.genre = meta["genre"]
            existing.artist_id = artist.id if artist else None
            existing.album_id = album.id if album else None
            stats["updated"] += 1
    db.commit()
    return stats


def full_scan(db: Session, root: Path) -> dict:
    """Walk the whole music root, upsert everything, prune vanished files."""
    stats = {"added": 0, "updated": 0, "skipped": 0, "errors": 0, "removed": 0}
    seen: set[str] = set()
    files: list[Path] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            if is_audio(p):
                files.append(p)
                seen.add(_norm_path(p))
    stats.update(scan_paths(db, files))

    # prune tracks whose files are gone (compare in Python to avoid huge IN-clauses)
    removed = 0
    for track_id, path in db.execute(select(Track.id, Track.path)).all():
        if path not in seen:
            db.execute(Track.__table__.delete().where(Track.__table__.c.id == track_id))
            removed += 1
    stats["removed"] = removed
    db.flush()

    # prune empty albums/artists
    for album in db.scalars(select(Album)):
        if not db.scalar(select(Track.id).where(Track.album_id == album.id)):
            db.delete(album)
    for artist in db.scalars(select(Artist)):
        has_tracks = db.scalar(select(Track.id).where(Track.artist_id == artist.id))
        has_albums = db.scalar(select(Album.id).where(Album.artist_id == artist.id))
        if not has_tracks and not has_albums:
            db.delete(artist)
    db.commit()
    log.info("Full scan done: %s", stats)
    return stats


def full_scan_threadsafe(root: Path) -> dict:
    """Open own session; safe to call from a thread (background tasks, CLI)."""
    from .db import SessionLocal
    from . import scanstate

    scanstate.mark_start()
    db = SessionLocal()
    try:
        stats = full_scan(db, root)
    except Exception:
        scanstate.mark_finish(None)  # don't leave running=true stuck
        raise
    finally:
        db.close()
    scanstate.mark_finish(stats)

    # Metadata enrichment (MusicBrainz): tidy track/album names after the scan.
    # Background and rate-limited; disable with HS_METADATA_AUTO=0.
    if get_settings().metadata_auto:
        from .metadata import start_enrichment_thread

        start_enrichment_thread()
    return stats