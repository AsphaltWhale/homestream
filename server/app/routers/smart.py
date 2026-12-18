"""M7 smart playlists and radio — computed on request, no new tables.

Smart playlists are stateless queries over the library plus the current
user's own play history (M6): recently played, most played, newest, random,
by genre, by decade. "Radio" builds a queue around a seed (track, album or
artist): the seed first, then same-album tracks, then the rest of the
artist, then same-genre tracks (other artists), and finally random library
tracks as filler — the Jellyfin-style "similar tracks" idea. Nothing is
stored, so there is never anything to keep in sync.
"""
from __future__ import annotations

import random

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import Album, Artist, PlayHistory, Track, User
from .library import _track_dict
from .stats import _cutoff

router = APIRouter(prefix="/api/smart", tags=["smart"])

SMART_MAX = 500
RADIO_MAX = 200


@router.get("/genres")
def list_genres(db: Session = Depends(get_db), _=Depends(get_current_user)):
    """Genres present in the library with track counts (case-insensitive)."""
    rows = db.execute(
        select(
            func.lower(Track.genre).label("genre"),
            func.count(Track.id).label("count"),
        )
        .where(Track.genre.isnot(None), Track.genre != "")
        .group_by("genre")
        .order_by(func.count(Track.id).desc(), "genre")
    ).all()
    return {"items": [{"genre": r.genre, "count": r.count} for r in rows]}


@router.get("/decades")
def list_decades(db: Session = Depends(get_db), _=Depends(get_current_user)):
    """Decades present in the library (album years), oldest first."""
    rows = db.execute(
        select(Album.year, func.count(Track.id))
        .join(Track, Track.album_id == Album.id)
        .where(Album.year.isnot(None))
        .group_by(Album.year)
    ).all()
    decades: dict[int, int] = {}
    for year, count in rows:
        d = year - year % 10
        decades[d] = decades.get(d, 0) + count
    return {"items": [{"decade": d, "count": c} for d, c in sorted(decades.items())]}


