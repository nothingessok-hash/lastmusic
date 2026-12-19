"""FFmpeg-based audio extraction and MP3 conversion for imported media."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.errors import ImportFailure
from app.services.metadata import clean_text, read_source_tags
from app.services.storage import AudioStorage

logger = logging.getLogger(__name__)


def resolve_ffmpeg() -> str | None:
    """Find FFmpeg: FFMPEG_BINARY, then PATH, then the imageio-ffmpeg package."""
    candidates: list[str] = []
    env_path = os.getenv("FFMPEG_BINARY")
    if env_path:
        candidates.append(env_path)
    system_path = shutil.which("ffmpeg")
    if system_path:
        candidates.append(system_path)
    try:
        import imageio_ffmpeg

        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


@dataclass
class ProcessedAudio:
    path: Path
    title: str | None
    artist: str | None
    album: str | None
    artwork_bytes: bytes | None
    artwork_extension: str | None


class AudioProcessor:
    """Extracts the first audio track and encodes it as MP3 with FFmpeg."""

    def __init__(self, storage: AudioStorage, ffmpeg_path: str | None = None):
        self.storage = storage
        self.bitrate = os.getenv("MP3_BITRATE", "192k")
        try:
            self.timeout_seconds = max(30, int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "300")))
        except ValueError:
            self.timeout_seconds = 300
        self.ffmpeg_path = ffmpeg_path if ffmpeg_path is not None else resolve_ffmpeg()

    @property
    def available(self) -> bool:
        return bool(self.ffmpeg_path and Path(self.ffmpeg_path).is_file())

    def extract_to_mp3(
        self,
        input_path: Path,
        *,
        title: str | None = None,
        artist: str | None = None,
        album: str | None = None,
    ) -> ProcessedAudio:
        if not self.available:
            raise ImportFailure(
                "FFmpeg is not available on the server, so video audio extraction and MP3 "
                "conversion cannot run. Install FFmpeg or the imageio-ffmpeg package and restart the app.",
                status_code=503,
                code="ffmpeg_unavailable",
            )

        tags = read_source_tags(input_path)
        final_title = clean_text(tags.title) or clean_text(title)
        final_artist = clean_text(tags.artist) or clean_text(artist)
        final_album = clean_text(tags.album) or clean_text(album)

        output_path = self.storage.new_temp_path(".mp3")
        command = [
            str(self.ffmpeg_path),
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-nostats",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            self.bitrate,
            "-id3v2_version",
            "3",
        ]
        if final_title:
            command.extend(["-metadata", f"title={final_title}"])
        if final_artist:
            command.extend(["-metadata", f"artist={final_artist}"])
        if final_album:
            command.extend(["-metadata", f"album={final_album}"])
        command.append(str(output_path))

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                check=False,
                creationflags=creation_flags,
            )
        except subprocess.TimeoutExpired as exc:
            output_path.unlink(missing_ok=True)
            raise ImportFailure(
                "Audio extraction and conversion took too long and was stopped.",
                status_code=504,
                code="conversion_timeout",
            ) from exc
        except OSError as exc:
            output_path.unlink(missing_ok=True)
            raise ImportFailure(
                "FFmpeg could not be started on the server.",
                status_code=500,
                code="conversion_failed",
            ) from exc

        if result.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
            output_path.unlink(missing_ok=True)
            stderr = (result.stderr or "").strip()
            lowered = stderr.lower()
            logger.warning("FFmpeg conversion failed (code %s): %s", result.returncode, stderr[:800])
            if (
                "matches no streams" in lowered
                or "does not contain any stream" in lowered
                or "output file does not contain any stream" in lowered
            ):
                raise ImportFailure(
                    "The file has no audio track that can be extracted.",
                    status_code=422,
                    code="audio_extraction_failed",
                )
            if "unknown encoder" in lowered and "libmp3lame" in lowered:
                raise ImportFailure(
                    "The server's FFmpeg build does not include the MP3 encoder (libmp3lame).",
                    status_code=500,
                    code="mp3_encoder_unavailable",
                )
            raise ImportFailure(
                "The file could not be read or converted. It may be damaged, incomplete, "
                "or use an audio or video codec that is not supported.",
                status_code=422,
                code="audio_extraction_failed",
            )

        return ProcessedAudio(
            path=output_path,
            title=final_title,
            artist=final_artist,
            album=final_album,
            artwork_bytes=tags.artwork_bytes,
            artwork_extension=tags.artwork_extension,
        )
