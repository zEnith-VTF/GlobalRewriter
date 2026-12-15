"""Application bootstrap: Per-Monitor DPI v2, single-instance mutex, Qt event loop."""

from __future__ import annotations

import ctypes
import gc
import logging
import os
import signal
import sys
import tempfile
from ctypes import wintypes

from global_rewriter import APP_NAME
from global_rewriter.logging_setup import init_logging, install_exception_hooks, report_uncaught_exception
from global_rewriter.win32_dpi import enable_per_monitor_dpi_v2

ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = "Local\\GlobalRewriter_SingleInstance_Mutex"

kernel32 = ctypes.windll.kernel32
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL


def _acquire_single_instance_mutex(name: str = MUTEX_NAME):
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return None, False
    already_exists = int(kernel32.GetLastError()) == ERROR_ALREADY_EXISTS
    return handle, already_exists


def main() -> int:
    # 1. Per-Monitor DPI v2 must be configured before QApplication is created.
    enable_per_monitor_dpi_v2()

    # 2. Prevent duplicate tray instances and conflicting hooks.
    measure = "--measure-footprint" in sys.argv[1:]
    smoke = "--smoke-test" in sys.argv[1:]
    mutex_name = MUTEX_NAME
    if smoke:
        mutex_name += "_Smoke"
        # Isolate even a manual smoke run before initializing logs or configuration.
        profile = tempfile.mkdtemp(prefix="GlobalRewriter-smoke-")
        os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = profile
    elif measure:
        mutex_name += "_Footprint"
    mutex_handle, already_exists = _acquire_single_instance_mutex(mutex_name)
    if already_exists:
        if mutex_handle:
            kernel32.CloseHandle(mutex_handle)
        return 0

    try:
        log_path = init_logging()
        restore = install_exception_hooks(None if smoke or measure else _show_error)
        try:
            return _run_qt(smoke, measure, log_path)
        finally:
            restore()
    finally:
        if mutex_handle:
            kernel32.CloseHandle(mutex_handle)


def _show_error() -> None:
    from PyQt5.QtWidgets import QApplication, QMessageBox

    from global_rewriter.i18n import tr

    app = QApplication.instance() or QApplication([])
    if app is not None:
        QMessageBox.critical(None, APP_NAME, tr("uncaught_error"))


def _run_qt(smoke: bool, measure: bool, log_path) -> int:
    logger = logging.getLogger("global_rewriter.main")
    logger.info("Starting %s (log=%s)", APP_NAME, log_path)

    # Use Qt5's built-in FreeType font engine on Windows for smooth, non-jagged CJK & IPA text.
    os.environ.setdefault("QT_QPA_PLATFORM", "windows:fontengine=freetype")

    from PyQt5.QtCore import Qt, QTimer
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QApplication

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    from global_rewriter.ui.icons import build_tray_icon
    from global_rewriter.ui.theme import install_fluent_style

    app = QApplication(sys.argv)
    install_fluent_style()
    base_font = QFont("Microsoft YaHei UI", 10)
    base_font.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
    base_font.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(base_font)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(build_tray_icon("idle"))
    app.setQuitOnLastWindowClosed(False)

    from global_rewriter.controller import AppController

    controller = AppController(start_hooks=not smoke, measure_footprint=measure or smoke, show_tray=not smoke)
    app.aboutToQuit.connect(controller.shutdown)
    gc.collect()

    # Allow graceful Ctrl+C / SIGTERM termination when launched from terminal or test harness.
    def _handle_sig(*_args) -> None:
        QTimer.singleShot(0, controller.shutdown_and_quit)

    try:
        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)
    except Exception:
        pass

    if smoke:
        # Fail the smoke run if the frozen projections or their data tables are missing.
        from PyQt5.QtGui import QImage

        from global_rewriter.ocr_engine import OcrError, WindowsOcrEngine

        blank = QImage(128, 64, QImage.Format_RGB32)
        blank.fill(Qt.white)
        try:
            WindowsOcrEngine().recognize_qimage(blank)
        except OcrError as exc:
            if exc.code not in {"no_language_pack", "no_text"}:
                raise
        logger.info("Windows OCR imports ready")
        logger.info("Smoke test ready GUI PID=%d", os.getpid())
        QTimer.singleShot(1_500, Qt.PreciseTimer, app.quit)
    elif measure:
        # PID distinguishes the Qt process from the one-file unpacking parent.
        logger.info("Footprint ready GUI PID=%d", os.getpid())
        QTimer.singleShot(30_000, Qt.PreciseTimer, app.quit)

    return app.exec_()


def run() -> int:
    """Handle startup or event-loop failures after main restores the caller's hooks."""
    try:
        return main()
    except Exception as exc:
        isolated = "--measure-footprint" in sys.argv or "--smoke-test" in sys.argv
        report_uncaught_exception(type(exc), exc, exc.__traceback__, on_main_error=None if isolated else _show_error)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
