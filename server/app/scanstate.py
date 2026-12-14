"""Thread-safe library-scan status, polled by clients (desktop notifications).

Deliberately public and minimal (no auth): it only exposes whether a scan is
running and when the last one finished — no library contents.
"""
from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_state: dict = {
    "running": False,
    "started_at": None,   # epoch seconds of the current/last scan start
    "last_run_at": None,  # epoch seconds when the last scan finished
    "last_stats": None,   # stats dict of the last finished scan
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


def snapshot() -> dict:
    with _lock:
        return dict(_state)