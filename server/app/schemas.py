"""Pydantic schemas (request bodies; responses are plain dicts)."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, model_validator


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=6, max_length=1024)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: "UserOut"


class UserOut(BaseModel):
    id: int
    username: str
    role: str


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=1024)
    role: str = Field(default="user", pattern=r"^(admin|user)$")


class PlaylistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class PlaylistItemCreate(BaseModel):
    track_id: int
    position: int | None = None


class ApplyMetadataRequest(BaseModel):
    """A metadata candidate chosen in the UI (or auto-run).

    ``id`` is provider-specific (a Deezer album id or a MusicBrainz
    release-group id); ``provider`` defaults to the configured source
    (Deezer). ``mb_release_group_id`` is the legacy MusicBrainz-only
    spelling and is still accepted; it implies ``provider="musicbrainz"``.
    """

    provider: str | None = Field(default=None, pattern=r"^(musicbrainz|deezer)$")
    id: str | None = Field(default=None, min_length=4, max_length=64)
    mb_release_group_id: str | None = Field(
        default=None, min_length=16, max_length=64, pattern=r"^[0-9a-fA-F-]+$"
    )
    title: str | None = Field(default=None, max_length=500)
    artist: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _require_one_id(self):
        if not self.id and not self.mb_release_group_id:
            raise ValueError("one of id / mb_release_group_id is required")
        if self.provider is None:
            # No explicit provider: the legacy mb_release_group_id spelling
            # is MusicBrainz-only, everything else goes to the default source.
            self.provider = "musicbrainz" if self.mb_release_group_id else "deezer"
        if self.mb_release_group_id and self.provider != "musicbrainz":
            raise ValueError("mb_release_group_id implies provider=musicbrainz")
        return self


def sanitize_filename(name: str) -> str:
    """Keep only safe characters; prevent path traversal."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^\w\s.\-]", "_", name, flags=re.UNICODE).strip()
    name = re.sub(r"\s+", " ", name)
    name = name.lstrip(".")
    return name[:255] or "unnamed"


TokenResponse.model_rebuild()