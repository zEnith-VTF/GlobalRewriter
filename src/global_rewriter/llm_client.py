"""OpenAI-compatible Chat Completions client with streaming, proxy, and cancellation."""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import threading
import time
import urllib.request
from collections.abc import Callable

import httpx

from global_rewriter.i18n import Message
from global_rewriter.config import ApiConfig
from global_rewriter.logging_setup import register_secret, sanitize_text

logger = logging.getLogger("global_rewriter.llm")


def is_loopback_url(base_url: str) -> bool:
    """Classify the HTTP client's actual host without DNS lookups."""
    try:
        url = httpx.URL(base_url.strip())
        if url.scheme not in ("http", "https") or url.userinfo:
            return False
        return url.host.lower() == "localhost" or ipaddress.ip_address(url.host).is_loopback
    except (ValueError, httpx.InvalidURL):
        return False


def _is_ip_literal(host: str) -> tuple[bool, bool]:
    """Return (is_ipv4, is_ipv6) for a hostname or bracketed IPv6 literal."""
    cleaned = host.strip("[]")
    try:
        addr = ipaddress.ip_address(cleaned)
        return (addr.version == 4, addr.version == 6)
    except ValueError:
        return (False, False)


def resolve_system_proxies() -> dict[str, str]:
    """Merge environment proxies and Windows Registry system proxy cleanly.

    Workaround for CPython's `urllib.request.getproxies()` short-circuit bug on Windows:
    `getproxies_environment() or getproxies_registry()` skips reading Windows Internet
    Settings whenever `NO_PROXY` is set in the environment without `HTTP_PROXY`/`HTTPS_PROXY`
    (common for GUI apps launched via Windows Autostart / Explorer).
    """
    env_proxies: dict[str, str] = {}
    reg_proxies: dict[str, str] = {}
    try:
        env_proxies = dict(urllib.request.getproxies_environment())
    except Exception:
        pass
    get_reg = getattr(urllib.request, "getproxies_registry", None)
    if callable(get_reg):
        try:
            reg_proxies = dict(get_reg())
        except Exception:
            pass

    env_no_items = [h.strip() for h in env_proxies.get("no", "").split(",") if h.strip()]
    if "*" in env_no_items:
        return {}

    merged: dict[str, str] = {}
    for scheme in ("http", "https", "all"):
        raw = (env_proxies.get(scheme) or reg_proxies.get(scheme) or "").strip()
        if raw:
            merged[scheme] = raw if "://" in raw else f"http://{raw}"

    if not merged:
        return {}

    no_parts: list[str] = []
    for raw_no in (env_proxies.get("no", ""), reg_proxies.get("no", "")):
        for item in raw_no.split(","):
            item = item.strip()
            if item and item not in no_parts:
                no_parts.append(item)
    for loopback in ("localhost", "127.0.0.1", "::1"):
        if loopback not in no_parts:
            no_parts.append(loopback)
    if no_parts:
        merged["no"] = ",".join(no_parts)
    return merged


def build_system_proxy_mounts(
    proxy_info: dict[str, str] | None = None,
) -> dict[str, httpx.BaseTransport | None]:
    """Convert resolved proxy map into an httpx `mounts` dict (with loopback bypass)."""
    info = resolve_system_proxies() if proxy_info is None else proxy_info
    mounts: dict[str, httpx.BaseTransport | None] = {}
    for scheme in ("http", "https", "all"):
        url = (info.get(scheme) or "").strip()
        if not url:
            continue
        try:
            mounts[f"{scheme}://"] = httpx.HTTPTransport(proxy=url)
        except Exception as exc:
            logger.warning(
                "Skipping unsupported system proxy scheme (%s): %s",
                scheme,
                type(exc).__name__,
            )

    if not mounts:
        return {}

    for raw_host in info.get("no", "").split(","):
        host = raw_host.strip()
        if not host or host == "<local>":
            continue
        if host == "*":
            return {}
        is_v4, is_v6 = _is_ip_literal(host)
        if "://" in host:
            pattern = host
        elif is_v4 or host.lower() == "localhost":
            pattern = f"all://{host}"
        elif is_v6:
            cleaned_v6 = host.strip("[]")
            pattern = f"all://[{cleaned_v6}]"
        else:
            if "*" in host and not host.startswith("*."):
                continue
            pattern = f"all://{host}" if host.startswith("*") else f"all://*{host}"
        try:
            httpx._utils.URLPattern(pattern)
            mounts[pattern] = None
        except Exception:
            continue

    return mounts


