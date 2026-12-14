"""Application settings (env prefix HS_)."""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HS_", env_file=".env", extra="ignore")

    music_dir: Path = Path("./music")
    data_dir: Path = Path("./data")
    secret_key: str = ""
    access_ttl_min: int = 720
    admin_user: str = "admin"
    admin_password: str = ""
    rescan_interval_min: int = 60
    cors_origins: str = "*"
    database_url: str = ""


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.music_dir = s.music_dir.resolve()
    s.data_dir = s.data_dir.resolve()
    s.music_dir.mkdir(parents=True, exist_ok=True)
    s.data_dir.mkdir(parents=True, exist_ok=True)
    if not s.secret_key:
        key_file = s.data_dir / "secret.key"
        if key_file.exists():
            s.secret_key = key_file.read_text().strip()
        else:
            s.secret_key = secrets.token_hex(32)
            key_file.write_text(s.secret_key)
            try:
                os.chmod(key_file, 0o600)
            except OSError:
                pass
    if not s.database_url:
        s.database_url = f"sqlite:///{(s.data_dir / 'homestream.db').as_posix()}"
    return s