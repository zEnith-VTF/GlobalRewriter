"""Tests verifying Acceptance Criterion 5: logs NEVER leak API keys or user text."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

from global_rewriter.config import ApiConfig
from global_rewriter.llm_client import LLMClient, LLMError
from global_rewriter.logging_setup import (
    clear_registered_secrets,
    init_logging,
    register_secret,
    sanitize_text,
)


def test_log_file_redacts_secrets_and_headers(tmp_path: Path) -> None:
    clear_registered_secrets()
    log_path = init_logging(log_dir=tmp_path)
    fake_custom_key = "my-custom-provider-key-99887766"
    fake_openai_key = "sk-proj-TestSecretKeyABCDEF123456"
    fake_gemini_key = "AIzaSyD-TestGeminiKey1234567890ABCD"
    register_secret(fake_custom_key)

    logger = logging.getLogger("global_rewriter.test")
    logger.info("Using Authorization: Bearer %s", fake_custom_key)
    logger.warning("Leaked openai=%s gemini=%s", fake_openai_key, fake_gemini_key)
    try:
        raise RuntimeError(f"Upstream rejected api_key={fake_custom_key}")
    except RuntimeError:
        logger.exception("Simulated exception")

    for handler in logging.getLogger("global_rewriter").handlers:
        handler.flush()

    log_text = log_path.read_text(encoding="utf-8")
    assert fake_custom_key not in log_text
    assert fake_openai_key not in log_text
    assert fake_gemini_key not in log_text
    assert "[REDACTED]" in log_text


def test_llm_client_never_logs_key_or_user_text(tmp_path: Path) -> None:
    clear_registered_secrets()
    log_path = init_logging(log_dir=tmp_path)
    secret_key = "sk-live-super-secret-value-000111222"
    sensitive_user_text = "这是用户的高度机密原文_UNIQUE_PAYLOAD_42"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"Invalid key {secret_key}"}})

    client = LLMClient(ApiConfig(), transport=httpx.MockTransport(handler))
    try:
        try:
            client.complete_once("sys", sensitive_user_text, secret_key, mode_tag="hotkey:idiomatic")
            assert False, "Expected LLMError"
        except LLMError as exc:
            assert exc.code == "auth"
            assert secret_key not in exc.user_message
    finally:
        client.close()

    for h in logging.getLogger("global_rewriter").handlers:
        h.flush()

    log_text = log_path.read_text(encoding="utf-8")
    assert secret_key not in log_text
    assert sensitive_user_text not in log_text
    assert "chars_in=" in log_text


def test_sanitize_text_patterns() -> None:
    assert "sk-1234567890abcdef" not in sanitize_text("bad key sk-1234567890abcdef here")
    assert "supersecretvalue" not in sanitize_text("Authorization: Bearer supersecretvalue")
