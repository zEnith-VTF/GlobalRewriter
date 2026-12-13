"""Offline tests for dictionary audio routing, caching and local SAPI fallback."""

from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from global_rewriter import pronunciation


@pytest.fixture(autouse=True)
def run_audio_inline(monkeypatch):
    # Run the real worker to completion without changing threading for other modules.
    def make_thread(*, target, **kwargs):
        return SimpleNamespace(start=target)

    monkeypatch.setattr(pronunciation, "threading", SimpleNamespace(Thread=make_thread))


@pytest.mark.parametrize("accent", ["us", "uk"])
def test_offline_bypasses_http_proxy_and_cache(monkeypatch, accent: str) -> None:
    sapi = Mock()
    monkeypatch.setattr(pronunciation, "_speak_offline_sapi", sapi)
    forbidden = Mock(side_effect=AssertionError("Online audio path was entered"))
    for name in (
        "_fetch_pronunciation_mp3",
        "_get_audio_cache_dir",
        "build_system_proxy_mounts",
        "_play_mp3_via_mci",
    ):
        monkeypatch.setattr(pronunciation, name, forbidden)
    monkeypatch.setattr(httpx, "Client", forbidden)

    pronunciation.play_word_pronunciation_async(" example ", accent=accent, online_enabled=False)

    forbidden.assert_not_called()
    sapi.assert_called_once_with("example")


def test_inaccessible_cache_falls_back_to_sapi(monkeypatch) -> None:
    sapi = Mock()
    monkeypatch.setattr(pronunciation, "_speak_offline_sapi", sapi)
    monkeypatch.setattr(pronunciation, "_get_audio_cache_dir", Mock(side_effect=PermissionError))
    client = Mock(side_effect=AssertionError("Unexpected HTTP client"))
    monkeypatch.setattr(httpx, "Client", client)

    pronunciation.play_word_pronunciation_async("example", online_enabled=True)

    client.assert_not_called()
    sapi.assert_called_once_with("example")


@pytest.mark.parametrize(
    "accent, voice_type, status, playable",
    [
        ("us", "2", 200, True),
        ("uk", "1", 200, False),
        ("us", "2", 503, False),
    ],
)
def test_online_audio_and_fallback(
    tmp_path: Path, monkeypatch, accent: str, voice_type: str, status: int, playable: bool
) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, content=b"x" * 600)

    monkeypatch.setattr(pronunciation, "_get_audio_cache_dir", lambda: tmp_path)
    monkeypatch.setattr(pronunciation, "build_system_proxy_mounts", lambda: {})
    client = partial(httpx.Client, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(httpx, "Client", client)
    mci = Mock(return_value=playable)
    sapi = Mock()
    monkeypatch.setattr(pronunciation, "_play_mp3_via_mci", mci)
    monkeypatch.setattr(pronunciation, "_speak_offline_sapi", sapi)

    pronunciation.play_word_pronunciation_async("example", accent=accent, online_enabled=True)

    assert len(requests) == 1
    assert requests[0].url.host == "dict.youdao.com"
    assert requests[0].url.params == httpx.QueryParams(audio="example", type=voice_type)
    assert mci.call_count == (1 if status == 200 else 0)
    if playable:
        sapi.assert_not_called()
        # Default-on playback should reuse the local MP3 without another request.
        pronunciation.play_word_pronunciation_async("example", accent=accent)
        assert len(requests) == 1
        assert mci.call_count == 2
    else:
        sapi.assert_called_once_with("example")
