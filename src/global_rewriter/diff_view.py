"""Word-level inline diff renderer for comparing original vs rewritten text."""

from __future__ import annotations

import difflib
import html
import re

from global_rewriter.ui.theme import current_palette

# Split into words, CJK single characters, whitespace runs, or punctuation for clean diffs.
_TOKEN_RE = re.compile(r"[A-Za-z0-9'’\-]+|[\u4e00-\u9fff]|[^\S\r\n]+|\r?\n|[^\w\s]", re.UNICODE)


def tokenize_for_diff(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.replace("\r\n", "\n").replace("\r", "\n"))


def _escape_tokens(tokens: list[str]) -> str:
    return html.escape("".join(tokens)).replace("\n", "<br/>")


def render_inline_diff_html(original: str, revised: str) -> str:
    """Render clean word-level inline diff HTML (red strikethrough + green additions)."""
    palette = current_palette()
    font_stack = "'Segoe UI', 'Microsoft YaHei UI', sans-serif"
    orig_tokens = tokenize_for_diff(original)
    rev_tokens = tokenize_for_diff(revised)

    matcher = difflib.SequenceMatcher(None, orig_tokens, rev_tokens, autojunk=False)
    parts: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            parts.append(_escape_tokens(rev_tokens[j1:j2]))
            continue
        if tag in ("delete", "replace"):
            parts.append(
                f'<span style="background-color: {palette.diff_del_bg}; color: {palette.diff_del_fg}; '
                f'text-decoration: line-through;">{_escape_tokens(orig_tokens[i1:i2])}</span>'
            )
        if tag == "replace":
            parts.append(" ")
        if tag in ("insert", "replace"):
            parts.append(
                f'<span style="background-color: {palette.diff_ins_bg}; color: {palette.diff_ins_fg};">'
                f'{_escape_tokens(rev_tokens[j1:j2])}</span>'
            )

    return (
        f'<div style="font-family: {font_stack}; font-size: 15px; '
        f'line-height: 150%; color: {palette.text_primary}; background-color: {palette.bg_base};">'
        f'{"".join(parts)}</div>'
    )
