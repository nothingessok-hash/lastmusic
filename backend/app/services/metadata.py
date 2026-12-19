"""Audio format checks and metadata extraction with Mutagen."""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass
from pathlib import Path

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.mp3 import MP3
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

from app.errors import AppError

SUPPORTED_EXTENSIONS: dict[str, str] = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "flac": "audio/flac",
    "ogg": "audio/ogg",
}
UPLOAD_EXTENSIONS = {".mp3", ".wav", ".flac", ".ogg", ".oga"}
MAX_ARTWORK_BYTES = 5 * 1024 * 1024
SUPPORTED_FORMATS_TEXT = "MP3, WAV, FLAC, and OGG"


@dataclass(frozen=True)
class AudioFormat:
    extension: str
    mime_type: str


@dataclass
class AudioMetadata:
    format: AudioFormat
    title: str | None
    artist: str | None
    album: str | None
    duration: float
    artwork_bytes: bytes | None
    artwork_extension: str | None
    filename_title: str | None


@dataclass
class SourceTags:
    """Tags read from a container that may need conversion before storage."""

    title: str | None = None
    artist: str | None = None
    album: str | None = None
    artwork_bytes: bytes | None = None
    artwork_extension: str | None = None


def clean_text(value: object, max_length: int = 300) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        value = value[0]
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="ignore")
    text = str(value).replace("\x00", "").strip()
    if not text:
        return None
    return text[:max_length]


def filename_title(filename_hint: str | None) -> str | None:
    if not filename_hint:
        return None
    name = filename_hint.replace("\\", "/").rsplit("/", 1)[-1]
    stem = Path(name).stem.strip()
    return stem[:300] or None


def looks_like_mp3_header(header: bytes) -> bool:
    """Return True for an ID3 tag or an MPEG audio frame (not AAC ADTS)."""
    if header.startswith(b"ID3"):
        return True
    return (
        len(header) >= 2
        and header[0] == 0xFF
        and (header[1] & 0xE0) == 0xE0
        and (header[1] & 0x06) != 0
    )


def looks_like_adts_aac_header(header: bytes) -> bool:
    """Return True for an AAC ADTS frame header (layer bits are zero)."""
    return (
        len(header) >= 2
        and header[0] == 0xFF
        and (header[1] & 0xF0) == 0xF0
        and (header[1] & 0x06) == 0
    )


def sniff_audio(path: Path) -> AudioFormat:
    """Identify a supported audio format from the file bytes, not its name."""
    try:
        with open(path, "rb") as handle:
            header = handle.read(16)
    except OSError:
        header = b""

    if looks_like_mp3_header(header):
        return AudioFormat("mp3", SUPPORTED_EXTENSIONS["mp3"])
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return AudioFormat("wav", SUPPORTED_EXTENSIONS["wav"])
    if header.startswith(b"fLaC"):
        return AudioFormat("flac", SUPPORTED_EXTENSIONS["flac"])
    if header.startswith(b"OggS"):
        return AudioFormat("ogg", SUPPORTED_EXTENSIONS["ogg"])

    raise AppError(
        f"Only {SUPPORTED_FORMATS_TEXT} audio files are supported. "
        "The file content is not a recognised audio format.",
        status_code=400,
        code="unsupported_format",
    )


def _artwork_extension(data: bytes) -> str | None:
    if not data or len(data) > MAX_ARTWORK_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "gif"
    return None


def _extract_artwork(raw: object, extension: str) -> tuple[bytes | None, str | None]:
    data: bytes | None = None
    try:
        if extension == "flac":
            pictures = getattr(raw, "pictures", None) or []
            if pictures:
                data = pictures[0].data
        elif extension == "ogg":
            tags = getattr(raw, "tags", None)
            encoded = tags.get("metadata_block_picture") if tags is not None else None
            if encoded:
                picture = Picture(base64.b64decode(encoded[0]))
                data = picture.data
        else:
            tags = getattr(raw, "tags", None)
            if tags is not None and hasattr(tags, "getall"):
                pictures = tags.getall("APIC")
                if pictures:
                    data = pictures[0].data
    except Exception:
        data = None

    if not isinstance(data, (bytes, bytearray)):
        return None, None
    raw_bytes = bytes(data)
    art_extension = _artwork_extension(raw_bytes)
    if art_extension is None:
        return None, None
    return raw_bytes, art_extension


