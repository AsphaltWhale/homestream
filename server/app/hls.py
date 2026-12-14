"""Lazy HLS transcoding with an LRU disk cache."""
from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("homestream.hls")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _variant_lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _dir_size(d: Path) -> int:
    total = 0
    for p in d.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def prune_cache(hls_root: Path, max_bytes: int) -> None:
    """Evict oldest track variant dirs until under the size budget."""
    if not hls_root.exists():
        return
    entries = []
    for track_dir in hls_root.iterdir():
        if track_dir.is_dir():
            entries.append((track_dir.stat().st_mtime, _dir_size(track_dir), track_dir))
    total = sum(e[1] for e in entries)
    if total <= max_bytes:
        return
    for mtime, size, d in sorted(entries):  # oldest first
        if total <= max_bytes:
            break
        shutil.rmtree(d, ignore_errors=True)
        total -= size
        log.info("HLS cache evicted %s (%d bytes)", d.name, size)


def variant_ready(hls_root: Path, track_id: int, bitrate: int) -> Path | None:
    d = hls_root / str(track_id) / f"{bitrate}k"
    playlist = d / "index.m3u8"
    if playlist.exists() and (d / "seg_00000.ts").exists():
        return d
    return None


def ensure_variant(
    src: Path, hls_root: Path, track_id: int, bitrate: int, segment_s: int
) -> Path:
    """Transcode src -> hls_root/{track_id}/{bitrate}k/ if not cached. Blocking."""
    existing = variant_ready(hls_root, track_id, bitrate)
    if existing:
        return existing
    key = f"{track_id}:{bitrate}"
    with _variant_lock(key):
        existing = variant_ready(hls_root, track_id, bitrate)
        if existing:
            return existing
        out_dir = hls_root / str(track_id) / f"{bitrate}k"
        if out_dir.exists():
            shutil.rmtree(out_dir, ignore_errors=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(src),
            "-vn", "-acodec", "aac", "-b:a", f"{bitrate}k",
            "-ac", "2", "-ar", "44100",
            "-f", "hls", "-hls_time", str(segment_s),
            "-hls_playlist_type", "vod",
            "-hls_segment_filename", str(out_dir / "seg_%05d.ts"),
            str(out_dir / "index.m3u8"),
        ]
        t0 = time.time()
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=3600)
        except FileNotFoundError:
            shutil.rmtree(out_dir, ignore_errors=True)
            raise RuntimeError("ffmpeg not found")
        except subprocess.CalledProcessError as exc:
            shutil.rmtree(out_dir, ignore_errors=True)
            raise RuntimeError(f"ffmpeg failed: {exc.stderr.decode(errors='replace')[-500:]}")
        except subprocess.TimeoutExpired:
            shutil.rmtree(out_dir, ignore_errors=True)
            raise RuntimeError("ffmpeg timed out")
        log.info("HLS transcode track %s @%dk done in %.1fs", track_id, bitrate, time.time() - t0)
        prune_cache(hls_root, _cache_budget(hls_root))
        return out_dir


def _cache_budget(hls_root: Path) -> int:
    from .config import get_settings

    return get_settings().hls_cache_gb * 1024**3


def master_playlist(hls_root: Path, track_id: int, bitrates: list[int]) -> str:
    lines = ["#EXTM3U"]
    for br in sorted(bitrates):
        lines.append(f"#EXT-X-STREAM-INF:BANDWIDTH={br * 1000},AVERAGE-BANDWIDTH={br * 1000}")
        lines.append(f"{br}k/index.m3u8")
    return "\n".join(lines) + "\n"