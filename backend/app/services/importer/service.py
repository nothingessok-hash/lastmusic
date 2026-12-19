"""Importer registry and the end-to-end URL import workflow."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import SplitResult, urlsplit

from app.errors import AppError, ConflictError, ImportFailure
from app.repositories.playlists import PlaylistRepository
from app.repositories.tracks import TrackRepository
from app.services.importer.base import (
    PROVIDER_LABELS,
    BaseImporter,
    ImportedMedia,
    ProgressCallback,
    emit_progress,
)
from app.services.importer.direct_audio import normalize_direct_url
from app.services.importer.network import parse_user_url
from app.services.library import LibraryService
from app.services.media_processing import AudioProcessor

logger = logging.getLogger(__name__)


@dataclass
class ImportOutcome:
    status: Literal["imported", "existing", "external_only"]
    mode: Literal["downloaded", "external"]
    message: str
    playlist_id: str
    track: dict[str, Any] | None = None
    added_to_playlist: bool = False
    external_offer: dict[str, Any] | None = None


class ImporterRegistry:
    def __init__(self, importers: list[BaseImporter]):
        self.importers = importers

    def find(self, url: str, parsed: SplitResult) -> BaseImporter | None:
        for importer in self.importers:
            if importer.can_handle(parsed, url):
                return importer
        return None


class ImportService:
    def __init__(
        self,
        registry: ImporterRegistry,
        library: LibraryService,
        playlists: PlaylistRepository,
        tracks: TrackRepository,
        processor: AudioProcessor,
    ):
        self.registry = registry
        self.library = library
        self.playlists = playlists
        self.tracks = tracks
        self.processor = processor

    # --- Public API ------------------------------------------------------
    def preview_url(self, raw_url: str) -> dict[str, Any]:
        """Recognise a link and return a preview without downloading or adding it."""
        url, parsed = parse_user_url(raw_url)
        importer = self.registry.find(url, parsed)
        if importer is None:
            raise ImportFailure(
                "This link is not supported. Use a direct audio or video file link, an Internet Archive item "
                "with an open license, or a YouTube, Vimeo, SoundCloud, or Spotify link.",
                status_code=422,
                code="unsupported_source",
            )
        try:
            probe = importer.inspect_media(url, parsed)
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Unexpected preview error for provider %s", importer.name)
            raise ImportFailure(
                "The link could not be analyzed because of an unexpected error.",
                status_code=500,
                code="import_error",
            ) from exc

        provider = probe.provider
        provider_label = PROVIDER_LABELS.get(provider, provider)
        source_host: str | None = None
        if provider == "direct":
            provider_label = "Direct file link"
            try:
                source_host = (urlsplit(probe.source_url).hostname or "").lower() or None
            except ValueError:
                source_host = None

        if probe.handling == "store":
            compatibility = "direct"
            compatible = True
            action_label = "Import this audio file"
        elif probe.handling == "convert":
            compatibility = "convert_to_mp3"
            compatible = True
            bitrate = self.processor.bitrate
            bitrate_label = bitrate[:-1] + " kbps" if bitrate.lower().endswith("k") else bitrate
            action_label = f"Extract audio and convert to MP3 ({bitrate_label})"
        elif probe.handling == "external":
            compatibility = "external_embed"
            compatible = bool(probe.embed_url and probe.external_id)
            action_label = "Add as external playlist entry"
            if not compatible:
                compatibility = "unsupported"
                action_label = "Cannot import"
                probe.reason = probe.reason or "The source did not provide a playable embed."
        else:
            compatibility = "unsupported"
            compatible = False
            action_label = "Cannot import"

        existing: dict[str, Any] | None = None
        if provider == "direct":
            existing = self.tracks.find_imported(
                provider="direct", original_url=normalize_direct_url(probe.source_url)
            )
        elif probe.external_id:
            if probe.handling == "external":
                existing = self.tracks.find_external(provider, probe.external_id)
            else:
                existing = self.tracks.find_imported(
                    provider=provider, external_id=probe.external_id
                )

        external_offer: dict[str, Any] | None = None
        if probe.handling == "external" and probe.embed_url and probe.external_id:
            external_offer = {
                "provider": provider,
                "provider_label": provider_label,
                "title": probe.title or "Untitled",
                "artist": probe.artist or "Unknown Artist",
                "artwork_url": probe.artwork_url,
                "embed_url": probe.embed_url,
                "embed_height": probe.embed_height,
                "duration": probe.duration,
                "original_url": probe.source_url,
            }

        return {
            "url": url,
            "source_url": probe.source_url,
            "final_url": probe.final_url,
            "redirected": bool(probe.redirected),
            "provider": provider,
            "provider_label": provider_label,
            "source_host": source_host,
            "filename": probe.filename_hint,
            "content_type": probe.content_type,
            "format": probe.media_format,
            "format_label": probe.format_label,
            "kind": probe.kind,
            "compatibility": compatibility,
            "compatible": compatible,
            "action_label": action_label,
            "reason": probe.reason,
            "size_bytes": probe.size_bytes,
            "title": probe.title,
            "artist": probe.artist,
            "album": probe.album,
            "duration": probe.duration,
            "artwork_url": probe.artwork_url,
            "license_url": probe.license_url,
            "already_in_library": existing is not None,
            "existing_track_id": existing["id"] if existing is not None else None,
            "external_offer": external_offer,
        }

    def import_url(self, raw_url: str, playlist_id: str) -> dict[str, object]:
        """Synchronous import for API callers. External-only links return HTTP 409."""
        outcome = self.start_import(raw_url, playlist_id)
        if outcome.external_offer is not None or outcome.track is None:
            raise ImportFailure(outcome.message, status_code=409, code="external_only")
        return self._response_from_outcome(outcome)

    def start_import(
        self,
        raw_url: str,
        playlist_id: str,
        progress: ProgressCallback | None = None,
    ) -> ImportOutcome:
        # Validate the playlist before any download so no work is wasted.
        playlist = self.playlists.get_detail(playlist_id)
        playlist_name = str(playlist["name"])

        url, parsed = parse_user_url(raw_url)
        emit_progress(progress, "analyzing", "Analyzing the link and identifying the source.")
        importer = self.registry.find(url, parsed)
        if importer is None:
            raise ImportFailure(
                "This link is not supported. Use a direct audio or video file link, an Internet Archive item "
                "with an open license, or a YouTube, Vimeo, SoundCloud, or Spotify link.",
                status_code=422,
                code="unsupported_source",
            )

        # A direct URL already imported can be reused before downloading again.
        if importer.name == "direct":
            existing = self.tracks.find_imported(
                provider="direct", original_url=normalize_direct_url(url)
            )
            if existing is not None:
                return self._reuse_existing(existing, playlist_id, playlist_name, progress)

        media: ImportedMedia | None = None
        processed = None
        try:
            try:
                if importer.name == "internet_archive":
                    media = importer.import_media(
                        url,
                        parsed,
                        progress,
                        known_external=lambda external_id: self.tracks.find_imported(
                            provider=importer.name, external_id=external_id
                        )
                        is not None,
                    )
                else:
                    media = importer.import_media(url, parsed, progress)
            except AppError:
                raise
            except Exception as exc:
                logger.exception("Unexpected importer error for provider %s", importer.name)
                raise ImportFailure(
                    "The import failed because of an unexpected error. No track was added.",
                    status_code=500,
                    code="import_error",
                ) from exc

            if media.kind == "external":
                return self._auto_external(media, playlist_id, playlist_name, progress)

            # Internet Archive and other stored sources can be matched by their provider ID.
            if media.provider != "direct" and media.external_id:
                existing = self.tracks.find_imported(
                    provider=media.provider, external_id=media.external_id
                )
                if existing is not None:
                    return self._reuse_existing(existing, playlist_id, playlist_name, progress)

            if media.temp_path is None:
                raise ImportFailure(
                    "The source did not provide a media file.",
                    status_code=502,
                    code="invalid_response",
                )

            audio_path = Path(media.temp_path)
            filename_hint = media.filename_hint
            fallback_title = media.fallback_title
            fallback_artist = media.fallback_artist
            fallback_album = media.fallback_album
            fallback_duration = media.fallback_duration
            artwork_bytes = None
            artwork_extension = None

            if media.process_to_mp3:
                if not self.processor.available:
                    raise ImportFailure(
                        "This link is a video or a format that needs conversion, but FFmpeg is not "
                        "available on the server. Install FFmpeg or imageio-ffmpeg and restart the app.",
                        status_code=503,
                        code="ffmpeg_unavailable",
                    )
                emit_progress(
                    progress,
                    "extracting",
                    "Extracting the audio track from the downloaded media with FFmpeg.",
                )
                emit_progress(
                    progress,
                    "converting",
                    f"Converting the audio to MP3 ({self.processor.bitrate} kbps).",
                )
                processed = self.processor.extract_to_mp3(
                    audio_path,
                    title=fallback_title,
                    artist=fallback_artist,
                    album=fallback_album,
                )
                source_stem = (
                    Path(filename_hint).stem
                    if filename_hint
                    else (fallback_title or "Imported audio")
                )
                audio_path = processed.path
                filename_hint = f"{source_stem}.mp3"
                fallback_title = processed.title or fallback_title or source_stem
                fallback_artist = processed.artist or fallback_artist
                fallback_album = processed.album or fallback_album
                artwork_bytes = processed.artwork_bytes
                artwork_extension = processed.artwork_extension

            emit_progress(
                progress,
                "saving",
                "Saving the audio file and track information to your library.",
            )
            track = self.library.add_audio_file(
                audio_path,
                filename_hint,
                source_type="import",
                provider=media.provider,
                original_url=media.source_url,
                external_id=media.external_id,
                license_url=media.license_url,
                fallback_title=fallback_title,
                fallback_artist=fallback_artist,
                fallback_album=fallback_album,
                fallback_duration=fallback_duration,
                artwork_url=media.artwork_url,
                artwork_bytes_override=artwork_bytes,
                artwork_extension_override=artwork_extension,
            )
            added = self._add_with_progress(
                playlist_id, track["id"], playlist_name, progress
            )
            label = PROVIDER_LABELS.get(media.provider, media.provider)
            source_phrase = "the direct link" if media.provider == "direct" else label
            message = (
                f'Downloaded "{track["title"]}" from {source_phrase} and added it to "{playlist_name}".'
            )
            if media.process_to_mp3:
                message += " The audio was saved as an MP3 file."
            if not added:
                message += " The track was already in this playlist."
            return ImportOutcome(
                status="imported",
                mode="downloaded",
                message=message,
                playlist_id=playlist_id,
                track=track,
                added_to_playlist=added,
            )
        finally:
            if media is not None and media.temp_path is not None:
                Path(media.temp_path).unlink(missing_ok=True)
            if processed is not None:
                Path(processed.path).unlink(missing_ok=True)

    def import_external(self, raw_url: str, playlist_id: str) -> dict[str, object]:
        """Confirm an external embed after the user accepts the offer."""
        playlist = self.playlists.get_detail(playlist_id)
        playlist_name = str(playlist["name"])
        url, parsed = parse_user_url(raw_url)
        importer = self.registry.find(url, parsed)
        if importer is None or importer.name != "external_embed":
            raise ImportFailure(
                "This link is not supported as an external embed. Use the normal Import button "
                "for links that can be downloaded.",
                status_code=422,
                code="not_external",
            )
        try:
            media = importer.import_media(url, parsed)
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Unexpected external embed error for provider %s", importer.name)
            raise ImportFailure(
                "The external entry could not be added because of an unexpected error.",
                status_code=500,
                code="import_error",
            ) from exc
        if media.kind != "external":
            raise ImportFailure(
                "This link can be downloaded. Use the normal Import button instead.",
                status_code=400,
                code="not_external",
            )
        return self._finish_external(media, playlist_id, playlist_name)

    # --- Helpers ---------------------------------------------------------
    def _add_to_playlist(self, playlist_id: str, track_id: str) -> bool:
        try:
            self.playlists.add_track(playlist_id, track_id)
            return True
        except ConflictError:
            return False

    def _add_with_progress(
        self,
        playlist_id: str,
        track_id: str,
        playlist_name: str,
        progress: ProgressCallback | None,
    ) -> bool:
        emit_progress(progress, "playlist", f'Adding the track to "{playlist_name}".')
        return self._add_to_playlist(playlist_id, track_id)

    def _response_from_outcome(self, outcome: ImportOutcome) -> dict[str, object]:
        return {
            "status": outcome.status,
            "mode": outcome.mode,
            "message": outcome.message,
            "track": outcome.track,
            "playlist_id": outcome.playlist_id,
            "added_to_playlist": outcome.added_to_playlist,
        }

    def _reuse_existing(
        self,
        existing: dict[str, Any],
        playlist_id: str,
        playlist_name: str,
        progress: ProgressCallback | None,
    ) -> ImportOutcome:
        added = self._add_with_progress(playlist_id, existing["id"], playlist_name, progress)
        title = existing["title"]
        if added:
            message = (
                f'"{title}" is already in your library and was added to "{playlist_name}". '
                "The file was not downloaded again."
            )
        else:
            message = (
                f'"{title}" is already in your library and in "{playlist_name}". '
                "The file was not downloaded again."
            )
        return ImportOutcome(
            status="existing",
            mode="downloaded",
            message=message,
            playlist_id=playlist_id,
            track=existing,
            added_to_playlist=added,
        )

    def _auto_external(
        self,
        media: ImportedMedia,
        playlist_id: str,
        playlist_name: str,
        progress: ProgressCallback | None,
    ) -> ImportOutcome:
        """Add an external playback entry automatically when downloads are not permitted."""
        result = self._finish_external(media, playlist_id, playlist_name, progress=progress)
        return ImportOutcome(
            status=result["status"],  # type: ignore[arg-type]
            mode="external",
            message=str(result["message"]),
            playlist_id=playlist_id,
            track=result["track"],  # type: ignore[arg-type]
            added_to_playlist=bool(result["added_to_playlist"]),
        )

    def _external_offer(
        self, media: ImportedMedia, playlist_id: str, playlist_name: str
    ) -> ImportOutcome:
        if not media.embed_url or not media.external_id:
            raise ImportFailure(
                "The source did not provide a playable embed.", status_code=502, code="no_embed"
            )
        label = PROVIDER_LABELS.get(media.provider, media.provider)
        title = media.fallback_title or "Untitled"
        artist = media.fallback_artist or "Unknown Artist"
        offer = {
            "provider": media.provider,
            "provider_label": label,
            "title": title,
            "artist": artist,
            "artwork_url": media.artwork_url,
            "embed_url": media.embed_url,
            "embed_height": media.embed_height,
            "duration": media.fallback_duration,
            "original_url": media.source_url,
        }
        message = (
            f"Downloading is not available for this link: {label} does not permit audio downloads "
            f'through this app. You can add "{title}" to "{playlist_name}" as an official {label} '
            "embed instead."
        )
        return ImportOutcome(
            status="external_only",
            mode="external",
            message=message,
            playlist_id=playlist_id,
            external_offer=offer,
        )

    def _finish_external(
        self,
        media: ImportedMedia,
        playlist_id: str,
        playlist_name: str,
        progress: ProgressCallback | None = None,
    ) -> dict[str, object]:
        if not media.embed_url or not media.external_id:
            raise ImportFailure(
                "The source did not provide a playable embed.", status_code=502, code="no_embed"
            )
        label = PROVIDER_LABELS.get(media.provider, media.provider)
        existing = self.tracks.find_external(media.provider, media.external_id)
        if existing is not None:
            track = existing
            status = "existing"
        else:
            emit_progress(
                progress,
                "saving",
                f"Saving the external {label} track information to your library.",
            )
            title = media.fallback_title or "Untitled"
            artist = media.fallback_artist or "Unknown Artist"
            track = self.library.add_external(
                provider=media.provider,
                external_id=media.external_id,
                title=title,
                artist=artist,
                album=None,
                duration=media.fallback_duration,
                artwork_url=media.artwork_url,
                original_url=media.source_url,
                embed_url=media.embed_url,
                embed_height=media.embed_height,
            )
            status = "imported"

        added = self._add_with_progress(
            playlist_id, track["id"], playlist_name, progress
        )
        title = track["title"]
        if status == "existing":
            if added:
                message = (
                    f'"{title}" is already in your library. It was added to "{playlist_name}" '
                    f"as an external {label} embed. Play it in the embedded player."
                )
            else:
                message = f'"{title}" is already in your library and in "{playlist_name}".'
        else:
            message = (
                f'Added "{title}" to "{playlist_name}" as an external {label} embed. '
                "No audio file was downloaded. Play it in the embedded player."
            )
            if not added:
                message += " It was already in this playlist."

        return {
            "status": status,
            "mode": "external",
            "message": message,
            "track": track,
            "playlist_id": playlist_id,
            "added_to_playlist": added,
        }
