"""Synthetic, memory-only OCR fixtures. No capture, provider, real credentials or GUI windows."""

from __future__ import annotations

import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

import httpx
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QImage, QPainter
from PyQt5.QtWidgets import QApplication

from global_rewriter import ocr_engine as ocr
from global_rewriter.config import ApiConfig, OcrConfig
from global_rewriter.i18n import Message
from global_rewriter.llm_client import LLMClient
from global_rewriter.ocr_engine import (
    OcrError,
    OcrResult,
    VisionLlmOcrEngine,
    WindowsOcrEngine,
    image_to_png,
    normalize_ocr_text,
    prepare_vision_png,
    recognize_image,
)


def test_normalize_ocr_text():
    assert normalize_ocr_text(["你 好 世 界"]) == "你好世界"
    assert normalize_ocr_text(["这 个 PR 很 好"]) == "这个 PR 很好"
    assert normalize_ocr_text(["Hello world  and more"]) == "Hello world  and more"
    assert normalize_ocr_text(["2026 年 12 月 ， 晴 。"]) == "2026 年 12 月，晴。"
    assert normalize_ocr_text(["", "  今 天\t真 好  ", "  ", "Hello, OCR!", ""]) == "今天真好\n\nHello, OCR!"
    assert normalize_ocr_text(["日 本 語　で す 。", "안 녕 하 세 요"]) == "日本語です。\n안녕하세요"
    assert normalize_ocr_text(["𠀀 好 ！ “ 你 好 ”"]) == "𠀀好！“你好”"
    assert normalize_ocr_text(["", " \t "]) == ""


