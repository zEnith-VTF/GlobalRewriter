"""Manual-only release checks against an isolated HTTP transport and hidden Qt windows."""

import threading
import time
from dataclasses import replace
from unittest.mock import Mock

import httpx
import pytest
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QApplication

from global_rewriter import __version__, controller, i18n, update_checker
from global_rewriter.ui.settings_dialog import SettingsDialog
from global_rewriter.ui.update_dialog import UpdateDialog
from global_rewriter.update_checker import (
    RELEASES_API_URL, RELEASES_PAGE_URL, SCOOP_UPDATE_CMD, UpdateCheckError, UpdateInfo,
    check_for_updates, parse_semver,
)


def release(tag="v1.10.0", **overrides):
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "html_url": f"{RELEASES_PAGE_URL}/tag/{tag}",
        "published_at": "2026-12-10T12:34:56Z",
        "body": "## Changes\n- **Faster** [lookup](https://invalid.test)\n![hidden](https://invalid.test/image)",
        **overrides,
    }


def fetch(payload):
    return check_for_updates(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)))


def test_strict_numeric_semver():
    assert parse_semver("v1.10.0") > parse_semver("1.2.0")
    assert parse_semver("0.0.0") == (0, 0, 0)
    for bad in (
        "", "ecdict-v1", "V1.0.0", "v1.3.0-rc1", "v1.3.0+build", "1.2", "1.2.3.4", "v01.3.0", "v1.00.0",
        "1.0.00", "1.0.-1", " 1.2.3", "1.2.3\n", "1.２.3", None, 123,
    ):
        assert parse_semver(bad) is None


@pytest.mark.parametrize("tag,newer", [("v1.10.0", True), ("1.2.0", False), ("v1.1.9", False)])
def test_only_documented_headers_and_plain_text(tag, newer, monkeypatch):
    monkeypatch.setattr(update_checker, "build_system_proxy_mounts", Mock(side_effect=AssertionError))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=release(tag))

    info = check_for_updates("1.2.0", transport=httpx.MockTransport(handler), timeout_seconds=7)
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "GET" and str(request.url) == RELEASES_API_URL
    assert dict(request.headers) == {
        "host": "api.github.com",
        "accept": "application/vnd.github+json",
        "user-agent": "GlobalRewriter/1.2.0",
    }
    assert request.extensions["timeout"]["read"] == 7 and not request.content
    assert info == UpdateInfo(
        "1.2.0", tag.removeprefix("v"), newer, release(tag)["html_url"],
        "2026-12-10T12:34:56Z", "Changes\nFaster lookup",
    )


@pytest.mark.parametrize("data", [
    release("ecdict-v1"), release("v1.3.0-rc1"), release(draft=True), release(prerelease=True),
    release(html_url="https://github.com.evil.test/zEnith-VTF/GlobalRewriter/releases/tag/v1.10.0"),
    release(html_url="http://github.com/zEnith-VTF/GlobalRewriter/releases/tag/v1.10.0"),
    release(html_url="https://github.com@evil.test/"), release(html_url=RELEASES_PAGE_URL + "/../settings"),
    release(html_url=RELEASES_PAGE_URL + "/tag/v2.0.0"), release(html_url=RELEASES_PAGE_URL + "/tag/v1.10.0?next=x"),
    release(html_url="file:///test"), release(body=["not plain text"]), release(published_at="<html>"),
    release(body=[]), release(published_at=False), {}, [], None,
])
def test_untrusted_or_non_app_releases_are_rejected(data):
    with pytest.raises(UpdateCheckError) as err:
        fetch(data)
    assert err.value.code == "invalid_response"
    assert isinstance(err.value.user_message, i18n.Message)


def test_notes_and_response_are_bounded():
    info = fetch(release(body='<img src="https://evil.test">**OK**\u202e\x00' + "a" * 1400))
    assert info.notes.startswith("OKaa") and info.notes.endswith("…") and len(info.notes) == 1200
    assert fetch(release(body=None)).notes == ""
    for content in (b"not JSON", b"0" * (2 * 1024 * 1024 + 1)):
        transport = httpx.MockTransport(Mock(return_value=httpx.Response(200, content=content)))
        with pytest.raises(UpdateCheckError) as err:
            check_for_updates(transport=transport)
        assert err.value.code == "invalid_response"


