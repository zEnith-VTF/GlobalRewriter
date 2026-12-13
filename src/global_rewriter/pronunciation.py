"""Lightweight word pronunciation playback via cached audio + Windows MCI with offline SAPI fallback."""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import threading
import urllib.parse
from pathlib import Path

import httpx

from global_rewriter import APP_NAME
from global_rewriter.config import ApiConfig
from global_rewriter.llm_client import build_system_proxy_mounts

logger = logging.getLogger("global_rewriter.audio")

winmm = getattr(ctypes.windll, "winmm", None)
if winmm is not None:
    winmm.mciSendStringW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_uint,
        ctypes.c_void_p,
    ]
    winmm.mciSendStringW.restype = ctypes.c_uint

_PLAY_LOCK = threading.Lock()
_MCI_ALIAS = "gr_word_audio"


def _get_audio_cache_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
    d = Path(local) / APP_NAME / "audio_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _play_mp3_via_mci(mp3_path: Path) -> bool:
    if winmm is None or not mp3_path.is_file():
        return False
    buf = ctypes.create_unicode_buffer(128)
    with _PLAY_LOCK:
        winmm.mciSendStringW(f"close {_MCI_ALIAS}", buf, 128, None)
        err = winmm.mciSendStringW(
            f'open "{mp3_path}" type mpegvideo alias {_MCI_ALIAS}', buf, 128, None
        )
        if err != 0:
            return False
        err = winmm.mciSendStringW(f"play {_MCI_ALIAS} wait", buf, 128, None)
        winmm.mciSendStringW(f"close {_MCI_ALIAS}", buf, 128, None)
        return err == 0


def _speak_offline_sapi(text: str) -> bool:
    """Zero-dependency offline fallback using Windows built-in SAPI5 SpVoice."""
    try:
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError as exc:
            if getattr(exc, "winerror", None) != -2147417850:
                raise
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        voice.Speak(text, 0)
        return True
    except Exception as exc:
        logger.debug("Offline SAPI fallback unavailable: %s", type(exc).__name__)
        return False


def _fetch_pronunciation_mp3(word: str, accent: str = "us", proxy: str = "") -> Path | None:
    """Fetch & locally cache natural word audio (accent: 'us' | 'uk')."""
    cleaned = word.strip()
    if not cleaned:
        return None
    cache_dir = _get_audio_cache_dir()
    key_hash = hashlib.sha1(f"{cleaned.lower()}:{accent}".encode("utf-8")).hexdigest()[:16]
    target = cache_dir / f"{key_hash}.mp3"
    if target.is_file() and target.stat().st_size > 512:
        return target

    voice_type = 2 if accent == "us" else 1
    url = f"https://dict.youdao.com/dictvoice?audio={urllib.parse.quote(cleaned)}&type={voice_type}"
    kwargs: dict = {"timeout": 5.0, "follow_redirects": True, "trust_env": False}
    if proxy:
        kwargs["proxy"] = proxy
    else:
        mounts = build_system_proxy_mounts()
        if mounts:
            kwargs["mounts"] = mounts

    try:
        with httpx.Client(**kwargs) as client:
            resp = client.get(url)
            if resp.status_code == 200 and len(resp.content) > 512:
                tmp = target.with_suffix(".mp3.tmp")
                tmp.write_bytes(resp.content)
                tmp.replace(target)
                return target
    except Exception as exc:
        logger.debug("Online pronunciation fetch failed: %s", type(exc).__name__)
    return None


def play_word_pronunciation_async(
    word: str,
    accent: str = "us",
    proxy: str = "",
    *,
    online_enabled: bool = ApiConfig.online_pronunciation,
) -> None:
    """Play asynchronously, bypassing both the audio cache and HTTP when offline."""
    cleaned = word.strip()
    if not cleaned:
        return

    def _worker() -> None:
        if online_enabled:
            try:
                mp3 = _fetch_pronunciation_mp3(cleaned, accent=accent, proxy=proxy)
                if mp3 is not None and _play_mp3_via_mci(mp3):
                    return
            except OSError as exc:
                logger.debug("Pronunciation cache or playback unavailable: %s", type(exc).__name__)
        _speak_offline_sapi(cleaned)

    threading.Thread(
        target=_worker, name="GlobalRewriter-Audio", daemon=True
    ).start()
