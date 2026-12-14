"""Inspect the one-file Windows build and check startup with an isolated profile."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    exe = Path("dist/GlobalRewriter.exe").resolve(strict=True)
    size = exe.stat().st_size
    if not 10 * 1024**2 < size <= 32_000_000:
        raise RuntimeError(f"Unexpected one-file size: {size} bytes")

    archive = subprocess.check_output(
        [sys.executable, "-m", "PyInstaller.utils.cliutils.archive_viewer", "-r", "-b", str(exe)],
        text=True,
    )
    for module in ("global_rewriter.controller", "global_rewriter.ocr_engine", "winrt.windows.media.ocr"):
        if module not in archive:
            raise RuntimeError(f"Missing embedded module {module}")
    if re.search(r"(?im)(?:^|\s|[/\\])(?:PIL|onnxruntime)(?:[./\\]|$)", archive):
        raise RuntimeError("Unexpected image processing dependency in the executable")
    print(f"GlobalRewriter.exe: {size} bytes, OCR + WinRT present, no PIL or onnxruntime")

    # A unique directory prevents a previous successful run from satisfying the checks.
    profile = Path(tempfile.mkdtemp(prefix="rewriter-ci-"))
    env = os.environ.copy()
    for key in ("APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"):
        env[key] = str(profile)
    env.pop("REWRITER_API_KEY", None)
    subprocess.run([exe, "--smoke-test"], cwd=profile, env=env, timeout=60, check=True)
    logs = list(profile.glob("GlobalRewriter-smoke-*/GlobalRewriter/logs/rewriter.log"))
    if len(logs) != 1:
        raise RuntimeError("Expected a single isolated startup log")
    log = logs[0].read_text(encoding="utf-8")
    if "Windows OCR imports ready" not in log:
        raise RuntimeError("Missing Windows OCR import marker")
    print("Windows OCR imports ready")
    if "Tray initialized visible=False" not in log:
        raise RuntimeError("Expected a fully initialized hidden system tray icon")
    if not re.search(r"Smoke test ready GUI PID=\d+.*Application shut down cleanly", log, re.S):
        raise RuntimeError("Missing Qt readiness or clean shutdown marker")
    print("--smoke-test: exit 0, Qt ready, tray hidden, application shut down cleanly")


if __name__ == "__main__":
    main()
