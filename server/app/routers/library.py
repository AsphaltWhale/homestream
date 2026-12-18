"""Library browse endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user, require_admin
from ..models import Album, Artist, Track
from ..schemas import ApplyMetadataRequest

router = APIRouter(prefix="/api/library", tags=["library"])

MAX_LIMIT = 500


@router.get("/scan-status")
def scan_status():
    """Public, minimal: whether a library scan is running right now."""
    from .. import scanstate

    return scanstate.snapshot()


def _track_dict(t: Track) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "artist": t.artist.name if t.artist else None,
        "album": t.album.title if t.album else None,
        "album_id": t.album_id,
        "track_no": t.track_no,
        "disc_no": t.disc_no,
        "duration_s": t.duration_s,
        "bitrate": t.bitrate,
        "sample_rate": t.sample_rate,
        "codec": t.codec,
        "genre": t.genre,
        "file_size": t.file_size,
        "has_cover": t.has_cover,
        "stream_url": f"/api/stream/{t.id}/original",
        "hls_url": f"/api/stream/{t.id}/hls/master.m3u8",
        "cover_url": f"/api/stream/covers/{t.id}",
    }


@router.get("/stats")
def stats(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return {
        "tracks": db.scalar(select(func.count(Track.id))),
        "albums": db.scalar(select(func.count(Album.id))),
        "artists": db.scalar(select(func.count(Artist.id))),
    }


@router.get("/artists")
def list_artists(
    search: str = Query(default="", max_length=200),
    limit: int = Query(default=100, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    q = select(Artist)
    if search:
        q = q.where(Artist.name_norm.like(f"%{search.casefold()}%"))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Artist.name).limit(limit).offset(offset)).all()
    return {
        "total": total,
        "items": [{"id": a.id, "name": a.name} for a in rows],
    }


def _album_cover_url(db: Session, album_id: int) -> str | None:
    """Cover URL for an album: first track (by disc/track order) with embedded art."""
    cover_track = db.scalar(
        select(Track.id)
        .where(Track.album_id == album_id, Track.has_cover.is_(True))
        .order_by(Track.disc_no.asc(), Track.track_no.asc())
        .limit(1)
    )
    return f"/api/stream/covers/{cover_track}" if cover_track else None


@router.get("/artists/{artist_id}/albums")
def artist_albums(artist_id: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    artist = db.get(Artist, artist_id)
    if artist is None:
        raise HTTPException(404, "Artist not found")
    albums = db.scalars(
        select(Album).where(Album.artist_id == artist_id).order_by(Album.title)
    ).all()
    return {
        "artist": {"id": artist.id, "name": artist.name},
        "items": [
            {"id": al.id, "title": al.title, "year": al.year,
             "track_count": db.scalar(select(func.count(Track.id)).where(Track.album_id == al.id)),
             "cover_url": _album_cover_url(db, al.id)}
            for al in albums
        ],
    }


@router.get("/albums")
def list_albums(
    search: str = Query(default="", max_length=200),
    limit: int = Query(default=100, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    q = select(Album)
    if search:
        q = q.where(Album.title_norm.like(f"%{search.casefold()}%"))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(
        q.outerjoin(Artist, Album.artist_id == Artist.id)
        .order_by(Album.title.asc(), Album.id.asc())
        .limit(limit)
        .offset(offset)
    ).unique().all()
    items = []
    for al in rows:
        items.append({
            "id": al.id,
            "title": al.title,
            "year": al.year,
            "artist": al.artist.name if al.artist else None,
            "track_count": db.scalar(select(func.count(Track.id)).where(Track.album_id == al.id)),
            "cover_url": _album_cover_url(db, al.id),
        })
    return {"total": total, "items": items}


@router.get("/albums/{album_id}")
def album_detail(album_id: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    album = db.get(Album, album_id)
    if album is None:
        raise HTTPException(404, "Album not found")
    tracks = db.scalars(
        select(Track).where(Track.album_id == album_id)
        .order_by(Track.disc_no.asc().nulls_last(), Track.track_no.asc().nulls_last())
    ).all()
    return {
        "id": album.id,
        "title": album.title,
        "year": album.year,
        "artist": album.artist.name if album.artist else None,
        "mb_release_group_id": album.mb_release_group_id,
        "metadata_provider": album.metadata_provider,
        "tracks": [_track_dict(t) for t in tracks],
    }


@router.get("/tracks")
def list_tracks(
    search: str = Query(default="", max_length=200),
    album_id: int | None = None,
    artist_id: int | None = None,
    sort: str = Query(default="title", pattern="^(title|artist|album|duration|added)$"),
    limit: int = Query(default=100, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    q = select(Track)
    if album_id is not None:
        q = q.where(Track.album_id == album_id)
    if artist_id is not None:
        q = q.where(Track.artist_id == artist_id)
    if search:
        like = f"%{search}%"
        q = q.where(or_(
            Track.title.like(like),
            Track.path.like(like),
            Track.artist_id.in_(select(Artist.id).where(Artist.name_norm.like(f"%{search.casefold()}%"))),
            Track.album_id.in_(select(Album.id).where(Album.title_norm.like(f"%{search.casefold()}%"))),
        ))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    order = {
        "title": Track.title.asc(),
        "artist": Artist.name.asc(),
        "album": Album.title.asc(),
        "duration": Track.duration_s.asc(),
        "added": Track.added_at.desc(),
    }[sort]
    q = q.outerjoin(Artist, Track.artist_id == Artist.id).outerjoin(Album, Track.album_id == Album.id)
    q = q.order_by(order).limit(limit).offset(offset)
    rows = db.execute(q).unique().scalars().all()
    return {"total": total, "items": [_track_dict(t) for t in rows]}


@router.get("/tracks/{track_id}")
def track_detail(track_id: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    t = db.get(Track, track_id)
    if t is None:
        raise HTTPException(404, "Track not found")
    return _track_dict(t)


# --- Metadata enrichment (MusicBrainz / Deezer) — admin-only ---


@router.get("/metadata/status")
def metadata_status(_=Depends(require_admin)):
    """Progress of the background enrichment pass (metastate snapshot)."""
    from .. import metastate

    return metastate.snapshot()


@router.post("/metadata/run")
def metadata_run(_=Depends(require_admin)):
    """Start the enrichment pass now over albums not processed yet."""
    from ..metadata import start_enrichment_thread

    if not start_enrichment_thread():
        raise HTTPException(409, "Enrichment already running")
    return {"started": True}


@router.post("/albums/{album_id}/identify")
def album_identify(album_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    """Search the configured provider for album candidates.

    Read-only: nothing changes until apply-metadata is called with a choice.
    """
    from ..metadata import MetadataError, search_candidates

    album = db.get(Album, album_id)
    if album is None:
        raise HTTPException(404, "Album not found")
    try:
        candidates = search_candidates(
            album.artist.name if album.artist else None, album.title
        )
    except MetadataError as exc:
        raise HTTPException(502, f"Metadata lookup failed: {exc}") from exc
    return {
        "album_id": album.id,
        "current": {
            "title": album.title,
            "artist": album.artist.name if album.artist else None,
            "year": album.year,
        },
        "candidates": candidates,
    }


@router.post("/albums/{album_id}/apply-metadata")
def album_apply_metadata(
    album_id: int,
    body: ApplyMetadataRequest,
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    """Apply a chosen candidate: rewrite album/track names, numbers and year
    in the DB (audio files are untouched)."""
    from ..metadata import MetadataError, apply_release_group

    album = db.get(Album, album_id)
    if album is None:
        raise HTTPException(404, "Album not found")
    try:
        result = apply_release_group(db, album_id, {
            "id": body.id or body.mb_release_group_id,
            "provider": body.provider,
            "title": body.title,
            "artist": body.artist,
        })
    except MetadataError as exc:
        raise HTTPException(502, str(exc)) from exc
    db.refresh(album)
    tracks = db.scalars(
        select(Track).where(Track.album_id == album_id)
        .order_by(Track.disc_no.asc().nulls_last(), Track.track_no.asc().nulls_last())
    ).all()
    return {
        **result,
        "album": {
            "id": album.id,
            "title": album.title,
            "year": album.year,
            "artist": album.artist.name if album.artist else None,
            "tracks": [_track_dict(t) for t in tracks],
        },
    }