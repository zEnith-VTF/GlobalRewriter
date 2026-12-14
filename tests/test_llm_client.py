"""Tests for OpenAI-compatible LLMClient: sync, SSE streaming, cancellation, errors."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from global_rewriter.config import ApiConfig
from global_rewriter.llm_client import LLMClient, LLMError


def test_complete_once_success_and_payload() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": (
                        "I'll take another look at this tomorrow.\nLet me know if anything comes up."
                    )}}
                ]
            },
        )

    client = LLMClient(
        ApiConfig(base_url="https://example.test/v1", model="gpt-4o-mini", temperature=0.3),
        transport=httpx.MockTransport(handler),
    )
    try:
        res = client.complete_once("SYS", "这个功能我明天再看一下", "sk-test-12345678")
    finally:
        client.close()

    assert captured["url"] == "https://example.test/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test-12345678"
    assert captured["body"]["temperature"] == 0.3
    assert captured["body"]["stream"] is False
    assert "\n" in res


def test_stream_completion_sse_ignores_reasoning_and_keepalive() -> None:
    sse_body = (
        b": keep-alive\n\n"
        b'data: {"choices":[{"delta":{"reasoning_content":"thinking..."}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"I\'ll take "}}]}\n\n'
        b'data:{"choices":[{"delta":{"content":"another look tomorrow."}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_body,
        )

    client = LLMClient(ApiConfig(), transport=httpx.MockTransport(handler))
    chunks: list[str] = []
    try:
        full = client.stream_completion(
            "SYS", "明天看", "sk-test-12345678", on_chunk=chunks.append
        )
    finally:
        client.close()

    assert chunks == ["I'll take ", "another look tomorrow."]
    assert full == "I'll take another look tomorrow."


def test_stream_completion_cancellation() -> None:
    sse_body = (
        b'data: {"choices":[{"delta":{"content":"Part 1 "}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"Part 2"}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_body,
        )

    cancel = threading.Event()
    chunks: list[str] = []

    def on_chunk(c: str) -> None:
        chunks.append(c)
        cancel.set()

    client = LLMClient(ApiConfig(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMError) as exc_info:
            client.stream_completion(
                "SYS", "hello", "sk-test-12345678", on_chunk=on_chunk, cancel_event=cancel
            )
        assert exc_info.value.code == "cancelled"
        assert chunks == ["Part 1 "]
    finally:
        client.close()


@pytest.mark.parametrize(
    "status,expected_code",
    [
        (401, "auth"),
        (403, "auth"),
        (404, "not_found"),
        (429, "rate_limit"),
        (502, "server_error"),
    ],
)
def test_http_error_mapping(status: int, expected_code: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="error")

    client = LLMClient(ApiConfig(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMError) as exc_info:
            client.complete_once("SYS", "hi", "sk-test-12345678")
        assert exc_info.value.code == expected_code
    finally:
        client.close()


def test_network_and_timeout_errors() -> None:
    def raise_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    c1 = LLMClient(ApiConfig(), transport=httpx.MockTransport(raise_connect))
    try:
        with pytest.raises(LLMError) as e1:
            c1.complete_once("SYS", "hi", "sk-test-12345678")
        assert e1.value.code == "network"
    finally:
        c1.close()

    c2 = LLMClient(ApiConfig(), transport=httpx.MockTransport(raise_timeout))
    try:
        with pytest.raises(LLMError) as e2:
            c2.complete_once("SYS", "hi", "sk-test-12345678")
        assert e2.value.code == "timeout"
    finally:
        c2.close()


def test_missing_api_key_raises_clean_error() -> None:
    client = LLMClient(ApiConfig())
    try:
        with pytest.raises(LLMError) as exc_info:
            client.complete_once("SYS", "hi", None)
        assert exc_info.value.code == "missing_key"
    finally:
        client.close()


def test_dynamic_system_proxy_change_rebuilds_client(monkeypatch) -> None:
    proxy_state = {"val": {}}
    monkeypatch.setattr(
        "global_rewriter.llm_client.resolve_system_proxies",
        lambda: dict(proxy_state["val"]),
    )

    llm = LLMClient(ApiConfig(proxy=""))
    try:
        _, c1 = llm._acquire_client()
        # Same proxy state -> reuses pooled client
        _, c1_same = llm._acquire_client()
        assert c1_same is c1

        # User turns ON Windows system proxy (e.g. 127.0.0.1:10808) -> auto rebuild!
        proxy_state["val"] = {"http": "http://127.0.0.1:10808", "https": "http://127.0.0.1:10808"}
        _, c2 = llm._acquire_client()
        assert c2 is not c1

        # User turns OFF system proxy / switches to TUN -> auto rebuild again!
        proxy_state["val"] = {}
        _, c3 = llm._acquire_client()
        assert c3 is not c2
    finally:
        llm.close()


def test_windows_registry_proxy_not_shadowed_by_no_proxy_env(monkeypatch) -> None:
    """Regression: Windows Autostart with NO_PROXY env must still honor Windows Registry proxy."""
    from global_rewriter.llm_client import resolve_system_proxies

    monkeypatch.setattr(
        "global_rewriter.llm_client.urllib.request.getproxies_environment",
        lambda: {"no": "localhost,127.0.0.1,::1"},
    )
    monkeypatch.setattr(
        "global_rewriter.llm_client.urllib.request.getproxies_registry",
        lambda: {"http": "http://127.0.0.1:10808", "https": "http://127.0.0.1:10808"},
        raising=False,
    )

    resolved = resolve_system_proxies()
    assert resolved["http"] == "http://127.0.0.1:10808"
    assert resolved["https"] == "http://127.0.0.1:10808"
    assert "localhost" in resolved["no"]
    assert "127.0.0.1" in resolved["no"]

    # Remote API goes through proxy while local Ollama bypasses proxy directly
    client = LLMClient._build_client(ApiConfig(proxy=""))
    try:
        tr_remote = client._transport_for_url(httpx.URL("https://api.deepseek.com/v1/chat/completions"))
        tr_local = client._transport_for_url(httpx.URL("http://127.0.0.1:11434/v1/chat/completions"))
        tr_lh = client._transport_for_url(httpx.URL("http://localhost:11434/v1/chat/completions"))
        assert tr_remote is not client._transport
        assert tr_local is client._transport
        assert tr_lh is client._transport
    finally:
        client.close()

    # NO_PROXY="*" disables all proxies
    monkeypatch.setattr(
        "global_rewriter.llm_client.urllib.request.getproxies_environment",
        lambda: {"no": "*"},
    )
    assert resolve_system_proxies() == {}


def test_stale_remote_protocol_error_auto_retries_once() -> None:
    calls = {"n": 0}

    def flaky_handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, json={"choices": [{"message": {"content": "Recovered!"}}]})

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(flaky_handler))
    try:
        result = llm.complete_once("SYS", "hello", "sk-test-12345678")
        assert result == "Recovered!"
        assert calls["n"] == 2
    finally:
        llm.close()


def test_connect_error_invalidates_cached_client() -> None:
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down")

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(offline))
    try:
        with pytest.raises(LLMError) as exc_info:
            llm.complete_once("SYS", "hello", "sk-test-12345678")
        assert exc_info.value.code == "network"
        assert llm._client is None
    finally:
        llm.close()


def test_list_models_parses_sorted_ids_and_handles_auth_error() -> None:
    requested_urls: list[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "deepseek-reasoner"},
                    {"id": "deepseek-chat"},
                    {"id": "deepseek-chat"},
                    {"id": ""},
                ]
            },
        )

    models = LLMClient.list_models(
        base_url="https://api.deepseek.com/v1/chat/completions",
        api_key="sk-test-12345678",
        transport=httpx.MockTransport(ok_handler),
    )
    assert requested_urls == ["https://api.deepseek.com/v1/models"]
    assert models == ["deepseek-chat", "deepseek-reasoner"]

    def unauth_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized")

    with pytest.raises(LLMError) as exc_info:
        LLMClient.list_models(
            base_url="https://api.deepseek.com/v1",
            api_key="sk-bad-key",
            transport=httpx.MockTransport(unauth_handler),
        )
    assert exc_info.value.code == "auth"


def test_connection_ping_success_and_failure() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    ok, msg = LLMClient.test_connection(
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        api_key="sk-test-12345678",
        transport=httpx.MockTransport(ok_handler),
    )
    assert ok is True
    assert "deepseek-chat" in msg
    assert "ms" in msg

    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized")

    ok2, msg2 = LLMClient.test_connection(
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        api_key="sk-bad-key",
        transport=httpx.MockTransport(fail_handler),
    )
    assert ok2 is False
    assert "401" in msg2


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
@pytest.mark.parametrize("key", [None, "", "   ", "fixture"])
def test_loopback_authentication_across_request_types(host, key):
    url = f"http://{host}:11434/v1"
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "local"}]})
        if json.loads(request.content)["stream"]:
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"},
                text='data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: [DONE]\n\n',
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    transport = httpx.MockTransport(handler)
    client = LLMClient(ApiConfig(base_url=url), transport=transport)
    try:
        assert client.complete_once("system", "input", key) == "OK"
        assert client.stream_completion("system", "input", key, lambda _: None) == "OK"
        assert LLMClient.list_models(url, key, transport=transport) == ["local"]
        assert LLMClient.test_connection(url, "local", key, transport=transport)[0]
    finally:
        client.close()
    assert len(requests) == 4
    for request in requests:
        if key and key.strip():
            assert request.headers["Authorization"] == "Bearer fixture"
        else:
            assert "Authorization" not in request.headers


@pytest.mark.parametrize("url", [
    "https://api.openai.com/v1", "http://192.168.1.10:11434/v1",
    "http://localhost.example.org/v1", "http://localhost@api.example.org/v1",
])
@pytest.mark.parametrize("key", [None, "", "  "])
def test_remote_missing_key_never_sends_requests(url, key):
    def blocked(_):
        pytest.fail("Remote request attempted before checking the key")

    transport = httpx.MockTransport(blocked)
    client = LLMClient(ApiConfig(base_url=url), transport=transport)
    try:
        for call in (
            lambda: client.complete_once("system", "text", key),
            lambda: client.stream_completion("system", "text", key, lambda _: None),
            lambda: client.list_models(url, key, transport=transport),
        ):
            with pytest.raises(LLMError) as error:
                call()
            assert error.value.code == "missing_key"
        ok, message = client.test_connection(url, "test", key, transport=transport)
        assert not ok and message.key == "missing_key"
    finally:
        client.close()


def test_local_request_does_not_follow_redirect_or_reuse_other_endpoint_key():
    urls = []

    def handler(request):
        urls.append(request.url.host)
        return httpx.Response(307, headers={"Location": "https://example.org/v1"})

    client = LLMClient(ApiConfig(base_url="http://localhost:11434/v1"), httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMError) as error:
            client.complete_once("system", "text", None)
        assert error.value.code == "api_error"
        with pytest.raises(LLMError) as error:
            client.complete_once("system", "text", "fixture", expected_base_url="https://example.org")
        assert error.value.code == "cancelled"
        assert urls == ["localhost"]
    finally:
        client.close()


@pytest.mark.parametrize("local", [True, False])
def test_vision_request_payload_and_auth(local):
    import base64

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "\nOCR result\n"}}]})

    base = "http://127.0.0.1:11434/v1" if local else "https://provider.test/v1"
    cfg = ApiConfig(base_url=base, model="minicpm-v", timeout_seconds=18, proxy="http://proxy.test:3128")
    client = LLMClient(cfg, httpx.MockTransport(handler))
    png = b"mock image"
    try:
        result = client.complete_vision_once(
            system_prompt="Transcribe", png_bytes=png, api_key=None if local else "fixture",
            model_override="" if local else "  qwen2.5vl  ", expected_base_url=base,
        )
    finally:
        client.close()
    assert result == "OCR result" and len(requests) == 1
    request = requests[0]
    assert request.url == base + "/chat/completions"
    assert request.headers.get("authorization") == (None if local else "Bearer fixture")
    assert request.extensions["timeout"]["read"] == 18
    payload = json.loads(request.content)
    assert payload["stream"] is False
    assert payload["model"] == ("minicpm-v" if local else "qwen2.5vl")
    system, user = payload["messages"]
    assert system == {"role": "system", "content": "Transcribe"}
    assert user["role"] == "user"
    text, image = user["content"]
    assert text["type"] == "text" and text["text"]
    assert image["type"] == "image_url"
    prefix, data = image["image_url"]["url"].split(",", 1)
    assert prefix == "data:image/png;base64"
    assert base64.b64decode(data, validate=True) == png


@pytest.mark.parametrize(
    "status,detail,code",
    [
        (400, "Vision unavailable", "vision_unsupported"),
        (400, "image_url not allowed", "vision_unsupported"),
        (422, "Multimodal request", "vision_unsupported"),
        (422, "content must be a string", "vision_unsupported"),
        (400, "other provider error", "network"),
        (401, "auth", "auth"),
        (403, "auth", "auth"),
        (200, "", "no_text"),
        (307, "redirect", "network"),
        (500, "internal", "network"),
        (0, "timeout", "timeout"),
        (0, "connect", "network"),
    ],
)
def test_vision_safe_provider_errors(status, detail, code):
    from global_rewriter.i18n import Message
    from global_rewriter.ocr_engine import OcrError

    requests = []

    def handler(request):
        requests.append(request)
        if not status:
            raise (httpx.ReadTimeout if detail == "timeout" else httpx.ConnectError)("hidden detail")
        return httpx.Response(
            status, headers={"Location": "https://redirect.test"}, json={"error": {"message": detail}}
        )

    client = LLMClient(ApiConfig(base_url="https://example.test"), httpx.MockTransport(handler))
    try:
        with pytest.raises(OcrError) as error:
            client.complete_vision_once(system_prompt="", png_bytes=b"fixture", api_key="fixture")
        assert error.value.code == code
        assert isinstance(error.value.user_message, Message)
        assert len(requests) == 1
    finally:
        client.close()


def test_vision_consent_cancel_and_endpoint_guards():
    from global_rewriter.ocr_engine import OcrError

    requests = []
    stop = threading.Event()

    def cancel_in_flight(request):
        requests.append(request)
        stop.set()
        return httpx.Response(200, json={"choices": [{"message": {"content": "discard"}}]})

    client = LLMClient(ApiConfig(), httpx.MockTransport(cancel_in_flight))

    def invoke(code, key="fixture", expected=None):
        with pytest.raises(OcrError) as error:
            client.complete_vision_once(
                system_prompt="", png_bytes=b"fixture", api_key=key, expected_base_url=expected, cancel_event=stop
            )
        assert error.value.code == code

    try:
        invoke("missing_key", None)
        invoke("cancelled", expected="https://old.test")
        stop.set()
        invoke("cancelled")
        assert not requests
        stop.clear()
        invoke("cancelled")
        assert len(requests) == 1
    finally:
        client.close()
