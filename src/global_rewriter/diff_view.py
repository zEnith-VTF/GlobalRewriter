"""Word-level inline diff renderer for comparing original vs rewritten text."""

from __future__ import annotations

import difflib
import html
import re

# Split into words, CJK single characters, whitespace runs, or punctuation for clean diffs.
_TOKEN_RE = re.compile(r"[A-Za-z0-9'’\-]+|[\u4e00-\u9fff]|[^\S\r\n]+|\r?\n|[^\w\s]", re.UNICODE)


def tokenize_for_diff(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.replace("\r\n", "\n").replace("\r", "\n"))


def _escape_tokens(tokens: list[str]) -> str:
    return html.escape("".join(tokens)).replace("\n", "<br/>")


def render_inline_diff_html(original: str, revised: str) -> str:
    """Render clean DeepL-Write-style inline diff HTML (red strikethrough + green additions)."""
    font_stack = "'Segoe UI', 'Microsoft YaHei UI', sans-serif"
    orig_tokens = tokenize_for_diff(original)
    rev_tokens = tokenize_for_diff(revised)

    matcher = difflib.SequenceMatcher(None, orig_tokens, rev_tokens, autojunk=False)
    parts: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            parts.append(_escape_tokens(rev_tokens[j1:j2]))
        elif tag == "delete":
            del_html = _escape_tokens(orig_tokens[i1:i2])
            parts.append(
                f'<span style="background-color: #462226; color: #F87171; '
                f'text-decoration: line-through;">{del_html}</span>'
            )
        elif tag == "insert":
            ins_html = _escape_tokens(rev_tokens[j1:j2])
            parts.append(
                f'<span style="background-color: #1D3B2A; color: #4ADE80;">{ins_html}</span>'
            )
        elif tag == "replace":
            del_html = _escape_tokens(orig_tokens[i1:i2])
            ins_html = _escape_tokens(rev_tokens[j1:j2])
            parts.append(
                f'<span style="background-color: #462226; color: #F87171; '
                f'text-decoration: line-through;">{del_html}</span> '
                f'<span style="background-color: #1D3B2A; color: #4ADE80;">{ins_html}</span>'
            )

    return (
        f'<div style="font-family: {font_stack}; font-size: 15px; '
        f'line-height: 150%; color: #F4F5F7;">{"".join(parts)}</div>'
    )
