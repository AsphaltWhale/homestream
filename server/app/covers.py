"""Cover art extraction (embedded tags) with on-disk cache."""
from __future__ import annotations

import logging
from pathlib import Path

from mutagen import File as MutagenFile

log = logging.getLogger("homestream.covers")

_COVER_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


def _embedded_cover(path: Path) -> tuple[bytes, str] | None:
    """Return (data, ext) for the best embedded image, or None."""
    try:
        f = MutagenFile(path)
    except Exception:
        return None
    if f is None:
        return None
    # ID3 (MP3 etc.)
    pictures = getattr(f, "pictures", None)
    if pictures:
        pic = max(pictures, key=lambda p: len(p.data or b""))
        mime = (pic.mime or "").lower()
        ext = {
            "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
            "image/webp": ".webp", "image/gif": ".gif", "image/bmp": ".bmp",
        }.get(mime)
        if ext and pic.data:
            return pic.data, ext
    # MP4/M4A ('covr')
    try:
        covr = f.tags.get("covr") if f.tags else None
        if covr:
            data = bytes(covr[0])
            if data:
                return data, ".jpg"
    except Exception:
        pass
    # FLAC / ogg (METADATA_BLOCK_PICTURE)
    try:
        import base64

        blocks = f.tags.get("metadata_block_picture") if f.tags else None
        if blocks:
            from mutagen.flac import Picture

            pic = Picture(base64.b64decode(blocks[0]))
            if pic.data:
                ext = {
                    "image/jpeg": ".jpg", "image/png": ".png",
                    "image/webp": ".webp", "image/gif": ".gif",
                }.get(pic.mime, ".jpg")
                return pic.data, ext
    except Exception:
        pass
    return None


def cover_path(cache_dir: Path, track_id: int) -> Path:
    return cache_dir / f"{track_id}.img"


def get_cover(track, cache_dir: Path) -> Path | None:
    """Return cached cover file path for a Track (extracting on miss).

    Cache is invalidated when the source file's mtime/size changes.
    """
    src = Path(track.path)
    cache_dir.mkdir(parents=True, exist_ok=True)
    marker = cache_dir / f"{track.id}.stamp"
    try:
        st = src.stat()
        stamp = f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        stamp = ""
    cached = cover_path(cache_dir, track.id)
    if cached.exists() and marker.exists() and marker.read_text() == stamp:
        return cached
    result = _embedded_cover(src) if src.exists() else None
    # sidecar files next to the audio (cover.jpg / folder.jpg / front.jpg)
    if result is None and src.exists():
        for name in ("cover", "folder", "front", "AlbumArt", "albumart"):
            for ext in _COVER_EXTS:
                candidate = src.parent / f"{name}{ext}"
                if candidate.exists():
                    try:
                        result = (candidate.read_bytes(), ext)
                    except OSError:
                        pass
                    break
            if result:
                break
    if result is None:
        cached.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
        return None
    data, ext = result
    cached.write_bytes(data)
    cached.with_suffix(ext).write_bytes(data)  # keep real extension for serving
    marker.write_text(stamp)
    return cached.with_suffix(ext)