class LLMError(Exception):
    """Sanitized, user-friendly LLM error guaranteed not to leak secrets."""

    def __init__(self, code: str, user_message: str) -> None:
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message


class LLMClient:
    """Thread-safe OpenAI-compatible HTTP client supporting streaming & sync calls."""

    def __init__(
        self,
        api_config: ApiConfig,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._config = api_config
        self._transport = transport
        self._client: httpx.Client | None = None
        self._client_proxy_fp: tuple | None = None

    @staticmethod
    def _effective_proxy_fingerprint(
        cfg: ApiConfig,
        has_custom_transport: bool,
    ) -> tuple:
        if has_custom_transport:
            return ("transport",)
        if is_loopback_url(cfg.base_url):
            return ("local",)
        if cfg.proxy:
            return ("explicit", cfg.proxy)
        try:
            proxies = resolve_system_proxies()
        except Exception:
            proxies = {}
        return (
            "system",
            proxies.get("http", ""),
            proxies.get("https", ""),
            proxies.get("all", ""),
            proxies.get("no", ""),
        )

    def _acquire_client(self) -> tuple[ApiConfig, httpx.Client]:
        old: httpx.Client | None = None
        with self._lock:
            cfg = self._config
            fp = self._effective_proxy_fingerprint(cfg, self._transport is not None)
            if self._client is None or fp != self._client_proxy_fp:
                old = self._client
                if old is not None:
                    logger.info("Detected proxy configuration change; rebuilding HTTP client")
                self._client = self._build_client(cfg, self._transport)
                self._client_proxy_fp = fp
            client = self._client
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        return cfg, client

    def _invalidate_client(self, failed_client: httpx.Client) -> None:
        """Drop a cached client after connection/proxy errors so the next call starts fresh."""
        to_close: httpx.Client | None = None
        with self._lock:
            if self._client is failed_client:
                to_close = self._client
                self._client = None
                self._client_proxy_fp = None
        if to_close is not None:
            try:
                to_close.close()
            except Exception:
                pass

    @staticmethod
    def _build_client(
        cfg: ApiConfig,
        transport: httpx.BaseTransport | None = None,
    ) -> httpx.Client:
        timeout = httpx.Timeout(
            timeout=cfg.timeout_seconds,
            connect=min(10.0, cfg.timeout_seconds),
            read=cfg.timeout_seconds,
            write=10.0,
        )
        local = is_loopback_url(cfg.base_url)
        # A local request must not forward selections via a proxy or a redirect.
        kwargs: dict = {"timeout": timeout, "follow_redirects": not local, "trust_env": False}
        if transport is not None:
            kwargs["transport"] = transport
        elif not local and cfg.proxy:
            kwargs["proxy"] = cfg.proxy
        elif not local:
            mounts = build_system_proxy_mounts()
            if mounts:
                kwargs["mounts"] = mounts
        return httpx.Client(**kwargs)

    def update_config(self, api_config: ApiConfig) -> None:
        with self._lock:
            old = self._client
            self._config = api_config
            self._client = None
            self._client_proxy_fp = None
        if old is not None:
            try:
                old.close()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            client = self._client
            self._client = None
            self._client_proxy_fp = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def _endpoint(self, cfg: ApiConfig) -> str:
        base = cfg.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    @staticmethod
    def _models_endpoint(base_url: str) -> str:
        base = base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            base = base[: -len("/chat/completions")]
        return f"{base}/models"

    @classmethod
    def list_models(
        cls,
        base_url: str,
        api_key: str | None,
        proxy: str = "",
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> list[str]:
        """Fetch available model IDs from OpenAI-compatible GET /models endpoint."""
        url = cls._models_endpoint(base_url)
        headers = cls._build_headers(base_url, api_key, models=True)

        cfg = ApiConfig(base_url=base_url, proxy=proxy, timeout_seconds=timeout_seconds)
        client = cls._build_client(cfg, transport=transport)
        try:
            resp = client.get(url, headers=headers, timeout=timeout_seconds)
            if resp.status_code >= 300:
                raise cls._map_http_status(resp.status_code)
            payload = resp.json()
            items = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                return []
            ids = sorted(
                {
                    str(item.get("id", "")).strip()
                    for item in items
                    if isinstance(item, dict) and str(item.get("id", "")).strip()
                }
            )
            return ids
        except Exception as exc:
            raise cls._map_exception(exc) from None
        finally:
            try:
                client.close()
            except Exception:
                pass

    @classmethod
    def test_connection(
        cls,
        base_url: str,
        model: str,
        api_key: str | None,
        proxy: str = "",
        timeout_seconds: float = 12.0,
        transport: httpx.BaseTransport | None = None,
    ) -> tuple[bool, str]:
        """Run a minimal Chat Completions ping to verify URL, proxy, key, and model.

        Returns (ok, localized_status_message).
        """
        cfg = ApiConfig(
            base_url=base_url.strip().rstrip("/"),
            model=model.strip(),
            temperature=0.0,
            timeout_seconds=timeout_seconds,
            proxy=proxy.strip(),
        )
        temp_client = cls(cfg, transport=transport)
        t0 = time.perf_counter()
        try:
            temp_client.complete_once(
                system_prompt="Reply with OK.",
                user_text="ping",
                api_key=api_key,
                mode_tag="settings:test",
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return True, Message("tested", model=cfg.model, ms=elapsed_ms)
        except LLMError as exc:
            return False, exc.user_message
        finally:
            temp_client.close()

    @staticmethod
    def _build_headers(
        base_url: str, api_key: str | None, *, models: bool = False
    ) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if not models:
            headers.update({"Content-Type": "application/json", "Accept": "text/event-stream, application/json"})
        key = (api_key or "").strip()
        if key:
            register_secret(key)
            headers["Authorization"] = f"Bearer {key}"
        elif not is_loopback_url(base_url):
            raise LLMError("missing_key", Message("missing_key"))
        return headers

    def _request_context(
        self, api_key: str | None, expected_base_url: str | None
    ) -> tuple[ApiConfig, httpx.Client, dict[str, str]]:
        with self._lock:
            # A settings change between credential lookup and a retry must not
            # send the previous provider's key to a different endpoint.
            base_url = self._config.base_url
            if expected_base_url is not None and base_url != expected_base_url:
                raise LLMError("cancelled", Message("cancelled"))
            headers = self._build_headers(base_url, api_key)
            cfg, client = self._acquire_client()
            return cfg, client, headers

    @staticmethod
    def _map_http_status(status_code: int) -> LLMError:
        if status_code in (401, 403):
            return LLMError(
                "auth",
                Message("auth", status=status_code),
            )
        if status_code == 404:
            return LLMError(
                "not_found",
                Message("not_found"),
            )
        if status_code == 429:
            return LLMError(
                "rate_limit",
                Message("rate_limit"),
            )
        if 500 <= status_code < 600:
            return LLMError(
                "server_error",
                Message("server_error", status=status_code),
            )
        return LLMError("api_error", Message("api_error", status=status_code))

    @staticmethod
    def _map_exception(exc: Exception) -> LLMError:
        if isinstance(exc, LLMError):
            return exc
        if isinstance(exc, httpx.TimeoutException):
            return LLMError("timeout", Message("timeout"))
        if isinstance(exc, httpx.ProxyError):
            return LLMError("proxy", Message("proxy_error"))
        if isinstance(exc, httpx.ConnectError):
            return LLMError("network", Message("network"))
        if isinstance(exc, httpx.HTTPError):
            return LLMError("network", Message("network_error"))
        return LLMError("unknown", Message("unknown", kind=sanitize_text(type(exc).__name__)))

    @staticmethod
    def _clean_output(text: str) -> str:
        # Preserve internal line breaks; strip outer whitespace/newlines added by LLM.
        return text.strip("\r\n ")

    def complete_once(
        self,
        system_prompt: str,
        user_text: str,
        api_key: str | None,
        mode_tag: str = "hotkey",
        *,
        expected_base_url: str | None = None,
    ) -> str:
        """Non-streaming completion for hotkey direct replacement (respects timeout_seconds)."""
        t0 = time.perf_counter()
        for attempt in range(2):
            cfg, client, headers = self._request_context(api_key, expected_base_url)
            payload = {
                "model": cfg.model,
                "temperature": cfg.temperature,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
            }
            try:
                resp = client.post(
                    self._endpoint(cfg),
                    headers=headers,
                    json=payload,
                    timeout=cfg.timeout_seconds,
                )
                if resp.status_code >= 300:
                    err = self._map_http_status(resp.status_code)
                    elapsed_ms = int((time.perf_counter() - t0) * 1000)
                    logger.warning(
                        "LLM request failed: mode=%s chars_in=%d status=%d elapsed_ms=%d",
                        mode_tag,
                        len(user_text),
                        resp.status_code,
                        elapsed_ms,
                    )
                    raise err

                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise LLMError("empty_response", Message("empty_response"))
                msg = choices[0].get("message") or {}
                content = msg.get("content") or ""
                cleaned = self._clean_output(content)
                if not cleaned:
                    raise LLMError("empty_response", Message("empty_response"))

                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                logger.info(
                    "LLM complete_once ok: mode=%s chars_in=%d chars_out=%d elapsed_ms=%d",
                    mode_tag,
                    len(user_text),
                    len(cleaned),
                    elapsed_ms,
                )
                return cleaned
            except httpx.RemoteProtocolError:
                self._invalidate_client(client)
                if attempt == 0:
                    logger.info("Reset stale keep-alive connection and retrying once")
                    continue
                err = self._map_exception(httpx.ConnectError("stale connection"))
                raise err from None
            except Exception as exc:
                if isinstance(exc, (httpx.ConnectError, httpx.ProxyError, httpx.TimeoutException)):
                    self._invalidate_client(client)
                err = self._map_exception(exc)
                if not isinstance(exc, LLMError):
                    elapsed_ms = int((time.perf_counter() - t0) * 1000)
                    logger.warning(
                        "LLM exception: mode=%s chars_in=%d code=%s elapsed_ms=%d",
                        mode_tag,
                        len(user_text),
                        err.code,
                        elapsed_ms,
                    )
                raise err from None
        raise LLMError("network", Message("network"))

    def complete_vision_once(
        self,
        *,
        system_prompt: str,
        png_bytes: bytes,
        api_key: str | None,
        model_override: str = "",
        expected_base_url: str | None = None,
        cancel_event: threading.Event | None = None,
        mode_tag: str = "ocr:vision",
    ) -> str:
        """Send one image to the selected provider. Never log payloads or follow redirects."""
        from global_rewriter.ocr_engine import OcrError

        def check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise OcrError("cancelled")

        check_cancel()
        client = None
        try:
            cfg, client, headers = self._request_context(api_key, expected_base_url)
            encoded = base64.b64encode(png_bytes).decode("ascii")
            content = [
                {"type": "text", "text": "Transcribe the text in this image."},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded}},
            ]
            payload = {
                "model": model_override.strip() or cfg.model,
                "temperature": 0,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": content},
                ],
            }
            check_cancel()
            with client.stream(
                "POST", self._endpoint(cfg), headers=headers, json=payload,
                timeout=cfg.timeout_seconds, follow_redirects=False,
            ) as response:
                check_cancel()
                body = bytearray()
                for chunk in response.iter_bytes():
                    check_cancel()
                    body.extend(chunk)
                check_cancel()
                if response.status_code in (400, 422):
                    detail = body[:8192].lower()
                    if any(word in detail for word in (b"vision", b"image", b"multimodal", b"content")):
                        raise OcrError("vision_unsupported")
                if response.status_code >= 300:
                    raise self._map_http_status(response.status_code)
                choices = json.loads(body).get("choices") or []
                text = (choices[0].get("message") or {}).get("content") if choices else None
                if not isinstance(text, str) or not text.strip():
                    raise OcrError("no_text")
                return self._clean_output(text)
        except OcrError:
            raise
        except Exception as exc:
            if client is not None and isinstance(exc, httpx.TransportError):
                self._invalidate_client(client)
            mapped = self._map_exception(exc)
            if mapped.code in {"timeout", "missing_key", "auth", "network", "cancelled"}:
                error = OcrError(mapped.code, mapped.user_message)
            else:
                error = OcrError("network", Message("network_error"))
        # Outside the handler so the public exception has no private exception context.
        check_cancel()
        raise error

    def stream_completion(
        self,
        system_prompt: str,
        user_text: str,
        api_key: str | None,
        on_chunk: Callable[[str], None],
        cancel_event: threading.Event | None = None,
        mode_tag: str = "popup",
        *,
        expected_base_url: str | None = None,
    ) -> str:
        """Stream SSE chunks from Chat Completions API. Supports immediate cancellation."""
        t0 = time.perf_counter()
        for attempt in range(2):
            cfg, client, headers = self._request_context(api_key, expected_base_url)
            payload = {
                "model": cfg.model,
                "temperature": cfg.temperature,
                "stream": True,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
            }
            chunks: list[str] = []
            try:
                with client.stream(
                    "POST",
                    self._endpoint(cfg),
                    headers=headers,
                    json=payload,
                ) as resp:
                    if resp.status_code >= 300:
                        err = self._map_http_status(resp.status_code)
                        elapsed_ms = int((time.perf_counter() - t0) * 1000)
                        logger.warning(
                            "LLM stream failed: mode=%s chars_in=%d status=%d elapsed_ms=%d",
                            mode_tag,
                            len(user_text),
                            resp.status_code,
                            elapsed_ms,
                        )
                        raise err

                    content_type = resp.headers.get("content-type", "").lower()
                    if "application/json" in content_type and "text/event-stream" not in content_type:
                        body = resp.read()
                        data = json.loads(body.decode("utf-8"))
                        choices = data.get("choices") or []
                        text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
                        cleaned = self._clean_output(text)
                        if cleaned:
                            chunks.append(cleaned)
                            on_chunk(cleaned)
                    else:
                        for raw_line in resp.iter_lines():
                            if cancel_event is not None and cancel_event.is_set():
                                raise LLMError("cancelled", Message("cancelled"))
                            line = raw_line.strip()
                            if not line or line.startswith(":"):
                                continue
                            if not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                event = json.loads(data_str)
                            except json.JSONDecodeError:
                                continue
                            choices = event.get("choices") or []
                            if not choices:
                                continue
                            delta = choices[0].get("delta") or {}
                            piece = delta.get("content")
                            if isinstance(piece, str) and piece:
                                chunks.append(piece)
                                on_chunk(piece)

                if cancel_event is not None and cancel_event.is_set():
                    raise LLMError("cancelled", Message("cancelled"))

                full_text = self._clean_output("".join(chunks))
                if not full_text:
                    raise LLMError("empty_response", Message("empty_response"))

                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                logger.info(
                    "LLM stream ok: mode=%s chars_in=%d chars_out=%d elapsed_ms=%d",
                    mode_tag,
                    len(user_text),
                    len(full_text),
                    elapsed_ms,
                )
                return full_text
            except httpx.RemoteProtocolError:
                self._invalidate_client(client)
                if attempt == 0 and not chunks:
                    logger.info("Reset stale keep-alive stream connection and retrying once")
                    continue
                err = self._map_exception(httpx.ConnectError("stale stream connection"))
                raise err from None
            except Exception as exc:
                if isinstance(exc, (httpx.ConnectError, httpx.ProxyError, httpx.TimeoutException)):
                    self._invalidate_client(client)
                err = self._map_exception(exc)
                if err.code != "cancelled" and not isinstance(exc, LLMError):
                    elapsed_ms = int((time.perf_counter() - t0) * 1000)
                    logger.warning(
                        "LLM stream exception: mode=%s chars_in=%d code=%s elapsed_ms=%d",
                        mode_tag,
                        len(user_text),
                        err.code,
                        elapsed_ms,
                    )
                raise err from None
        raise LLMError("network", Message("network"))
