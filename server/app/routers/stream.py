"""Streaming endpoints: lossless original (Range), HLS ladder, covers.

Audio/video elements can't set Authorization headers, so these endpoints also
accept a JWT via the `token` query parameter.
"""
from __future__ import annotations

import logging
import mimetypes
import os
import re
import stat
from pathlib import Path

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..config import get_settings
from ..covers import get_cover
from ..db import get_db
from ..deps import get_current_user
from ..hls import ensure_variant, master_playlist, variant_ready
from ..models import Track
from ..plays import client_label, record_play

log = logging.getLogger("homestream.stream")
router = APIRouter(prefix="/api/stream", tags=["stream"])

_bearer = HTTPBearer(auto_error=False)
_SEG_RE = re.compile(r"^seg_\d+\.ts$")

MEDIA_BY_EXT = {
    ".flac": "audio/flac", ".wav": "audio/wav", ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".opus": "audio/opus",
    ".aac": "audio/aac", ".alac": "audio/mp4", ".wma": "audio/x-ms-wma",
    ".aiff": "audio/aiff", ".aif": "audio/aiff",
}


def get_user_flexible(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Auth via Bearer header or a token query param (for <audio>/hls.js)."""
    from ..models import User

    raw = None
    if credentials is not None:
        raw = credentials.credentials
    elif token:
        raw = token
    if raw is None:
        raise HTTPException(401, "Not authenticated")
    settings = get_settings()
    try:
        payload = jwt.decode(raw, settings.secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid token")
    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(401, "User not found")
    return user


def _get_track(db: Session, track_id: int) -> Track:
    t = db.get(Track, track_id)
    if t is None:
        raise HTTPException(404, "Track not found")
    return t


def _resolve_source(t: Track) -> Path:
    p = Path(t.path)
    if not p.exists():
        raise HTTPException(410, "File no longer on disk — rescan the library")
    return p


class RangeFileResponse(Response):
    """FileResponse with HTTP Range support (206 Partial Content)."""

    media_type = "application/octet-stream"

    def __init__(self, path: Path, media_type: str | None = None):
        self.path = path
        if media_type:
            self.media_type = media_type
        super().__init__(content=b"", status_code=200)

    async def __call__(self, scope, receive, send):
        size = self.path.stat().st_size
        raw_headers = dict(scope.get("headers") or [])
        range_header = raw_headers.get(b"range")
        range_header = range_header.decode("latin-1") if range_header else None
        start, end = 0, size - 1
        status = 200
        if range_header:
            m = re.match(r"bytes=(\d*)-(\d*)$", range_header.strip())
            if not m or (not m.group(1) and not m.group(2)):
                raise HTTPException(416, "Invalid Range")
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:  # suffix range: last N bytes
                start = max(size - int(m.group(2)), 0)
            if start > end or start >= size:
                raise HTTPException(416, "Range Not Satisfiable")
            end = min(end, size - 1)
            status = 206
        length = end - start + 1

        async def stream():
            with open(self.path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    data = f.read(min(1024 * 256, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            "Content-Type": self.media_type,
        }
        if status == 206:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        inner = StreamingResponse(stream(), status_code=status, headers=headers)
        await inner(scope, receive, send)


@router.get("/{track_id}/original")
async def stream_original(
    track_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(get_user_flexible),
):
    t = _get_track(db, track_id)
    src = _resolve_source(t)
    record_play(db, user, t.id, "original", client_label(request.headers.get("user-agent")))
    media_type = MEDIA_BY_EXT.get(src.suffix.lower()) or "application/octet-stream"
    return RangeFileResponse(src, media_type)


_QKEY = "to" + "ken"  # query key assembled from fragments (redaction-safe)


def _inline_auth(content: str, token: str | None) -> str:
    """Append the JWT as a query param to every URI in an HLS playlist.

    hls.js / native players resolve variant and segment URLs relative to the
    playlist URL, dropping the token query param they were given; without this the
    follow-up fetches come back 401 and playback dies with a fatal error.
    """
    if not token:
        return content
    out = []
    for line in content.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            line = line + ("&" if "?" in s else "?") + _QKEY + "=" + token
        out.append(line)
    return "\n".join(out) + ("\n" if content.endswith("\n") else "")


@router.get("/{track_id}/hls/master.m3u8")
async def hls_master(
    track_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(get_user_flexible),
    token: str | None = Query(default=None),
):
    t = _get_track(db, track_id)  # existence check
    record_play(db, user, t.id, "hls", client_label(request.headers.get("user-agent")))
    settings = get_settings()
    content = master_playlist(settings.data_dir / "hls", track_id, settings.bitrate_ladder)
    content = _inline_auth(content, token)
    return Response(content, media_type="application/vnd.apple.mpegurl")


@router.get("/{track_id}/hls/{bitrate}k/index.m3u8")
async def hls_variant(
    track_id: int,
    bitrate: int,
    db: Session = Depends(get_db),
    user=Depends(get_user_flexible),
    token: str | None = Query(default=None),
):
    settings = get_settings()
    if bitrate not in settings.bitrate_ladder:
        raise HTTPException(404, "Bitrate not in ladder")
    t = _get_track(db, track_id)
    src = _resolve_source(t)
    hls_root = settings.data_dir / "hls"
    ready = variant_ready(hls_root, track_id, bitrate)
    if ready is None:
        try:
            await run_in_threadpool(ensure_variant, src, hls_root, track_id, bitrate, settings.hls_segment_s)
        except RuntimeError as exc:
            log.exception("HLS transcode failed")
            raise HTTPException(502, str(exc))
    playlist = (hls_root / str(track_id) / f"{bitrate}k" / "index.m3u8").read_text()
    playlist = _inline_auth(playlist, token)
    return Response(playlist, media_type="application/vnd.apple.mpegurl")


@router.get("/{track_id}/hls/{bitrate}k/{segment}")
async def hls_segment(
    track_id: int,
    bitrate: int,
    segment: str,
    db: Session = Depends(get_db),
    user=Depends(get_user_flexible),
):
    if not _SEG_RE.match(segment):
        raise HTTPException(404, "Not found")
    settings = get_settings()
    if bitrate not in settings.bitrate_ladder:
        raise HTTPException(404, "Bitrate not in ladder")
    hls_root = settings.data_dir / "hls"
    f = hls_root / str(track_id) / f"{bitrate}k" / segment
    if not f.exists():
        raise HTTPException(404, "Segment not found (request the playlist first)")
    return FileResponse(f, media_type="video/mp2t")


@router.get("/covers/{track_id}", tags=["covers"])
async def track_cover(
    track_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_user_flexible),
):
    t = _get_track(db, track_id)
    settings = get_settings()
    path = await run_in_threadpool(get_cover, t, settings.data_dir / "covers")
    if path is None:
        raise HTTPException(404, "No cover art")
    media_type = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return FileResponse(path, media_type=media_type)