def _synthetic(text="", font_name="Arial", width=1100, height=180):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(Qt.white)
    if text:
        painter = QPainter(image)
        try:
            font = QFont(font_name)
            font.setPixelSize(70)
            painter.setFont(font)
            painter.setPen(Qt.black)
            painter.drawText(image.rect(), Qt.AlignCenter, text)
        finally:
            painter.end()
    return image


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_native_windows_ocr_language_packs_and_real_decoding(app, tmp_path, monkeypatch):
    from winrt.windows.media.ocr import OcrEngine

    installed = tuple(pack.language_tag for pack in OcrEngine.available_recognizer_languages)
    engine = WindowsOcrEngine()
    assert engine.available_languages() == installed
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TMP", str(tmp_path))
    monkeypatch.setenv("TEMP", str(tmp_path))
    forbidden = Mock(side_effect=AssertionError("Unexpected file or network access"))
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr("tempfile.NamedTemporaryFile", forbidden)
    monkeypatch.setattr("tempfile.mkstemp", forbidden)
    monkeypatch.setattr("tempfile.TemporaryFile", forbidden)
    cases = (
        ("en", "en-US", "Hello GlobalRewriter", "Arial"),
        ("zh-hans", "zh-Hans-CN", "你好世界", "Microsoft YaHei UI"),
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        for prefix, default, expected, font in cases:
            tag = next((t for t in installed if t.lower().startswith(prefix)), None)
            png = image_to_png(_synthetic(expected, font))
            if tag is None:
                with pytest.raises(OcrError) as error:
                    engine.recognize_png(png, language=default)
                assert error.value.code == "no_language_pack"
                continue
            start = time.perf_counter()
            result = pool.submit(
                engine.recognize_png, png, language=tag, cancel_event=threading.Event()
            ).result(timeout=5)
            assert (time.perf_counter() - start) < 1
            assert result.engine == "windows" and result.language.lower().startswith(prefix)
            assert result.text == expected and result.lines == (expected,)
            assert 0 <= result.elapsed_ms < 1000
            assert expected not in repr(result)
    with pytest.raises(OcrError) as error:
        engine.recognize_qimage(_synthetic())
    assert error.value.code == ("no_text" if installed else "no_language_pack")
    with pytest.raises(OcrError) as error:
        engine.recognize_png(b"", language="zz-ZZ")
    assert error.value.code == "no_language_pack"
    assert isinstance(error.value.user_message, Message) and "zz-ZZ" in error.value.user_message
    if installed:
        with pytest.raises(OcrError) as error:
            engine.recognize_png(b"invalid")
        assert error.value.code == "engine_unavailable"
    forbidden.assert_not_called()
    assert not list(tmp_path.iterdir())
    # Exceptions and closed streams must not leave the next apartment unusable.
    assert engine.available_languages() == installed


def test_auto_prefers_profile_then_installed_packs(monkeypatch):
    from winrt.windows.media import ocr as native

    profile = object()
    packs = [SimpleNamespace(language_tag=t) for t in ("ja", "en-US", "zh-Hans-CN")]
    engine = Mock(available_recognizer_languages=packs)
    engine.try_create_from_user_profile_languages.return_value = profile
    engine.try_create_from_language.side_effect = lambda pack: pack
    monkeypatch.setattr(native, "OcrEngine", engine)
    assert ocr._recognizer("auto") is profile
    engine.try_create_from_user_profile_languages.return_value = None
    assert ocr._recognizer("auto") is packs[1]
    engine.available_recognizer_languages = []
    with pytest.raises(OcrError) as error:
        ocr._recognizer("auto")
    assert error.value.code == "no_language_pack"


def test_unavailable_runtime_and_cancellation(monkeypatch):
    import winrt.runtime
    from winrt.windows.foundation import AsyncStatus

    monkeypatch.setattr(winrt.runtime, "init_apartment", Mock(side_effect=OSError("native failure")))
    engine = WindowsOcrEngine()
    assert engine.available_languages() == ()
    with pytest.raises(OcrError) as error:
        engine.recognize_png(b"")
    assert error.value.code == "engine_unavailable" and error.value.__context__ is None
    event = threading.Event()
    event.set()
    with pytest.raises(OcrError) as error:
        engine.recognize_qimage(QImage(), cancel_event=event)
    assert error.value.code == "cancelled"
    operation = Mock()
    operation.status = AsyncStatus.STARTED
    with pytest.raises(OcrError) as error:
        ocr._wait(operation, event)
    operation.cancel.assert_called_once()
    assert error.value.code == "cancelled"


def test_slow_native_operation_does_not_register_multiple_completion_handlers():
    from winrt.windows.foundation import AsyncStatus

    operation = Mock()
    type(operation).status = PropertyMock(side_effect=[AsyncStatus.STARTED] * 8 + [AsyncStatus.COMPLETED])
    operation.get_results.return_value = 123
    assert ocr._wait(operation, threading.Event()) == 123
    operation.wait.assert_not_called()
    operation.get.assert_not_called()
    operation.get_results.assert_called_once()


def test_vision_resizes_both_orientations_and_removes_metadata():
    for width, height in ((4096, 1024), (1024, 4096), (700, 160)):
        image = _synthetic(width=width, height=height)
        image.setText("description", "private metadata")
        result = QImage.fromData(prepare_vision_png(image_to_png(image)), "PNG")
        assert max(result.width(), result.height()) == min(2048, max(width, height))
        assert result.width() * height == result.height() * width
        assert not result.textKeys()
    with pytest.raises(OcrError):
        prepare_vision_png(b"not png")
    with pytest.raises(OcrError):
        image_to_png(QImage())


def test_vision_dispatch_and_client():
    import base64
    import json

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hello\n\nWorld"}}]})

    cfg = ApiConfig(base_url="http://localhost:11434/v1")
    client = LLMClient(cfg, httpx.MockTransport(handler))
    try:
        image = _synthetic(width=3000)
        result = recognize_image(
            image, OcrConfig(engine="vision", vision_model="qwen2.5vl"), client=client, expected_base_url=cfg.base_url
        )
        assert result.engine == "vision" and result.language == "auto"
        assert result.lines == ("Hello", "", "World") and result.text == "Hello\n\nWorld"
        assert len(requests) == 1 and "authorization" not in requests[0].headers
        payload = json.loads(requests[0].content)
        assert payload["model"] == "qwen2.5vl"
        url = payload["messages"][1]["content"][1]["image_url"]["url"]
        assert QImage.fromData(base64.b64decode(url.split(",", 1)[1])).width() == 2048
        with pytest.raises(OcrError) as error:
            VisionLlmOcrEngine(client).recognize_png(image_to_png(image), expected_base_url="https://different.test")
        assert error.value.code == "cancelled" and len(requests) == 1
    finally:
        client.close()


def test_default_is_offline_even_with_client_and_credentials(monkeypatch):
    client = Mock()
    windows = Mock(return_value=OcrResult("ok", "windows", "ja", 1, ("ok",)))
    monkeypatch.setattr(WindowsOcrEngine, "recognize_png", windows)
    png = image_to_png(_synthetic())
    assert recognize_image(png, client=client).engine == "windows"
    windows.assert_called_once_with(png, language="auto", cancel_event=None)
    for code in ("no_language_pack", "no_text", "engine_unavailable", "cancelled"):
        windows.side_effect = OcrError(code)
        with pytest.raises(OcrError) as error:
            recognize_image(png, client=client, api_key="fixture")
        assert error.value.code == code
    consent = OcrConfig(auto_fallback_to_vision=True)
    with pytest.raises(OcrError) as error:
        recognize_image(png, consent, client=client)
    assert error.value.code == "cancelled"
    windows.side_effect = OcrError("no_text")
    for config in (
        OcrConfig(enabled=False, engine="vision"),
        OcrConfig(engine="invalid", auto_fallback_to_vision=True),
    ):
        with pytest.raises(OcrError):
            recognize_image(png, config, client=client)
    with pytest.raises(OcrError, match=".") as error:
        recognize_image(png, consent)
    assert error.value.code == "vision_disabled"
    client.complete_vision_once.assert_not_called()
    client.complete_vision_once.return_value = "ok"
    assert recognize_image(png, consent, client=client).engine == "vision"
    client.complete_vision_once.assert_called_once()


def test_event_set_during_local_failure_must_block_fallback(monkeypatch):
    client = Mock()
    stop = threading.Event()

    def fail(*args, **kwargs):
        stop.set()
        raise OcrError("no_text")

    monkeypatch.setattr(WindowsOcrEngine, "recognize_png", fail)
    with pytest.raises(OcrError) as error:
        recognize_image(b"unused", OcrConfig(auto_fallback_to_vision=True), client=client, cancel_event=stop)
    assert error.value.code == "cancelled"
    client.complete_vision_once.assert_not_called()
