"""Homestream CLI: python -m app.cli <command>."""
from __future__ import annotations

import argparse
import sys

from .config import get_settings
from .db import SessionLocal, init_db
from .models import User
from .scanner import full_scan_threadsafe
from .security import hash_password


def cmd_init_db(_args):
    init_db()
    print("Database initialized.")


def cmd_create_user(args):
    init_db()
    db = SessionLocal()
    try:
        from sqlalchemy import select

        if db.scalar(select(User.id).where(User.username == args.username)):
            print(f"User '{args.username}' already exists.", file=sys.stderr)
            sys.exit(1)
        db.add(User(username=args.username, password_hash=hash_password(args.password), role=args.role))
        db.commit()
        print(f"User '{args.username}' created with role '{args.role}'.")
    finally:
        db.close()


def cmd_rescan(_args):
    settings = get_settings()
    stats = full_scan_threadsafe(settings.music_dir)
    print(f"Scan done: {stats}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="homestream")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="Create database schema")

    p_user = sub.add_parser("create-user", help="Create a user")
    p_user.add_argument("username")
    p_user.add_argument("password")
    p_user.add_argument("--role", choices=["admin", "user"], default="user")

    sub.add_parser("rescan", help="Full library rescan")

    args = parser.parse_args(argv)
    {"init-db": cmd_init_db, "create-user": cmd_create_user, "rescan": cmd_rescan}[args.command](args)


if __name__ == "__main__":
    main()