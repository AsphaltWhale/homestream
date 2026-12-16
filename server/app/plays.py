"""M6 listening stats: recording plays from the streaming endpoints.

A "play" is recorded when a client starts a stream (original or HLS
master playlist). Re-requests of the same track by the same user within
`settings.play_dedup_s` seconds are ignored — <audio> elements and hls.js
re-request the same file on seek/buffer, and we don't want those counted
as separate plays.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import PlayHistory, User

log = logging.getLogger("homestream.plays")

# SQLite stores/reads datetimes naive, so work in naive UTC everywhere here.
def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def client_label(user_agent: str | None) -> str:
    """Coarse client bucket from the User-Agent header."""
    ua = (user_agent or "").lower()
    if "android" in ua or "exo" in ua or "okhttp" in ua:
        return "android"
    if "tauri" in ua or "homestream" in ua:
        return "desktop"
    return "web"


def record_play(
    db: Session,
    user: User,
    track_id: int,
    source: str,
    client: str = "web",
) -> bool:
    """Record one play unless the same user+track was recorded recently.

    Returns True if a new row was written. Never raises: stats must not
    break playback.
    """
    try:
        settings = get_settings()
        now = _utcnow()
        cutoff = now - timedelta(seconds=settings.play_dedup_s)
        recent = db.scalar(
            select(PlayHistory.id)
            .where(
                PlayHistory.user_id == user.id,
                PlayHistory.track_id == track_id,
                PlayHistory.played_at >= cutoff,
            )
            .limit(1)
        )
        if recent is not None:
            return False
        db.add(
            PlayHistory(
                user_id=user.id,
                track_id=track_id,
                played_at=now,
                source=source,
                client=client,
            )
        )
        db.commit()
        return True
    except Exception:  # pragma: no cover — stats must never break streaming
        log.exception("Failed to record play (track %s)", track_id)
        db.rollback()
        return False