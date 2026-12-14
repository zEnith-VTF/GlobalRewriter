"""Check the stable application release only on an explicit user request."""

from __future__ import annotations

import json
import re
from contextlib import closing
from dataclasses import dataclass

import httpx

from global_rewriter import __version__
from global_rewriter.i18n import Message
from global_rewriter.llm_client import build_system_proxy_mounts, is_loopback_url

RELEASES_API_URL = "https://api.github.com/repos/zEnith-VTF/GlobalRewriter/releases/latest"
RELEASES_PAGE_URL = "https://github.com/zEnith-VTF/GlobalRewriter/releases"
SCOOP_UPDATE_CMD = "scoop update globalrewriter"
_VERSION = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_MAX_RESPONSE = 2 * 1024 * 1024
_MAX_NOTES = 1200


@dataclass(frozen=True)
class UpdateInfo:
    current_version: str
    latest_version: str
    has_update: bool
    release_url: str
    published_at: str
    notes: str


class UpdateCheckError(Exception):
    def __init__(self, code: str, user_message: Message | None = None):
        self.code = code
        self.user_message = user_message or Message(f"update_{code}")
        super().__init__(self.user_message)


def parse_semver(tag: str) -> tuple[int, int, int] | None:
    if not isinstance(tag, str) or not (match := _VERSION.fullmatch(tag)):
        return None
    try:
        return int(match[1]), int(match[2]), int(match[3])
    except ValueError:
        return None


def is_release_url(url: str, version: str) -> bool:
    """Only a canonical tag page can be passed on to the platform URL opener."""
    if parse_semver(version) is None:
        return False
    tag = version.removeprefix("v")
    return url in (f"{RELEASES_PAGE_URL}/tag/{tag}", f"{RELEASES_PAGE_URL}/tag/v{tag}")


def _summary(body: str) -> str:
    text = body[:8192].replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", text)
    text = re.sub(r"!\[[^\]\n]*\]\([^)\n]*\)", "", text)
    text = re.sub(r"\[([^\]\n]+)\]\([^)\n]*\)", r"\1", text)
    text = re.sub(r"<[^>\n]*>", "", text)
    text = re.sub(r"(?m)^[ \t]*(?:#{1,6}|>+|[-*+])[ \t]+", "", text)
    text = text.replace("**", "").replace("__", "").replace("\x60", "")
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    return text if len(text) <= _MAX_NOTES else text[:_MAX_NOTES - 1].rstrip() + "…"


def _release(data: object, current_version: str) -> UpdateInfo:
    if not isinstance(data, dict) or any(data.get(flag, False) is not False for flag in ("draft", "prerelease")):
        raise UpdateCheckError("invalid_response")
    tag = data.get("tag_name")
    url = data.get("html_url")
    current = parse_semver(current_version)
    latest = parse_semver(tag)
    published = data.get("published_at")
    body = data.get("body")
    if published is None:
        published = ""
    if body is None:
        body = ""
    if (
        current is None or latest is None or not is_release_url(url, tag)
        or not isinstance(published, str) or not isinstance(body, str)
        or (published and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9:.+Z-]+)?", published))
    ):
        raise UpdateCheckError("invalid_response")
    return UpdateInfo(
        current_version.removeprefix("v"), tag.removeprefix("v"), latest > current, url, published, _summary(body)
    )


def check_for_updates(
    current_version: str = __version__,
    *,
    proxy: str = "",
    timeout_seconds: float = 10.0,
    transport: httpx.BaseTransport | None = None,
    api_url: str = RELEASES_API_URL,
    allow_loopback: bool = False,
) -> UpdateInfo:
    """Use an isolated, credential-free request and never follow a redirect."""
    if parse_semver(current_version) is None:
        raise UpdateCheckError("invalid_response")
    if api_url != RELEASES_API_URL and not (allow_loopback and is_loopback_url(api_url)):
        raise UpdateCheckError("invalid_response")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"GlobalRewriter/{current_version}"}
    try:
        options = {}
        if transport is not None:
            options["transport"] = transport
        elif api_url == RELEASES_API_URL:
            if proxy.strip():
                options["proxy"] = proxy.strip()
            else:
                options["mounts"] = build_system_proxy_mounts()
        with httpx.Client(timeout=timeout_seconds, trust_env=False, follow_redirects=False, **options) as client:
            # Build a fresh request to avoid the client's default headers and cookies.
            request = httpx.Request("GET", api_url, headers=headers)
            with closing(client.send(request, stream=True)) as response:
                if response.status_code in (403, 429):
                    raise UpdateCheckError("rate_limited")
                if response.status_code != 200:
                    raise UpdateCheckError("network")
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > _MAX_RESPONSE:
                        raise UpdateCheckError("invalid_response")
                    body.extend(chunk)
        return _release(json.loads(body), current_version)
    except UpdateCheckError:
        raise
    except httpx.TimeoutException:
        code = "timeout"
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        code = "invalid_response"
    except Exception:
        code = "network"
    raise UpdateCheckError(code)
