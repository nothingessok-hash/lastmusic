"""Safe HTTP helpers for the importer.

The importer only sends requests to public http(s) addresses, checks every
redirect hop, and limits download sizes. It never bypasses access controls.
"""

from __future__ import annotations

import ipaddress
import socket
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import SplitResult, urlsplit

import httpx

from app.errors import AppError, ImportFailure

USER_AGENT = "PersonalMusicPlayer/1.0 (self-hosted music library)"
MAX_REDIRECTS = 5
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
BLOCKED_CONTENT_TYPES = {
    "application/json",
    "application/xml",
    "application/xhtml+xml",
    "text/html",
    "text/plain",
    "text/xml",
}


def parse_user_url(raw_url: str) -> tuple[str, SplitResult]:
    """Validate the URL text typed by the user before any network request."""
    url = (raw_url or "").strip()
    if not url:
        raise AppError("Paste a music link first.", status_code=400, code="invalid_url")
    if len(url) > 2048:
        raise AppError("The link is too long.", status_code=400, code="invalid_url")
    if any(character.isspace() for character in url):
        raise AppError(
            "The link must not contain spaces.", status_code=400, code="invalid_url"
        )
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise AppError("The link is not a valid URL.", status_code=400, code="invalid_url") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise AppError(
            "Only http and https links are supported.",
            status_code=400,
            code="invalid_url",
        )
    if not parsed.hostname:
        raise AppError(
            "The link does not include a valid host name.",
            status_code=400,
            code="invalid_url",
        )
    if parsed.username is not None or parsed.password is not None:
        raise AppError(
            "Links with a user name or password are not supported.",
            status_code=400,
            code="invalid_url",
        )
    try:
        _ = parsed.port
    except ValueError as exc:
        raise AppError(
            "The link includes an invalid port.", status_code=400, code="invalid_url"
        ) from exc
    normalized = parsed._replace(scheme=parsed.scheme.lower())
    return url, normalized


def validate_network_url(url: str, allow_private: bool = False) -> None:
    """Reject non-http(s) URLs and addresses on local or private networks."""
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ImportFailure(
            "A redirect used an invalid URL.", status_code=422, code="invalid_url"
        ) from exc

    if parsed.scheme.lower() not in {"http", "https"} or not hostname:
        raise ImportFailure(
            "Only http and https links are supported.", status_code=422, code="invalid_url"
        )
    if parsed.username is not None or parsed.password is not None:
        raise ImportFailure(
            "Links with a user name or password are not supported.",
            status_code=422,
            code="invalid_url",
        )
    if "%" in hostname:
        raise ImportFailure(
            "This host name is not supported.", status_code=422, code="blocked_address"
        )

    host = hostname.lower().rstrip(".")
    if allow_private:
        return

    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError) as exc:
            raise ImportFailure(
                "The host name in this link could not be resolved. Check the link and your connection.",
                status_code=422,
                code="invalid_host",
            ) from exc
        addresses = list({info[4][0] for info in infos})

    if not addresses:
        raise ImportFailure(
            "The host name in this link could not be resolved.",
            status_code=422,
            code="invalid_host",
        )

    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%")[0])
        except ValueError as exc:
            raise ImportFailure(
                "This host name is not supported.", status_code=422, code="blocked_address"
            ) from exc
        if not ip.is_global:
            raise ImportFailure(
                "For safety, the importer cannot access local or private network addresses.",
                status_code=422,
                code="blocked_address",
            )


class SafeHttpClient:
    """Streams a URL with manual, validated redirects."""

    def __init__(self, allow_private_urls: bool = False, timeout: float = 20.0):
        self.allow_private_urls = allow_private_urls
        self.timeout = timeout

    @contextmanager
    def stream(self, url: str, headers: dict[str, str] | None = None) -> Iterator[httpx.Response]:
        timeout = httpx.Timeout(self.timeout, connect=min(10.0, self.timeout))
        request_headers = {"User-Agent": USER_AGENT}
        if headers:
            request_headers.update(headers)

        current_url = url
        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            headers=request_headers,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                validate_network_url(current_url, self.allow_private_urls)
                try:
                    request = client.build_request("GET", current_url)
                    response = client.send(request, stream=True)
                except httpx.TimeoutException as exc:
                    raise ImportFailure(
                        "The server took too long to respond.", status_code=504, code="source_timeout"
                    ) from exc
                except (httpx.HTTPError, ValueError) as exc:
                    raise ImportFailure(
                        "The server could not be reached.", status_code=502, code="source_unreachable"
                    ) from exc

                try:
                    if response.status_code in REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise ImportFailure(
                                "The server returned an incomplete redirect.",
                                status_code=502,
                                code="bad_redirect",
                            )
                        current_url = httpx.URL(current_url).join(location).__str__()
                        continue
                    yield response
                    return
                finally:
                    response.close()

        raise ImportFailure(
            "The link redirected too many times.", status_code=502, code="too_many_redirects"
        )


def fetch_json(
    url: str,
    params: dict[str, Any],
    source_name: str,
    *,
    timeout: float = 20.0,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """GET JSON from a fixed, trusted API endpoint and map errors to user messages."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        if client is not None:
            response = client.get(url, params=params, headers=headers)
        else:
            with httpx.Client(
                timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)),
                follow_redirects=True,
            ) as local_client:
                response = local_client.get(url, params=params, headers=headers)
        status_code = response.status_code
        body = response.content
    except httpx.TimeoutException as exc:
        raise ImportFailure(
            f"{source_name} took too long to respond.", status_code=504, code="source_timeout"
        ) from exc
    except httpx.HTTPError as exc:
        raise ImportFailure(
            f"Could not reach {source_name}. Check your internet connection.",
            status_code=502,
            code="source_unreachable",
        ) from exc

    if status_code == 404:
        raise ImportFailure(
            f"{source_name} could not find this link. It may be private, removed, or unavailable.",
            status_code=422,
            code="not_found",
        )
    if status_code in (401, 403):
        raise ImportFailure(
            f"{source_name} refused the request (HTTP {status_code}). "
            "The item may be private, removed, or not available for embedding.",
            status_code=422,
            code="access_denied",
        )
    if status_code == 429:
        raise ImportFailure(
            f"{source_name} is rate-limiting requests. Try again later.",
            status_code=429,
            code="rate_limited",
        )
    if status_code >= 400:
        raise ImportFailure(
            f"{source_name} returned an error (HTTP {status_code}).",
            status_code=502,
            code="source_error",
        )
    try:
        import json

        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ImportFailure(
            f"{source_name} returned a response that was not valid JSON.",
            status_code=502,
            code="invalid_response",
        ) from exc
    if not isinstance(payload, dict):
        raise ImportFailure(
            f"{source_name} returned an unexpected response.",
            status_code=502,
            code="invalid_response",
        )
    return payload
