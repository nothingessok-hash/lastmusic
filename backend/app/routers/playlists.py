"""Playlist routes: create, rename, delete, add/remove tracks, reorder."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.context import AppContext
from app.schemas import (
    PlaylistCreate,
    PlaylistDetail,
    PlaylistSummary,
    PlaylistTrackAdd,
    PlaylistUpdate,
    ReorderRequest,
)

router = APIRouter(prefix="/api/playlists", tags=["playlists"])


def _context(request: Request) -> AppContext:
    return request.app.state.ctx


@router.get("", response_model=list[PlaylistSummary])
def list_playlists(request: Request) -> list[dict]:
    return _context(request).playlists.list()


@router.post("", response_model=PlaylistSummary, status_code=201)
def create_playlist(payload: PlaylistCreate, request: Request) -> dict:
    return _context(request).playlists.create(payload.name)


@router.get("/{playlist_id}", response_model=PlaylistDetail)
def get_playlist(playlist_id: str, request: Request) -> dict:
    return _context(request).playlists.get_detail(playlist_id)


@router.patch("/{playlist_id}", response_model=PlaylistSummary)
def rename_playlist(playlist_id: str, payload: PlaylistUpdate, request: Request) -> dict:
    return _context(request).playlists.rename(playlist_id, payload.name)


@router.delete("/{playlist_id}", status_code=204)
def delete_playlist(playlist_id: str, request: Request) -> Response:
    _context(request).playlists.delete(playlist_id)
    return Response(status_code=204)


@router.post("/{playlist_id}/tracks", response_model=PlaylistDetail)
def add_track(playlist_id: str, payload: PlaylistTrackAdd, request: Request) -> dict:
    return _context(request).playlists.add_track(playlist_id, payload.track_id)


@router.delete("/{playlist_id}/tracks/{track_id}", response_model=PlaylistDetail)
def remove_track(playlist_id: str, track_id: str, request: Request) -> dict:
    return _context(request).playlists.remove_track(playlist_id, track_id)


@router.put("/{playlist_id}/order", response_model=PlaylistDetail)
def reorder_tracks(playlist_id: str, payload: ReorderRequest, request: Request) -> dict:
    return _context(request).playlists.reorder(playlist_id, payload.track_ids)
