"""Database engine/session setup (SQLite, WAL)."""
from __future__ import annotations

from sqlalchemy import create_engine, event, orm
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

_settings = get_settings()

engine = create_engine(
    _settings.database_url,
    connect_args={"check_same_thread": False},
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


# Additive migration for databases created before a column existed (the
# project deliberately has no Alembic; SQLite ADD COLUMN is cheap and safe).
_NEW_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "albums": [
        ("mb_release_group_id", "VARCHAR(36)"),
        ("enriched_at", "DATETIME"),
        ("metadata_provider", "VARCHAR(16)"),
    ],
    "tracks": [
        ("genre", "VARCHAR(128)"),
    ],
}


def _ensure_columns() -> None:
    from sqlalchemy import inspect, text

    with engine.begin() as conn:
        inspector = inspect(conn)
        for table, columns in _NEW_COLUMNS.items():
            if not inspector.has_table(table):
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, col_type in columns:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}"))


def init_db() -> None:
    from . import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(engine)
    _ensure_columns()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()