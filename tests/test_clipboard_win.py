"""Live Windows clipboard backup/restore, copy-wait, and paste-restore round-trip tests."""

from __future__ import annotations

from global_rewriter.clipboard_win import ClipboardManager


def test_clipboard_backup_and_restore_preserves_unicode() -> None:
    cb = ClipboardManager()
    # Preserve the user's real clipboard across the entire test!
    user_original = cb.backup()
    try:
        cb.write_text("原始剪贴板内容 🎉 Line1\r\nLine2", exclude_from_history=True)
        snap = cb.backup()

        seq_temp = cb.write_text("临时替换文本", exclude_from_history=True)
        assert cb.read_text() == "临时替换文本"

        restored = cb.restore(snap, expected_seq=seq_temp)
        assert restored is True
        assert cb.read_text() == "原始剪贴板内容 🎉 Line1\r\nLine2"
    finally:
        cb.restore(user_original)


def test_clipboard_restore_skips_when_externally_modified() -> None:
    cb = ClipboardManager()
    user_original = cb.backup()
    try:
        cb.write_text("older", exclude_from_history=True)
        snap = cb.backup()
        seq_temp = cb.write_text("temp", exclude_from_history=True)
        # Simulate user manually copying something newer before restore runs
        cb.write_text("user-new-copy", exclude_from_history=True)

        restored = cb.restore(snap, expected_seq=seq_temp)
        assert restored is False
        assert cb.read_text() == "user-new-copy"
    finally:
        cb.restore(user_original)


def test_copy_selection_and_paste_restore_flows() -> None:
    cb = ClipboardManager()
    user_original = cb.backup()
    try:
        cb.write_text("用户原有剪贴板", exclude_from_history=True)

        # Simulate target app responding to Ctrl+C by writing selection to clipboard
        def fake_ctrl_c() -> None:
            cb.write_text("选中的中文句子", exclude_from_history=True)

        copied, _ = cb.copy_selection(fake_ctrl_c, timeout_ms=300)
        assert copied == "选中的中文句子"
        assert cb.read_text() == "用户原有剪贴板"

        # Simulate paste_and_restore verifying target app sees replacement during Ctrl+V
        seen_during_paste: list[str | None] = []

        def fake_ctrl_v() -> None:
            seen_during_paste.append(cb.read_text())

        cb.paste_and_restore("Natural English result", fake_ctrl_v, restore_delay_ms=60)
        assert seen_during_paste == ["Natural English result"]
        assert cb.read_text() == "用户原有剪贴板"
    finally:
        cb.restore(user_original)
