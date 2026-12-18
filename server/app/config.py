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
    # M2: streaming
    hls_bitrates: str = "96,160,320"  # kbps AAC ladder
    hls_segment_s: int = 4
    hls_cache_gb: int = 20
    # M6: listening stats — ignore repeat requests of the same track
    # within this window (seek/buffer re-requests shouldn't count as plays)
    play_dedup_s: int = 600
    # M7+: metadata enrichment — tidy track/album names after a scan.
    # HS_METADATA_PROVIDER picks the source: "deezer" (default — reachable
    # everywhere, no rate-limit etiquette beyond a gentle throttle) or
    # "musicbrainz" (the canonical source, reachable only when the network
    # allows it). Auto-pass runs in the background; HS_METADATA_AUTO=0
    # disables it, HS_METADATA_BASE_URL allows a MusicBrainz mirror.
    metadata_auto: bool = True
    metadata_provider: str = "deezer"
    metadata_base_url: str = "https://musicbrainz.org/ws/2"
    # M8: updater — check GitHub releases for a newer version (admin panel
    # banner + Windows tray). Result is cached for a day; HS_UPDATE_CHECK=0
    # disables the outbound check entirely (air-gapped installs).
    update_check: bool = True

    @property
    def bitrate_ladder(self) -> list[int]:
        out = []
        for part in self.hls_bitrates.split(","):
            part = part.strip()
            if part.isdigit():
                out.append(int(part))
        return out or [96, 160, 320]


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