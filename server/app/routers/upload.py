"""Admin music upload: multipart, many files, streamed to disk, then incremental rescan."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal
from ..deps import require_admin
from ..schemas import sanitize_filename
from ..scanner import scan_paths

log = logging.getLogger("homestream.upload")
router = APIRouter(prefix="/api", tags=["upload"])

CHUNK = 1024 * 1024  # 1 MiB


def _unique_path(dest_dir: Path, name: str) -> Path:
    candidate = dest_dir / name
    stem, suffix = candidate.stem, candidate.suffix
    i = 1
    while candidate.exists():
        candidate = dest_dir / f"{stem} ({i}){suffix}"
        i += 1
    return candidate


@router.post("/upload")
async def upload_music(
    files: list[UploadFile] = File(...),
    target: str = Form(default=""),
    _=Depends(require_admin),
):
    settings = get_settings()
    music_root = settings.music_dir.resolve()
    dest_dir = (music_root / target).resolve() if target else music_root
    # path traversal guard
    if dest_dir != music_root and music_root not in dest_dir.parents:
        raise HTTPException(400, "Invalid target directory")
    if not files:
        raise HTTPException(400, "No files uploaded")

    saved: list[dict] = []
    errors: list[dict] = []
    dest_dir.mkdir(parents=True, exist_ok=True)

    for uf in files:
        try:
            name = sanitize_filename(uf.filename or "")
            if not name:
                raise ValueError("empty filename")
            dest = _unique_path(dest_dir, name)
            size = 0
            with open(dest, "wb") as out:
                while chunk := await uf.read(CHUNK):
                    out.write(chunk)
                    size += len(chunk)
            saved.append({"name": name, "path": str(dest), "size": size})
        except Exception as exc:
            log.exception("Upload failed for %r", uf.filename)
            errors.append({"name": uf.filename, "error": str(exc)})
        finally:
            await uf.close()

    # incremental rescan of just the uploaded files
    scan_stats = {"added": 0, "updated": 0, "skipped": 0, "errors": 0}
    if saved:
        def _rescan():
            db: Session = SessionLocal()
            try:
                return scan_paths(db, [Path(s["path"]) for s in saved])
            finally:
                db.close()

        scan_stats = await run_in_threadpool(_rescan)

    return {"saved": saved, "errors": errors, "scan": scan_stats}