@pytest.mark.parametrize("status,code", [
    (403, "rate_limited"), (429, "rate_limited"), (500, "network"), (307, "network"),
    (httpx.ConnectTimeout, "timeout"), (httpx.ConnectError, "network"),
])
def test_network_errors_are_safe_and_never_follow_redirects(status, code):
    requests = []

    def handler(request):
        requests.append(request)
        if not isinstance(status, int):
            raise status("private proxy detail")
        return httpx.Response(status, headers={"Location": "https://unexpected.test"}, text="private proxy detail")

    with pytest.raises(UpdateCheckError) as err:
        check_for_updates(transport=httpx.MockTransport(handler))
    assert len(requests) == 1 and err.value.code == code
    assert "private proxy detail" not in str(err.value) and err.value.__context__ is None


def test_loopback_only_by_explicit_test_opt_in():
    handler = Mock(return_value=httpx.Response(200, json=release()))
    transport = httpx.MockTransport(handler)
    local = "http://127.0.0.1:8123/release"
    for url, allowed in ((local, False), ("https://example.org", True), ("http://localhost@evil.test/", True)):
        with pytest.raises(UpdateCheckError) as err:
            check_for_updates(api_url=url, allow_loopback=allowed, transport=transport)
        assert err.value.code == "invalid_response"
    handler.assert_not_called()
    assert check_for_updates(api_url=local, allow_loopback=True, transport=transport).has_update
    handler.assert_called_once()


@pytest.mark.parametrize("proxy", ["", "http://proxy.test:8123"])
def test_proxy_client_options(proxy, monkeypatch):
    mounts = Mock(return_value={})
    monkeypatch.setattr(update_checker, "build_system_proxy_mounts", mounts)
    original = httpx.Client
    options = {}

    def client(**kwargs):
        options.update(kwargs)
        kwargs.pop("proxy", None)
        return original(**kwargs, transport=httpx.MockTransport(lambda _: httpx.Response(200, json=release())))

    monkeypatch.setattr(update_checker.httpx, "Client", client)
    assert check_for_updates(proxy=proxy).has_update
    assert options["trust_env"] is False and options["follow_redirects"] is False
    assert options.get("proxy", "") == proxy and mounts.call_count == int(not proxy)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ctrl(app, tmp_path, monkeypatch):
    old = i18n.language_events.preference
    monkeypatch.setattr(controller, "is_autostart_enabled", lambda: False)
    send = Mock(side_effect=AssertionError("Unexpected network access"))
    monkeypatch.setattr(httpx.Client, "send", send)
    check = Mock(side_effect=AssertionError("Unexpected update request"))
    monkeypatch.setattr(controller, "check_for_updates", check)
    instance = controller.AppController(
        tmp_path / "config.toml", tmp_path / "state.json", llm_client=Mock(), uia_worker=Mock(),
        clipboard=Mock(), start_hooks=False,
    )
    instance._tray.notify = Mock()
    try:
        yield instance
    finally:
        instance.shutdown()
        i18n.set_language(old)
        app.processEvents()
        send.assert_not_called()
        check.assert_not_called()