def _tag_values(raw: object, easy: object) -> tuple[str | None, str | None, str | None]:
    values: dict[str, str | None] = {"title": None, "artist": None, "album": None}

    easy_tags = getattr(easy, "tags", None) if easy is not None else None
    if easy_tags is not None:
        try:
            values["title"] = clean_text(easy_tags.get("title"))
            values["artist"] = clean_text(easy_tags.get("artist"))
            values["album"] = clean_text(easy_tags.get("album"))
        except Exception:
            pass

    # WAV and some MP3 files expose ID3 frames only in the raw tags.
    raw_tags = getattr(raw, "tags", None)
    if raw_tags is not None and hasattr(raw_tags, "getall"):
        for field, frame_id in (
            ("title", "TIT2"),
            ("artist", "TPE1"),
            ("album", "TALB"),
        ):
            if values[field]:
                continue
            try:
                frames = raw_tags.getall(frame_id)
            except Exception:
                frames = []
            for frame in frames:
                text = getattr(frame, "text", None)
                candidate = clean_text(text)
                if candidate:
                    values[field] = candidate
                    break

    return values["title"], values["artist"], values["album"]


def read_source_tags(path: Path) -> SourceTags:
    """Best-effort tags and cover art from a source file that FFmpeg will convert."""
    try:
        raw = mutagen.File(path)
    except Exception:
        raw = None
    if raw is None:
        return SourceTags()
    try:
        easy = mutagen.File(path, easy=True)
    except Exception:
        easy = None

    title, artist, album = _tag_values(raw, easy)
    data: bytes | None = None
    tags = getattr(raw, "tags", None)
    class_name = raw.__class__.__name__
    try:
        if tags is not None and class_name == "MP4":
            covers = tags.get("covr") or []
            if covers:
                data = bytes(covers[0])
        elif tags is not None and class_name == "FLAC":
            pictures = getattr(raw, "pictures", None) or []
            if pictures:
                data = pictures[0].data
        elif tags is not None and class_name.startswith("Ogg"):
            encoded = tags.get("metadata_block_picture") or []
            if encoded:
                data = Picture(base64.b64decode(encoded[0])).data
        elif tags is not None and hasattr(tags, "getall"):
            pictures = tags.getall("APIC")
            if pictures:
                data = pictures[0].data
    except Exception:
        data = None

    artwork_bytes = None
    artwork_extension = None
    if isinstance(data, (bytes, bytearray)):
        candidate = bytes(data)
        extension = _artwork_extension(candidate)
        if extension:
            artwork_bytes = candidate
            artwork_extension = extension

    return SourceTags(
        title=title,
        artist=artist,
        album=album,
        artwork_bytes=artwork_bytes,
        artwork_extension=artwork_extension,
    )


def extract_audio_metadata(path: Path, filename_hint: str | None = None) -> AudioMetadata:
    """Validate audio content and read its tags, duration and embedded artwork."""
    audio_format = sniff_audio(path)
    extension = audio_format.extension

    try:
        if extension == "mp3":
            raw = MP3(path)
        elif extension == "wav":
            raw = WAVE(path)
        elif extension == "flac":
            raw = FLAC(path)
        else:
            raw = mutagen.File(path)
    except Exception as exc:
        raise AppError(
            f"The file could not be read as valid {extension.upper()} audio. "
            "It may be damaged or may not be an audio file.",
            status_code=400,
            code="invalid_audio",
        ) from exc

    if raw is None:
        raise AppError(
            "The file could not be read as a supported audio file.",
            status_code=400,
            code="invalid_audio",
        )
    if extension == "ogg" and not isinstance(raw, (OggVorbis, OggOpus)):
        raise AppError(
            "The OGG file does not contain Vorbis or Opus audio.",
            status_code=400,
            code="unsupported_format",
        )

    try:
        duration = float(raw.info.length)
    except Exception as exc:
        raise AppError(
            "The audio duration could not be read. The file may be damaged.",
            status_code=400,
            code="invalid_audio",
        ) from exc
    if not math.isfinite(duration) or duration <= 0:
        raise AppError(
            "The audio file is empty or has no readable duration.",
            status_code=400,
            code="invalid_audio",
        )

    try:
        easy = mutagen.File(path, easy=True)
    except Exception:
        easy = None

    title, artist, album = _tag_values(raw, easy)
    artwork_bytes, artwork_extension = _extract_artwork(raw, extension)

    return AudioMetadata(
        format=audio_format,
        title=title,
        artist=artist,
        album=album,
        duration=round(duration, 3),
        artwork_bytes=artwork_bytes,
        artwork_extension=artwork_extension,
        filename_title=filename_title(filename_hint),
    )
