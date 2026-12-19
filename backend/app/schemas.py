"""Pydantic models for API requests and responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _clean_playlist_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Playlist name must be text.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Playlist name cannot be empty.")
    if len(cleaned) > 100:
        raise ValueError("Playlist name must be 100 characters or fewer.")
    return cleaned


class Track(BaseModel):
    id: str
    title: str
    artist: str
    album: str | None = None
    duration: float | None = None
    source_type: Literal["upload", "import"]
    provider: str
    is_external: bool
    audio_url: str | None = None
    artwork_url: str | None = None
    original_url: str | None = None
    embed_url: str | None = None
    embed_height: int | None = None
    license_url: str | None = None
    mime_type: str | None = None
    file_size: int | None = None
    date_added: str


class PlaylistSummary(BaseModel):
    id: str
    name: str
    track_count: int
    total_duration: float
    created_at: str


class PlaylistDetail(PlaylistSummary):
    tracks: list[Track]


class PlaylistCreate(BaseModel):
    name: str = Field(max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return _clean_playlist_name(value)


class PlaylistUpdate(BaseModel):
    name: str = Field(max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return _clean_playlist_name(value)


class PlaylistTrackAdd(BaseModel):
    track_id: str = Field(min_length=1, max_length=64)


class ReorderRequest(BaseModel):
    track_ids: list[str]


class ImportRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    playlist_id: str = Field(min_length=1, max_length=64)


class ImportPreviewRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class ImportResponse(BaseModel):
    status: Literal["imported", "existing"]
    mode: Literal["downloaded", "external"]
    message: str
    track: Track
    playlist_id: str
    added_to_playlist: bool


class JobStage(BaseModel):
    key: str
    label: str
    status: Literal["active", "done", "failed"]
    message: str | None = None
    percent: int | None = None


class ExternalOffer(BaseModel):
    provider: str
    provider_label: str
    title: str
    artist: str
    artwork_url: str | None = None
    embed_url: str
    embed_height: int | None = None
    duration: float | None = None
    original_url: str


class MediaPreview(BaseModel):
    url: str
    source_url: str
    final_url: str | None = None
    redirected: bool = False
    provider: str
    provider_label: str
    source_host: str | None = None
    filename: str | None = None
    content_type: str | None = None
    format: str | None = None
    format_label: str | None = None
    kind: Literal["audio", "video", "page", "unsupported", "external"]
    compatibility: Literal["direct", "convert_to_mp3", "external_embed", "unsupported"]
    compatible: bool
    action_label: str
    reason: str | None = None
    size_bytes: int | None = None
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    duration: float | None = None
    artwork_url: str | None = None
    license_url: str | None = None
    already_in_library: bool = False
    existing_track_id: str | None = None
    external_offer: ExternalOffer | None = None


class ImportJobAccepted(BaseModel):
    job_id: str
    status_url: str


class ImportJobStatus(BaseModel):
    id: str
    url: str
    playlist_id: str
    status: Literal["queued", "running", "completed", "failed", "external_only"]
    message: str
    percent: int | None = None
    stages: list[JobStage]
    result: ImportResponse | None = None
    external_offer: ExternalOffer | None = None
    error: str | None = None
    error_code: str | None = None
    created_at: str
    updated_at: str
