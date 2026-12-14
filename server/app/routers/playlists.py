"""Personal playlists CRUD."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import Playlist, PlaylistItem, Track, User
from ..schemas import PlaylistCreate, PlaylistItemCreate

router = APIRouter(prefix="/api/playlists", tags=["playlists"])


def _playlist_dict(pl: Playlist, db: Session) -> dict:
    from .library import _track_dict

    items = []
    for item in sorted(pl.items, key=lambda i: i.position):
        if item.track is not None:
            items.append(_track_dict(item.track))
    return {"id": pl.id, "name": pl.name, "track_count": len(items), "items": items}


@router.get("")
def list_playlists(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Playlist).where(Playlist.user_id == user.id).order_by(Playlist.name)).all()
    return {"items": [_playlist_dict(pl, db) for pl in rows]}


@router.post("", status_code=201)
def create_playlist(body: PlaylistCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    exists = db.scalar(
        select(Playlist.id).where(Playlist.user_id == user.id, Playlist.name == body.name)
    )
    if exists:
        raise HTTPException(409, "Playlist with this name already exists")
    pl = Playlist(user_id=user.id, name=body.name)
    db.add(pl)
    db.commit()
    db.refresh(pl)
    return {"id": pl.id, "name": pl.name, "track_count": 0, "items": []}


@router.get("/{playlist_id}")
def get_playlist(playlist_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    pl = db.get(Playlist, playlist_id)
    if pl is None or pl.user_id != user.id:
        raise HTTPException(404, "Playlist not found")
    return _playlist_dict(pl, db)


@router.delete("/{playlist_id}", status_code=204)
def delete_playlist(playlist_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    pl = db.get(Playlist, playlist_id)
    if pl is None or pl.user_id != user.id:
        raise HTTPException(404, "Playlist not found")
    db.delete(pl)
    db.commit()


@router.post("/{playlist_id}/items", status_code=201)
def add_item(playlist_id: int, body: PlaylistItemCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    pl = db.get(Playlist, playlist_id)
    if pl is None or pl.user_id != user.id:
        raise HTTPException(404, "Playlist not found")
    if db.get(Track, body.track_id) is None:
        raise HTTPException(404, "Track not found")
    dup = db.scalar(
        select(PlaylistItem.id).where(PlaylistItem.playlist_id == playlist_id, PlaylistItem.track_id == body.track_id)
    )
    if dup:
        raise HTTPException(409, "Track already in playlist")
    position = body.position
    if position is None:
        position = (db.scalar(select(func.max(PlaylistItem.position)).where(PlaylistItem.playlist_id == playlist_id)) or -1) + 1
    db.add(PlaylistItem(playlist_id=playlist_id, track_id=body.track_id, position=position))
    db.commit()
    return {"ok": True, "position": position}


@router.delete("/{playlist_id}/items/{track_id}", status_code=204)
def remove_item(playlist_id: int, track_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    pl = db.get(Playlist, playlist_id)
    if pl is None or pl.user_id != user.id:
        raise HTTPException(404, "Playlist not found")
    item = db.scalar(
        select(PlaylistItem).where(PlaylistItem.playlist_id == playlist_id, PlaylistItem.track_id == track_id)
    )
    if item is None:
        raise HTTPException(404, "Item not found")
    db.delete(item)
    db.commit()