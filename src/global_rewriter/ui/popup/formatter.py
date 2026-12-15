"""HTML for translated text, dictionary entries and inline writing comparisons."""

from __future__ import annotations

import html
import re

from global_rewriter.diff_view import render_inline_diff_html
from global_rewriter.ui.theme import current_palette

from .styles import OUTPUT_FONT_STACK

_HEADWORD_IPA_RE = re.compile(r"^([A-Za-z][A-Za-z'’\-]{0,34})\s+(.+)$")
_POS_LINE_RE = re.compile(r"^([a-zA-Z]{1,6}\.)\s*(.+)$")
_EXAMPLE_PREFIX_RE = re.compile(r"^(例[：:]|e\.g\.[：:]?)\s*(.*)$", re.IGNORECASE)


def format_output_html(raw_text: str, is_word_lookup: bool = False) -> str:
    """Format plain LLM output into theme-aware rich text.

    In dictionary word-lookup mode, highlights the headword (21px bold) and core Chinese
    definitions (17px bright medium) while keeping phonetics and examples understated.
    In regular translation/writing mode, renders crisp 15px body text with airy line height.
    """
    palette = current_palette()
    font_stack = OUTPUT_FONT_STACK
    if not raw_text:
        return ""

    if not is_word_lookup:
        safe = html.escape(raw_text).replace("\r\n", "\n").replace("\r", "\n")
        paragraphs = safe.split("\n")
        body = "<br/>".join(paragraphs)
        return (
            f'<div style="font-family: {font_stack}; font-size: 15px; '
            f'line-height: 145%; color: {palette.text_primary};">{body}</div>'
        )

    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    examples: list[str] = []
    headword_done = False

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            continue

        # 1. Headword + phonetics on one clean baseline (saves vertical space so examples fit without scrolling!)
        if not headword_done:
            headword_done = True
            m_hw = _HEADWORD_IPA_RE.match(stripped)
            if m_hw:
                word = html.escape(m_hw.group(1))
                ipa = html.escape(m_hw.group(2))
                blocks.append(
                    f'<p style="margin: 0 0 8px 0;">'
                    f'<span style="font-size: 20px; font-weight: 700; color: {palette.headword_fg};">{word}</span>'
                    f'&nbsp;&nbsp;&nbsp;'
                    f'<span style="font-size: 12px; color: {palette.ipa_fg};">{ipa}</span></p>'
                )
            else:
                blocks.append(
                    f'<p style="margin: 0 0 8px 0; font-size: 20px; font-weight: 700; '
                    f'color: {palette.headword_fg};">{html.escape(stripped)}</p>'
                )
            continue

        # Qt paints paragraph backgrounds separately. Group the entire example in one cell.
        if match := _EXAMPLE_PREFIX_RE.match(stripped):
            prefix = html.escape(match[1])
            if prefix.lower().startswith("e.g."):
                prefix += " "
            examples.append(
                f'<span style="font-size: 13px; color: {palette.example_fg};">'
                f'<span style="color: {palette.example_sub_fg};">{prefix}</span>{html.escape(match[2])}</span>'
            )
            continue
        if examples:
            examples.append(
                f'<span style="font-size: 12px; color: {palette.example_sub_fg};">{html.escape(stripped)}</span>'
            )
            continue

        # 3. Core definition lines (hero content: 17px bright + blue italic POS tag)
        m_pos = _POS_LINE_RE.match(stripped)
        if m_pos:
            pos = html.escape(m_pos.group(1))
            meaning = html.escape(m_pos.group(2))
            blocks.append(
                f'<p style="margin: 0 0 4px 0; font-size: 17px; line-height: 138%; '
                f'color: {palette.text_primary};">'
                f'<span style="font-size: 14.5px; color: {palette.pos_fg}; font-weight: 600; '
                f'font-style: italic;">{pos}</span>&nbsp;&nbsp;'
                f'<span style="font-weight: 500;">{meaning}</span></p>'
            )
        else:
            blocks.append(
                f'<p style="margin: 0 0 4px 0; font-size: 16.5px; line-height: 138%; '
                f'color: {palette.text_primary}; font-weight: 500;">{html.escape(stripped)}</p>'
            )

    if examples:
        blocks.append(
            '<table width="100%" cellspacing="0" cellpadding="0" style="margin-top: 8px;"><tr>'
            f'<td style="background-color: {palette.example_bg}; border-left: 3px solid {palette.accent_border}; '
            f'padding: 7px 10px;">{"<br/>".join(examples)}</td></tr></table>'
        )
    return f'<div style="font-family: {font_stack};">{"".join(blocks)}</div>'


def format_popup_html(
    output: str, *, tab: str, diff_enabled: bool, source: str, is_word_lookup: bool
) -> str:
    if tab == "write" and diff_enabled and source:
        return render_inline_diff_html(source, output)
    return format_output_html(output, is_word_lookup=is_word_lookup)
