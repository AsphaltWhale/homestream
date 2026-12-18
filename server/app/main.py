"""Homestream server entrypoint."""
from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal, get_db, init_db
from .models import User
from .routers import admin, auth, library, playlists, smart, stats, stream, upload
from .security import hash_password
from .scanner import full_scan_threadsafe
from .version import __version__

log = logging.getLogger("homestream")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")


def _bootstrap_admin() -> None:
    settings = get_settings()
    from .db import SessionLocal as SL

    db = SL()
    try:
        if db.query(User).count() > 0:
            return
        if not settings.admin_password:
            log.warning("No users exist and HS_ADMIN_PASSWORD is empty — set it or use: python -m app.cli create-user")
            return
        db.add(User(
            username=settings.admin_user,
            password_hash=hash_password(settings.admin_password),
            role="admin",
        ))
        db.commit()
        log.info("Bootstrap admin user '%s' created", settings.admin_user)
    finally:
        db.close()


async def _rescan_loop() -> None:
    settings = get_settings()
    interval = max(1, settings.rescan_interval_min) * 60
    while True:
        await asyncio.sleep(interval)
        try:
            stats = await run_in_threadpool(full_scan_threadsafe, settings.music_dir)
            log.info("Periodic rescan: %s", stats)
        except Exception:
            log.exception("Periodic rescan failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_db()
    _bootstrap_admin()
    # initial scan in background if library is empty (fast no-op otherwise)
    from sqlalchemy import func, select

    from .models import Track

    db = SessionLocal()
    try:
        track_count = db.scalar(select(func.count(Track.id)))
        music_files = sum(1 for p in settings.music_dir.rglob("*") if p.is_file())
    finally:
        db.close()
    if track_count == 0 and music_files > 0:
        asyncio.create_task(run_in_threadpool(full_scan_threadsafe, settings.music_dir))
    task = asyncio.create_task(_rescan_loop())
    yield
    task.cancel()


app = FastAPI(title="Homestream", version=__version__, lifespan=lifespan)

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _settings.cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(library.router)
app.include_router(playlists.router)
app.include_router(admin.router)
app.include_router(upload.router)
app.include_router(stream.router)
app.include_router(stats.router)
app.include_router(smart.router)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    # setup_needed: the database has no user accounts at all — the SPA login
    # page shows a hint and the Windows tray guides first-run recovery.
    from sqlalchemy import func, select

    from .models import User

    users = db.scalar(select(func.count(User.id))) or 0
    return {"status": "ok", "version": app.version, "setup_needed": users == 0}


# Serve the built web player (web/dist) if it exists, so the whole product
# runs from a single process. API routes are registered first and win.
# Frozen (PyInstaller) builds keep web/dist next to the executable; in the
# source tree it sits two levels up from app/main.py.
if getattr(sys, "frozen", False):
    _WEB_DIST = Path(sys.executable).resolve().parent / "web" / "dist"
else:
    _WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if _WEB_DIST.is_dir():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=str(_WEB_DIST), html=True), name="web")