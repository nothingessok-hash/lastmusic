"""Official embed support for platforms that do not permit audio downloads.

Uses each platform's official oEmbed endpoint and embeds only the iframe URL it
returns. No media is downloaded and no stream URLs are extracted.
"""

from __future__ import annotations

import html as html_lib
import re
from typing import Any
from urllib.parse import parse_qs, SplitResult

import httpx

from app.config import Settings
from app.errors import ImportFailure
from app.services.importer.base import (
    PROVIDER_LABELS,
    BaseImporter,
    ImportedMedia,
    MediaProbe,
    ProgressCallback,
    emit_progress,
)
from app.services.importer.network import fetch_json
from app.services.metadata import clean_text

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
VIMEO_HOSTS = {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}
SOUNDCLOUD_HOSTS = {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"}
SPOTIFY_HOSTS = {"open.spotify.com", "play.spotify.com", "spotify.link", "www.spotify.link"}
ALL_HOSTS = YOUTUBE_HOSTS | VIMEO_HOSTS | SOUNDCLOUD_HOSTS | SPOTIFY_HOSTS

YOUTUBE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
VIMEO_HASH_PATTERN = re.compile(r"^[A-Za-z0-9]+$")
SPOTIFY_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{22}$")
SPOTIFY_INTL_PATTERN = re.compile(r"^intl-[a-z]{2}(?:-[a-z]{2})?$", re.IGNORECASE)
SOUNDCLOUD_RESERVED = {
    "discover",
    "stream",
    "you",
    "search",
    "upload",
    "settings",
    "pages",
    "groups",
    "people",
    "charts",
    "tags",
    "mobile",
    "signin",
    "signup",
    "terms-of-use",
    "imprint",
    "jobs",
}

IFRAME_SRC_PATTERN = re.compile(r"""<iframe\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def _valid_embed_url(url: Any, allowed_hosts: set[str], path_prefix: str) -> str | None:
    if not isinstance(url, str):
        return None
    value = html_lib.unescape(url.strip())
    if not value or len(value) > 1500:
        return None
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if (
        parsed.scheme != "https"
        or host not in allowed_hosts
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith(path_prefix)
    ):
        return None
    return value


def _iframe_src_from_html(html: Any) -> str | None:
    if not isinstance(html, str):
        return None
    match = IFRAME_SRC_PATTERN.search(html)
    return html_lib.unescape(match.group(1).strip()) if match else None


def _safe_artwork_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url or len(url) > 2000:
        return None
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    return url


def _height(value: Any, default: int, low: int = 100, high: int = 400) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _duration(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 3) if number > 0 else None


class ExternalEmbedImporter(BaseImporter):
    name = "external_embed"
    display_name = "External embed"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self.client = client

    def can_handle(self, parsed: SplitResult, url: str) -> bool:
        host = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme.lower() in {"http", "https"} and host in ALL_HOSTS

    # --- URL parsing -----------------------------------------------------
    def _parse_youtube(self, parsed: SplitResult) -> tuple[str, str]:
        host = (parsed.hostname or "").lower().rstrip(".")
        segments = [part for part in parsed.path.split("/") if part]
        video_id: str | None = None
        if host.endswith("youtu.be"):
            if segments:
                video_id = segments[0]
        elif parsed.path.rstrip("/") == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif segments and segments[0] in {"shorts", "embed", "live"} and len(segments) >= 2:
            video_id = segments[1]
        if not video_id or not YOUTUBE_ID_PATTERN.fullmatch(video_id):
            raise ImportFailure(
                "Paste a link to one YouTube video, for example https://www.youtube.com/watch?v=VIDEO_ID. "
                "Channels, playlists, and search pages are not supported.",
                status_code=422,
                code="unsupported_url",
            )
        return video_id, f"https://www.youtube.com/watch?v={video_id}"

    def _parse_vimeo(self, parsed: SplitResult) -> tuple[str, str]:
        host = (parsed.hostname or "").lower().rstrip(".")
        segments = [part for part in parsed.path.split("/") if part]
        video_id: str | None = None
        private_hash: str | None = None
        if host == "player.vimeo.com" and len(segments) >= 2 and segments[0] == "video":
            video_id = segments[1]
        elif segments:
            if segments[0] == "video" and len(segments) >= 2:
                video_id = segments[1]
            elif segments[0].isdigit():
                video_id = segments[0]
                if len(segments) >= 2 and VIMEO_HASH_PATTERN.fullmatch(segments[1]):
                    private_hash = segments[1]
        if not video_id or not video_id.isdigit():
            raise ImportFailure(
                "Paste a link to one Vimeo video, for example https://vimeo.com/VIDEO_ID. "
                "Channels, showcases, and profiles are not supported.",
                status_code=422,
                code="unsupported_url",
            )
        canonical = f"https://vimeo.com/{video_id}"
        external_id = video_id
        if private_hash:
            canonical += f"/{private_hash}"
            external_id += f":{private_hash}"
        return external_id, canonical

    def _parse_soundcloud(self, parsed: SplitResult) -> tuple[str, str]:
        segments = [part for part in parsed.path.split("/") if part]
        if (
            len(segments) < 2
            or segments[0].lower() in SOUNDCLOUD_RESERVED
            or segments[1].lower() in {"sets", "likes", "followers", "following", "tracks"}
        ):
            raise ImportFailure(
                "Paste a link to one SoundCloud track in the form https://soundcloud.com/ARTIST/TRACK. "
                "Playlists, profiles, and search pages are not supported.",
                status_code=422,
                code="unsupported_url",
            )
        user = segments[0]
        track = segments[1]
        canonical = f"https://soundcloud.com/{user}/{track}"
        return f"{user}/{track}".lower(), canonical

    def _parse_spotify(self, parsed: SplitResult) -> tuple[str, str]:
        host = (parsed.hostname or "").lower().rstrip(".")
        if host.endswith("spotify.link"):
            raise ImportFailure(
                "Short Spotify links are not supported. Open the link, then paste the full open.spotify.com link.",
                status_code=422,
                code="unsupported_url",
            )
        segments = [part for part in parsed.path.split("/") if part]
        if segments and SPOTIFY_INTL_PATTERN.fullmatch(segments[0]):
            segments = segments[1:]
        if len(segments) < 2 or segments[0] not in {"track", "episode"}:
            raise ImportFailure(
                "Paste a link to one Spotify track or episode, for example https://open.spotify.com/track/TRACK_ID. "
                "Albums, artists, playlists, and shows are not supported.",
                status_code=422,
                code="unsupported_url",
            )
        kind, spotify_id = segments[0], segments[1]
        if not SPOTIFY_ID_PATTERN.fullmatch(spotify_id):
            raise ImportFailure(
                "The Spotify track ID in this link is not valid.",
                status_code=422,
                code="unsupported_url",
            )
        return f"{kind}:{spotify_id}", f"https://open.spotify.com/{kind}/{spotify_id}"

    # --- Preview and import ----------------------------------------------
    def inspect_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
    ) -> MediaProbe:
        media = self.import_media(url, parsed, report=report)
        if media.kind != "external":
            raise ImportFailure(
                "This link can be downloaded. Use the normal Import button instead.",
                status_code=400,
                code="not_external",
            )
        label = PROVIDER_LABELS.get(media.provider, media.provider)
        return MediaProbe(
            provider=media.provider,
            source_url=media.source_url,
            final_url=media.source_url,
            media_format=media.provider,
            format_label=f"{label} page",
            kind="external",
            handling="external",
            title=media.fallback_title,
            artist=media.fallback_artist,
            duration=media.fallback_duration,
            artwork_url=media.artwork_url,
            external_id=media.external_id,
            embed_url=media.embed_url,
            embed_height=media.embed_height,
            reason=(
                f"{label} does not permit audio downloads through this app. "
                f"An official {label} embed is available instead."
            ),
        )

    def import_media(
        self,
        url: str,
        parsed: SplitResult,
        report: ProgressCallback | None = None,
        known_external=None,
    ) -> ImportedMedia:
        host = (parsed.hostname or "").lower().rstrip(".")
        if host in YOUTUBE_HOSTS:
            provider = "youtube"
            external_id, canonical = self._parse_youtube(parsed)
            oembed_url = "https://www.youtube.com/oembed"
            params: dict[str, Any] = {"url": canonical, "format": "json", "maxwidth": 480}
            label = "YouTube"
        elif host in VIMEO_HOSTS:
            provider = "vimeo"
            external_id, canonical = self._parse_vimeo(parsed)
            oembed_url = "https://vimeo.com/api/oembed.json"
            params = {"url": canonical, "maxwidth": 480}
            label = "Vimeo"
        elif host in SOUNDCLOUD_HOSTS:
            provider = "soundcloud"
            external_id, canonical = self._parse_soundcloud(parsed)
            oembed_url = "https://soundcloud.com/oembed"
            params = {
                "url": canonical,
                "format": "json",
                "maxwidth": 480,
                "maxheight": 166,
            }
            label = "SoundCloud"
        elif host in SPOTIFY_HOSTS:
            provider = "spotify"
            external_id, canonical = self._parse_spotify(parsed)
            oembed_url = "https://open.spotify.com/oembed"
            params = {"url": canonical}
            label = "Spotify"
        else:
            raise ImportFailure(
                "This link is not supported by the external embed importer.",
                status_code=422,
                code="unsupported_url",
            )

        emit_progress(
            report,
            "metadata",
            f"Retrieving title, artist, artwork, and embed details from {label}.",
        )
        data = fetch_json(
            oembed_url,
            params,
            label,
            timeout=self.settings.request_timeout,
            client=self.client,
        )

        title = clean_text(data.get("title"))
        artist = clean_text(data.get("author_name")) or "Unknown Artist"
        artwork_url = _safe_artwork_url(data.get("thumbnail_url"))
        duration: float | None = None
        embed_height: int

        if provider == "youtube":
            embed_url = _valid_embed_url(
                _iframe_src_from_html(data.get("html")),
                {"www.youtube.com", "youtube.com", "www.youtube-nocookie.com"},
                "/embed/",
            )
            embed_height = _height(data.get("height"), 200, 120, 360)
        elif provider == "vimeo":
            embed_url = _valid_embed_url(
                _iframe_src_from_html(data.get("html")), {"player.vimeo.com"}, "/video/"
            )
            embed_height = _height(data.get("height"), 220, 120, 360)
            duration = _duration(data.get("duration"))
        elif provider == "soundcloud":
            embed_url = _valid_embed_url(
                _iframe_src_from_html(data.get("html")), {"w.soundcloud.com"}, "/player/"
            )
            embed_height = _height(data.get("height"), 166, 100, 400)
            if title and artist != "Unknown Artist":
                suffix = f" by {artist}"
                if title.lower().endswith(suffix.lower()):
                    stripped = title[: -len(suffix)].strip()
                    title = stripped or title
        else:
            embed_candidate = data.get("iframe_url") or _iframe_src_from_html(data.get("html"))
            embed_url = _valid_embed_url(embed_candidate, {"open.spotify.com"}, "/embed/")
            embed_height = _height(data.get("height") or data.get("iframe_height"), 152, 80, 400)

        if not title:
            raise ImportFailure(
                f"{label} did not return a title for this link. The item may not be available for embedding.",
                status_code=422,
                code="incomplete_metadata",
            )
        if not embed_url:
            raise ImportFailure(
                f"{label} did not return a playable embed for this link. The item may be private or embedding may be disabled.",
                status_code=422,
                code="no_embed",
            )

        emit_progress(
            report,
            "permissions",
            f"{label} does not permit this app to download the audio. An official embed is available instead.",
        )
        return ImportedMedia(
            kind="external",
            provider=provider,
            source_url=canonical,
            external_id=external_id,
            artwork_url=artwork_url,
            embed_url=embed_url,
            embed_height=embed_height,
            fallback_title=title,
            fallback_artist=artist,
            fallback_duration=duration,
        )
