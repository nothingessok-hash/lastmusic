"""Music library routes: list, upload, stream, artwork and delete."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from app.context import AppContext
from app.errors import AppError, NotFoundError
from app.schemas import Track
from app.services.metadata import UPLOAD_EXTENSIONS

router = APIRouter(prefix="/api/tracks", tags=["tracks"])
RANGE_PATTERN = re.compile(r"^bytes=(\d*)-(\d*)$", re.IGNORECASE)
CHUNK_SIZE = 512 * 1024


def _context(request: Request) -> AppContext:
    return request.app.state.ctx


def _safe_filename(raw_name: str | None) -> str:
    name = (raw_name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = name.replace("\x00", "").strip()
    return name[:255]


def _parse_range(header: str, size: int) -> tuple[int, int, int] | None:
    """Parse one byte range. Return (start, end, length), or None when invalid."""
    if size <= 0:
        return None
    match = RANGE_PATTERN.fullmatch(header.strip())
    if match is None:
        return None
    start_text, end_text = match.groups()
    if not start_text and not end_text:
        return None
    if not start_text:
        suffix = int(end_text)
        if suffix <= 0:
            return None
        start = max(size - suffix, 0)
        end = size - 1
    else:
        start = int(start_text)
        if start >= size:
            return None
        end = int(end_text) if end_text else size - 1
        if end < start:
            return None
        end = min(end, size - 1)
    return start, end, end - start + 1


@router.get("", response_model=list[Track])
def list_tracks(request: Request) -> list[dict]:
    return _context(request).tracks.list()


@router.post("/upload", response_model=Track, status_code=201)
async def upload_track(
    request: Request,
    file: UploadFile = File(...),
    playlist_id: str | None = Form(default=None),
) -> dict:
    context = _context(request)
    filename = _safe_filename(file.filename)
    extension = Path(filename).suffix.lower()
    if extension not in UPLOAD_EXTENSIONS:
        await file.close()
        raise AppError(
            "Only MP3, WAV, FLAC, and OGG audio files can be uploaded.",
            status_code=400,
            code="unsupported_format",
        )

    playlist_id = playlist_id.strip() if playlist_id else None
    if playlist_id:
        context.playlists.ensure_exists(playlist_id)

    limit = context.settings.max_upload_bytes
    limit_mb = limit // (1024 * 1024)
    temp_path = context.storage.new_temp_path()
    try:
        total = 0
        with open(temp_path, "wb") as output:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise AppError(
                        f"The file is larger than the {limit_mb} MB upload limit.",
                        status_code=413,
                        code="file_too_large",
                    )
                output.write(chunk)
        if total == 0:
            raise AppError(
                "The selected file is empty.", status_code=400, code="empty_file"
            )
        track = context.library.add_audio_file(
            temp_path, filename, source_type="upload", provider="upload"
        )
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    if playlist_id:
        try:
            context.playlists.add_track(playlist_id, track["id"])
        except Exception:
            context.library.delete_track(track["id"])
            raise
    return track


@router.get("/{track_id}", response_model=Track)
def get_track(track_id: str, request: Request) -> dict:
    return _context(request).tracks.get(track_id)


@router.get("/{track_id}/audio")
def stream_audio(track_id: str, request: Request) -> Response:
    context = _context(request)
    record = context.tracks.get_record(track_id)
    if record["is_external"] or not record["audio_file"]:
        raise NotFoundError(
            "This track is an external embed. It has no stored audio file.",
            code="no_audio_file",
        )
    path = context.storage.audio_path(record["audio_file"])
    if not path.is_file():
        raise NotFoundError(
            "The audio file is missing from storage.", code="audio_file_missing"
        )

    size = path.stat().st_size
    if size <= 0:
        raise NotFoundError("The audio file is empty.", code="audio_file_missing")

    range_header = request.headers.get("range")
    start, end, status_code = 0, size - 1, 200
    if range_header:
        parsed = _parse_range(range_header, size)
        if parsed is None:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
            )
        start, end, _length = parsed
        status_code = 206

    length = end - start + 1
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
        "Cache-Control": "private, max-age=3600",
    }
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"

    media_type = record["mime_type"] or "application/octet-stream"

    def file_chunks():
        with open(path, "rb") as audio_file:
            audio_file.seek(start)
            remaining = length
            while remaining > 0:
                data = audio_file.read(min(CHUNK_SIZE, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        file_chunks(), status_code=status_code, media_type=media_type, headers=headers
    )


@router.get("/{track_id}/artwork")
def get_artwork(track_id: str, request: Request) -> Response:
    context = _context(request)
    record = context.tracks.get_record(track_id)
    artwork_file = record.get("artwork_file")
    if not artwork_file:
        raise NotFoundError("This track has no stored artwork.", code="artwork_not_found")
    path = context.storage.artwork_path(artwork_file)
    if not path.is_file():
        raise NotFoundError("Artwork not found.", code="artwork_not_found")
    return FileResponse(
        path,
        media_type=context.storage.artwork_media_type(artwork_file),
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.delete("/{track_id}", status_code=204)
def delete_track(track_id: str, request: Request) -> Response:
    _context(request).library.delete_track(track_id)
    return Response(status_code=204)
