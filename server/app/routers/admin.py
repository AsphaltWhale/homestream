"""Admin endpoints: user management, rescan, update check."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import require_admin
from ..models import User
from ..schemas import UserCreate
from ..security import hash_password
from ..scanner import full_scan_threadsafe
from .. import updates

log = logging.getLogger("homestream.admin")
router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users")
def list_users(db: Session = Depends(get_db), _=Depends(require_admin)):
    rows = db.scalars(select(User).order_by(User.id)).all()
    return {"items": [{"id": u.id, "username": u.username, "role": u.role} for u in rows]}


@router.post("/users", status_code=201)
def create_user(body: UserCreate, db: Session = Depends(get_db), _=Depends(require_admin)):
    if db.scalar(select(User.id).where(User.username == body.username)):
        raise HTTPException(409, "Username already exists")
    u = User(username=body.username, password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"id": u.id, "username": u.username, "role": u.role}


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if user_id == admin.id:
        raise HTTPException(400, "Cannot delete yourself")
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    if u.role == "admin":
        admins = db.scalar(select(func.count(User.id)).where(User.role == "admin"))
        if admins <= 1:
            raise HTTPException(400, "Cannot delete the last admin")
    db.delete(u)
    db.commit()


@router.post("/rescan")
async def rescan(_=Depends(require_admin)):
    settings = get_settings()
    stats = await run_in_threadpool(full_scan_threadsafe, settings.music_dir)
    return stats


@router.get("/updates")
async def update_status(force: bool = Query(default=False), _=Depends(require_admin)):
    """Current-vs-latest version (M8 updater).

    Cached for a day; ?force=true bypasses the cache. Disabled installs
    (HS_UPDATE_CHECK=0) get {"enabled": false} without any network call.
    """
    return await run_in_threadpool(updates.get_status, force)