def wait(app, predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert predicate()


def info(new=True):
    version = "1.10.0" if new else __version__
    return UpdateInfo(__version__, version, new, RELEASES_PAGE_URL + "/tag/v" + version, "2026-12-10", "Plain notes")


def test_controller_start_and_open_settings_do_not_check_or_connect(ctrl, app, monkeypatch):
    def inspect(settings):
        settings.show()
        app.processEvents()
        assert __version__ in settings._version_label.text()
        assert settings._update_btn.isEnabled() and not settings._update_status.text()
        assert ctrl._update_stop is None and ctrl._update_dialog is None
        settings.reject()
        return settings.result()

    monkeypatch.setattr(SettingsDialog, "exec_", inspect)
    ctrl._on_open_settings()
    actions = ctrl._tray._menu.actions()
    assert actions.index(ctrl._tray._update_action) == actions.index(ctrl._tray._export_diagnostics_action) + 1


def test_single_flight_background_check_and_copy_open(ctrl, app, monkeypatch):
    entered, finish = threading.Event(), threading.Event()
    threads = []

    def manual(**kwargs):
        threads.append(threading.current_thread())
        entered.set()
        finish.wait(2)
        return info()

    monkeypatch.setattr(controller, "check_for_updates", manual)
    ctrl._tray._update_action.trigger()
    assert entered.wait(1)
    assert not ctrl._tray._update_action.isEnabled()
    ctrl._check_updates()
    finish.set()
    wait(app, lambda: ctrl._update_dialog is not None)
    assert len(threads) == 1 and threads[0] is not threading.current_thread() and threads[0].daemon
    dialog = ctrl._update_dialog
    assert dialog.isVisible() and dialog._notes.toPlainText() == "Plain notes"
    assert ctrl._tray._update_action.isEnabled()
    ctrl._clipboard.write_text.assert_not_called()
    QDesktopServices.openUrl.assert_not_called()
    dialog._copy.click()
    ctrl._clipboard.write_text.assert_called_once_with(SCOOP_UPDATE_CMD, exclude_from_history=False)
    assert dialog._feedback.text() == i18n.tr("copied")
    QDesktopServices.openUrl.return_value = True
    dialog._open.click()
    assert QDesktopServices.openUrl.call_args.args[0].toString() == info().release_url
    assert ctrl._update_dialog is None


def test_latest_feedback_in_tray_and_settings(ctrl, app, monkeypatch):
    check = Mock(return_value=info(False))
    monkeypatch.setattr(controller, "check_for_updates", check)
    ctrl._tray._update_action.trigger()
    wait(app, lambda: ctrl._update_stop is None)
    assert __version__ in ctrl._tray.notify.call_args.args[1] and ctrl._update_dialog is None

    def inspect(settings):
        settings.show()
        settings._update_btn.click()
        assert not settings._update_btn.isEnabled() and settings._save_btn.isEnabled()
        wait(app, lambda: ctrl._update_stop is None)
        assert settings._update_status.property("kind") == "ok" and settings._update_btn.isEnabled()
        assert __version__ in settings._update_status.text() and ctrl._update_dialog is None
        settings.reject()
        return settings.result()

    monkeypatch.setattr(SettingsDialog, "exec_", inspect)
    ctrl._on_open_settings()
    assert check.call_count == 2


def test_settings_failure_shows_browser_fallback_and_later(ctrl, app, monkeypatch):
    monkeypatch.setattr(controller, "check_for_updates", Mock(side_effect=UpdateCheckError("rate_limited")))

    def inspect(settings):
        settings.show()
        settings._update_btn.click()
        wait(app, lambda: ctrl._update_dialog is not None)
        assert settings._update_status.property("kind") == "err"
        dialog = ctrl._update_dialog
        assert not dialog._copy.isVisible() and dialog._feedback.text() == i18n.tr("update_rate_limited")
        dialog._open.click()
        assert QDesktopServices.openUrl.call_args.args[0].toString() == RELEASES_PAGE_URL
        assert dialog._feedback.text() == i18n.tr("update_open_failed")
        dialog._later.click()
        assert ctrl._update_dialog is None
        settings.reject()
        return settings.result()

    monkeypatch.setattr(SettingsDialog, "exec_", inspect)
    ctrl._on_open_settings()


def test_check_discarded_after_settings_closed(ctrl, app, monkeypatch):
    finish = threading.Event()

    def slow(**kwargs):
        finish.wait(2)
        return info()

    def inspect(settings):
        settings._update_btn.click()
        settings.reject()
        return settings.result()

    monkeypatch.setattr(controller, "check_for_updates", slow)
    monkeypatch.setattr(SettingsDialog, "exec_", inspect)
    ctrl._on_open_settings()
    finish.set()
    wait(app, lambda: ctrl._update_stop is None)
    assert ctrl._update_dialog is None and ctrl._tray._update_action.isEnabled()
    ctrl._tray.notify.assert_not_called()


def test_dialog_validates_release_again_and_catches_clipboard_failure(app):
    clipboard = Mock()
    clipboard.write_text.side_effect = OSError
    dialog = UpdateDialog(replace(info(), release_url="https://invalid.test"), clipboard)
    try:
        dialog.show()
        dialog._copy.click()
        assert dialog._feedback.text() == i18n.tr("copy_error")
        dialog._open.click()
        assert QDesktopServices.openUrl.call_args.args[0].toString() == RELEASES_PAGE_URL
    finally:
        dialog.close()