@router.get("/tracks")
def smart_tracks(
    kind: str = Query(pattern=r"^(recent|frequent|new|random|genre|decade)$"),
    genre: str | None = Query(default=None, max_length=128),
    decade: int | None = Query(default=None, ge=1900, le=2090),
    days: int | None = Query(default=None, ge=1, le=3650),  # frequent window
    limit: int = Query(default=50, ge=1, le=SMART_MAX),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """One smart-playlist selection. ``recent``/``frequent`` use the current
    user's play history; the rest query the whole library."""
    if kind in ("genre", "decade"):
        if kind == "genre" and not (genre or "").strip():
            raise HTTPException(422, "genre parameter is required for kind=genre")
        if kind == "decade" and decade is None:
            raise HTTPException(422, "decade parameter is required for kind=decade")

    tracks: list[Track] = []
    extra: dict[int, dict] = {}

    if kind == "recent":
        for t, last_play in db.execute(
            select(Track, func.max(PlayHistory.played_at).label("last_play"))
            .join(PlayHistory, PlayHistory.track_id == Track.id)
            .where(PlayHistory.user_id == user.id)
            .group_by(Track.id)
            .order_by(func.max(PlayHistory.played_at).desc(), Track.title)
            .limit(limit)
        ).all():
            tracks.append(t)
            extra[t.id] = {"played_at": last_play.isoformat() + "Z" if last_play else None}
    elif kind == "frequent":
        conds = [PlayHistory.user_id == user.id]
        cutoff = _cutoff(days)
        if cutoff is not None:
            conds.append(PlayHistory.played_at >= cutoff)
        for t, plays in db.execute(
            select(Track, func.count(PlayHistory.id).label("plays"))
            .join(PlayHistory, PlayHistory.track_id == Track.id)
            .where(*conds)
            .group_by(Track.id)
            .order_by(func.count(PlayHistory.id).desc(), Track.title)
            .limit(limit)
        ).all():
            tracks.append(t)
            extra[t.id] = {"plays": plays}
    elif kind == "new":
        tracks = list(db.scalars(
            select(Track).order_by(Track.added_at.desc(), Track.id.desc()).limit(limit)
        ).all())
    elif kind == "random":
        tracks = list(db.scalars(select(Track).order_by(func.random()).limit(limit)).all())
    elif kind == "genre":
        tracks = list(
            db.execute(
                select(Track)
                .outerjoin(Artist, Track.artist_id == Artist.id)
                .outerjoin(Album, Track.album_id == Album.id)
                .where(func.lower(Track.genre) == genre.strip().casefold())
                .order_by(Artist.name, Album.title, Track.disc_no, Track.track_no, Track.title)
                .limit(limit)
            )
            .unique()
            .scalars()
            .all()
        )
    else:  # decade
        tracks = list(
            db.execute(
                select(Track)
                .join(Album, Track.album_id == Album.id)
                .outerjoin(Artist, Track.artist_id == Artist.id)
                .where(Album.year.between(decade, decade + 9))
                .order_by(Album.year, Album.title, Track.disc_no, Track.track_no, Track.title)
                .limit(limit)
            )
            .unique()
            .scalars()
            .all()
        )

    out = []
    for t in tracks:
        item = _track_dict(t)
        item.update(extra.get(t.id, {}))
        out.append(item)
    return {"kind": kind, "total": len(out), "items": out}


@router.get("/radio")
def radio(
    artist_id: int | None = None,
    album_id: int | None = None,
    track_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=RADIO_MAX),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """Radio queue around a seed: seed → album → artist → genre → random.

    At least one of ``artist_id`` / ``album_id`` / ``track_id`` is required.
    Tracks are deduplicated; within each group the order is shuffled so
    repeated radios feel fresh.
    """
    if artist_id is None and album_id is None and track_id is None:
        raise HTTPException(422, "one of artist_id / album_id / track_id is required")

    seed: Track | None = None
    if track_id is not None:
        seed = db.get(Track, track_id)
        if seed is None:
            raise HTTPException(404, "Track not found")
    if album_id is not None and db.get(Album, album_id) is None:
        raise HTTPException(404, "Album not found")
    if artist_id is not None and db.get(Artist, artist_id) is None:
        raise HTTPException(404, "Artist not found")

    # Resolve the full context from whatever the seed carries.
    if seed is not None:
        album_id = album_id if album_id is not None else seed.album_id
        artist_id = artist_id if artist_id is not None else seed.artist_id
    elif album_id is not None:
        artist_id = artist_id if artist_id is not None else db.get(Album, album_id).artist_id

    seen: set[int] = set()
    queue: list[Track] = []

    def take(rows) -> None:
        for t in rows:
            if len(queue) >= limit:
                return
            if t.id in seen:
                continue
            seen.add(t.id)
            queue.append(t)

    if seed is not None:
        queue.append(seed)
        seen.add(seed.id)

    if album_id is not None:
        rows = db.scalars(
            select(Track)
            .where(Track.album_id == album_id)
            .order_by(Track.disc_no.asc().nulls_last(), Track.track_no.asc().nulls_last())
        ).all()
        random.shuffle(rows)
        take(rows)

    if artist_id is not None:
        rows = db.scalars(select(Track).where(Track.artist_id == artist_id)).all()
        random.shuffle(rows)
        take(rows)

    # Genre context: the seed's genre, else the artist's dominant genre.
    genre = (seed.genre if seed is not None else None) or None
    if genre is None and artist_id is not None:
        row = db.execute(
            select(func.lower(Track.genre))
            .where(Track.artist_id == artist_id, Track.genre.isnot(None), Track.genre != "")
            .group_by(func.lower(Track.genre))
            .order_by(func.count(Track.id).desc())
            .limit(1)
        ).first()
        genre = row[0] if row else None
    if genre:
        rows = db.scalars(
            select(Track).where(func.lower(Track.genre) == genre.casefold())
        ).all()
        random.shuffle(rows)
        take(rows)

    if len(queue) < limit:
        # Overfetch, then dedup down to the limit (SQLite has no EXCEPT here).
        rows = db.scalars(select(Track).order_by(func.random()).limit(limit * 2)).all()
        random.shuffle(rows)
        take(rows)

    return {
        "seed": _track_dict(seed) if seed is not None else None,
        "items": [_track_dict(t) for t in queue],
    }