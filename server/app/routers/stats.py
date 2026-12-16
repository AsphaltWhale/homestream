"""M6 listening stats: play history, summary, top tracks/artists/albums.

All endpoints are scoped to the authenticated user. Times in responses are
UTC ISO-8601 with a trailing Z (play_history stores naive UTC).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import Album, Artist, PlayHistory, Track, User
from .library import _track_dict

router = APIRouter(prefix="/api", tags=["stats"])

HISTORY_MAX = 200
TOP_MAX = 50


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _cutoff(days: int | None) -> datetime | None:
    if days is None:
        return None
    return _utcnow() - timedelta(days=days)


@router.get("/history")
def history(
    limit: int = Query(default=50, ge=1, le=HISTORY_MAX),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Recent plays of the current user, newest first."""
    total = db.scalar(
        select(func.count(PlayHistory.id)).where(PlayHistory.user_id == user.id)
    ) or 0
    rows = db.execute(
        select(PlayHistory, Track)
        .join(Track, Track.id == PlayHistory.track_id)
        .where(PlayHistory.user_id == user.id)
        .order_by(PlayHistory.played_at.desc(), PlayHistory.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = []
    for ph, t in rows:
        item = _track_dict(t)
        item["played_at"] = ph.played_at.isoformat() + "Z"
        item["source"] = ph.source
        item["client"] = ph.client
        items.append(item)
    return {"total": total, "items": items}


@router.get("/stats/summary")
def summary(
    days: int | None = Query(default=None, ge=1, le=3650),  # None = all time
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Play counts, listening time and daily activity for the current user."""
    cutoff = _cutoff(days)
    conds = [PlayHistory.user_id == user.id]
    if cutoff is not None:
        conds.append(PlayHistory.played_at >= cutoff)

    plays = db.scalar(select(func.count(PlayHistory.id)).where(*conds)) or 0
    listening_s = db.scalar(
        select(func.coalesce(func.sum(Track.duration_s), 0.0))
        .join(PlayHistory, PlayHistory.track_id == Track.id)
        .where(*conds)
    ) or 0.0
    unique_tracks = db.scalar(
        select(func.count(func.distinct(PlayHistory.track_id))).where(*conds)
    ) or 0
    unique_artists = db.scalar(
        select(func.count(func.distinct(Track.artist_id)))
        .join(PlayHistory, PlayHistory.track_id == Track.id)
        .where(*conds, Track.artist_id.isnot(None))
    ) or 0

    daily = []
    if cutoff is not None:
        dq = (
            select(
                func.date(PlayHistory.played_at).label("day"),
                func.count(PlayHistory.id).label("plays"),
                func.coalesce(func.sum(Track.duration_s), 0.0).label("seconds"),
            )
            .join(Track, Track.id == PlayHistory.track_id)
            .where(*conds)
            .group_by("day")
            .order_by("day")
        )
        daily = [
            {"date": row.day, "plays": row.plays, "seconds": round(float(row.seconds), 1)}
            for row in db.execute(dq)
        ]

    return {
        "days": days,
        "plays": plays,
        "listening_s": round(float(listening_s), 1),
        "unique_tracks": unique_tracks,
        "unique_artists": unique_artists,
        "daily": daily,
    }


@router.get("/stats/top")
def top(
    kind: str = Query(default="tracks", pattern="^(tracks|artists|albums)$"),
    days: int | None = Query(default=None, ge=1, le=3650),  # None = all time
    limit: int = Query(default=10, ge=1, le=TOP_MAX),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Most-played tracks, artists or albums of the current user."""
    cutoff = _cutoff(days)
    conds = [PlayHistory.user_id == user.id]
    if cutoff is not None:
        conds.append(PlayHistory.played_at >= cutoff)

    if kind == "tracks":
        q = (
            select(
                Track,
                func.count(PlayHistory.id).label("plays"),
                func.coalesce(func.sum(Track.duration_s), 0.0).label("seconds"),
            )
            .join(PlayHistory, PlayHistory.track_id == Track.id)
            .where(*conds)
            .group_by(Track.id)
            .order_by(func.count(PlayHistory.id).desc(), Track.title)
            .limit(limit)
        )
        items = []
        for t, plays, seconds in db.execute(q):
            item = _track_dict(t)
            item["plays"] = plays
            item["seconds"] = round(float(seconds), 1)
            items.append(item)
        return {"kind": kind, "days": days, "items": items}

    if kind == "artists":
        q = (
            select(
                Artist,
                func.count(PlayHistory.id).label("plays"),
                func.coalesce(func.sum(Track.duration_s), 0.0).label("seconds"),
            )
            .join(Track, Track.artist_id == Artist.id)
            .join(PlayHistory, PlayHistory.track_id == Track.id)
            .where(*conds)
            .group_by(Artist.id)
            .order_by(func.count(PlayHistory.id).desc(), Artist.name)
            .limit(limit)
        )
        items = [
            {
                "id": a.id,
                "name": a.name,
                "plays": plays,
                "seconds": round(float(seconds), 1),
            }
            for a, plays, seconds in db.execute(q)
        ]
        return {"kind": kind, "days": days, "items": items}

    # albums
    q = (
        select(
            Album,
            func.count(PlayHistory.id).label("plays"),
            func.coalesce(func.sum(Track.duration_s), 0.0).label("seconds"),
        )
        .join(Track, Track.album_id == Album.id)
        .join(PlayHistory, PlayHistory.track_id == Track.id)
        .where(*conds)
        .group_by(Album.id)
        .order_by(func.count(PlayHistory.id).desc(), Album.title)
        .limit(limit)
    )
    items = []
    for a, plays, seconds in db.execute(q):
        items.append(
            {
                "id": a.id,
                "title": a.title,
                "artist": a.artist.name if a.artist else None,
                "plays": plays,
                "seconds": round(float(seconds), 1),
            }
        )
    return {"kind": kind, "days": days, "items": items}