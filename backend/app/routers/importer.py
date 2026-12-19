"""Link importer routes: synchronous import, background jobs and external fallback."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.context import AppContext
from app.schemas import (
    ImportJobAccepted,
    ImportJobStatus,
    ImportPreviewRequest,
    ImportRequest,
    ImportResponse,
    MediaPreview,
)

router = APIRouter(prefix="/api/import", tags=["importer"])


@router.post("/preview", response_model=MediaPreview)
def preview_link(payload: ImportPreviewRequest, request: Request) -> dict:
    """Recognise a link and show its source, file type, metadata and compatibility."""
    context: AppContext = request.app.state.ctx
    return context.import_service.preview_url(payload.url)


@router.post("", response_model=ImportResponse)
def import_link(payload: ImportRequest, request: Request) -> dict:
    """Synchronous import. External-only links return HTTP 409 with an explanation."""
    context: AppContext = request.app.state.ctx
    return context.import_service.import_url(payload.url, payload.playlist_id)


@router.post("/jobs", response_model=ImportJobAccepted, status_code=202)
def create_import_job(payload: ImportRequest, request: Request) -> dict:
    context: AppContext = request.app.state.ctx
    job = context.jobs.create_job(payload.url, payload.playlist_id)
    return {"job_id": job["id"], "status_url": f"/api/import/jobs/{job['id']}"}


@router.get("/jobs/{job_id}", response_model=ImportJobStatus)
def get_import_job(job_id: str, request: Request) -> dict:
    context: AppContext = request.app.state.ctx
    return context.jobs.get(job_id)


@router.post("/external", response_model=ImportResponse)
def add_external_embed(payload: ImportRequest, request: Request) -> dict:
    """Add an external playlist entry after the user accepts the offer."""
    context: AppContext = request.app.state.ctx
    return context.import_service.import_external(payload.url, payload.playlist_id)
