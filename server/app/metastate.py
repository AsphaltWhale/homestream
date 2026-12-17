"""Thread-safe status of the background metadata-enrichment run.

Same pattern as scanstate: public and minimal — progress counters plus the
tail of recent events for the admin UI, no library contents beyond album
titles being processed.
"""
from __future__ import annotations

import threading
import time

MAX_EVENTS = 50

_lock = threading.Lock()
_state: dict = {
    "running": False,
    "started_at": None,   # epoch seconds of the current/last run start
    "last_run_at": None,  # epoch seconds when the last run finished
    "last_stats": None,   # stats dict of the last finished run
    "events": [],         # [{"at": epoch, "status": str, "album": str, "note": str}]
}


def mark_start() -> None:
    with _lock:
        _state["running"] = True
        _state["started_at"] = time.time()


def mark_finish(stats: dict | None) -> None:
    with _lock:
        _state["running"] = False
        _state["last_run_at"] = time.time()
        _state["last_stats"] = dict(stats) if stats else stats


def add_event(status: str, album: str, note: str = "") -> None:
    with _lock:
        _state["events"].append({
            "at": time.time(), "status": status, "album": album, "note": note,
        })
        del _state["events"][:-MAX_EVENTS]


def snapshot() -> dict:
    with _lock:
        return {**_state, "events": list(_state["events"])}