"""Present selections and coordinate streaming, dictionary cards and favorites."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from PyQt5.QtWidgets import QFileDialog

from global_rewriter import APP_NAME
from global_rewriter.config import save_state
from global_rewriter.ecdict_store import OfflineDictEntry
from global_rewriter.i18n import Message, dictionary_language, tr
from global_rewriter.language import AUTO_TARGET_OPTION, is_single_english_word, target_id
from global_rewriter.lemmatizer import LemmaResult, lemmatize_english_word
from global_rewriter.llm_client import LLMError, is_loopback_url
from global_rewriter.prompts import build_translate_prompt, build_write_prompt
from global_rewriter.selection_flow import SelectionContext
from global_rewriter.win32_input import get_cursor_physical_pos

if TYPE_CHECKING:
    from global_rewriter.controller import AppController
    from global_rewriter.ui.popup_window import PopupWindow


@dataclass(frozen=True, slots=True)
class PopupFlow:
    """Keep live request, cancellation and cache state on the GUI controller."""

    pronounce: Callable[..., None]
    cursor_pos: Callable[[], tuple[int, int]] = get_cursor_physical_pos

    def setup(self, app: AppController, window: type[PopupWindow]) -> None:
        app._popup_req_id = 0
        app._stream_cancel_event: threading.Event | None = None
        app._popup_cache: dict[tuple[str, ...], str] = {}
        app._last_popup_had_key_error = False
        app._word_result: LemmaResult | None = None
        app._offline_entry: OfflineDictEntry | None = None
        app._word_language = ""

        app._popup = window(
            target_languages=app._config.translation.target_languages,
            initial_tab=app._state.last_tab,
            initial_target_lang=app._state.last_target_lang,
            initial_tone=app._state.last_write_tone,
            initial_write_lang=app._state.last_write_lang,
            initial_width=app._state.popup_width,
            initial_height=app._state.popup_height,
        )
        app._popup.request_generation.connect(app._on_popup_request_generation)
        app._popup.source_submitted.connect(app._on_source_submitted)
        app._popup.pin_toggled.connect(app._on_pin_toggled)
        app._popup.replace_requested.connect(app._on_popup_replace)
        app._popup.copy_requested.connect(app._on_popup_copy)
        app._popup.configure_key_requested.connect(app._on_open_settings)
        app._popup.open_settings_requested.connect(app._on_open_settings)
        app._popup.pronounce_requested.connect(app._on_pronounce_word)
        app._popup.deep_dive_requested.connect(app._on_deep_dive)
        app._popup.favorite_toggle_requested.connect(app._on_toggle_favorite)
        app._popup.closed_signal.connect(app._on_popup_closed)
        app._popup.size_changed.connect(app._on_popup_size_changed)

    def open_translation(self, app: AppController, ctx: SelectionContext) -> None:
        """Open the translation tab for a double-click without changing the saved tab."""
        app._floating_icon.dismiss()
        app._hooks.icon_visible = False
        app._popup_cache.clear()
        app._last_popup_had_key_error = False
        app._popup.set_active_tab("translate", trigger=False)
        anchor_x = ctx.anchor_left_x if ctx.anchor_left_x is not None else ctx.cursor_phys_x
        anchor_y = ctx.anchor_bottom_y or ctx.cursor_phys_y
        app._popup.open_for_selection(
            source_text=ctx.text,
            is_editable=ctx.is_editable,
            anchor_phys_x=anchor_x,
            anchor_phys_y=anchor_y,
            ocr=ctx.gesture == "ocr",
        )
        app._hooks.popup_visible = True
        app._start_popup_generation(
            tab="translate",
            target_lang=app._popup.current_target_language,
            tone=app._popup.current_write_tone,
            force_refresh=False,
            persist_tab=False,
            prefer_word_lookup=True,
        )

    def open_from_icon(self, app: AppController) -> None:
        app._hooks.icon_visible = False
        ctx = app._active_selection
        if ctx is None:
            return
        app._popup_cache.clear()
        app._last_popup_had_key_error = False
        app._popup.set_active_tab(app._state.last_tab, trigger=False)
        ax, ay = app._floating_icon.anchor_physical_pos
        if ax == 0 and ay == 0:
            ax = ctx.anchor_right_x or ctx.cursor_phys_x
            ay = ctx.anchor_bottom_y or ctx.cursor_phys_y
        app._popup.open_for_selection(
            source_text=ctx.text,
            is_editable=ctx.is_editable,
            anchor_phys_x=ax,
            anchor_phys_y=ay,
        )
        app._hooks.popup_visible = True
        app._start_popup_generation(
            tab=app._popup.active_tab,
            target_lang=app._popup.current_target_language,
            tone=app._popup.current_write_tone,
            force_refresh=False,
        )

    def open_quick_input(self, app: AppController) -> None:
        ctx = app._active_selection
        if app._popup.isVisible() and ctx and ctx.gesture == "quick_input":
            app._popup.focus_source()
            return
        app._ocr_flow.cancel()
        app._selection_flow.dismiss(app, "quick_input")
        self.cancel_stream(app)
        app._popup_cache.clear()
        app._last_popup_had_key_error = False
        app._word_result = app._offline_entry = None
        x, y = self.cursor_pos()
        app._active_selection = SelectionContext("", 0, 0, "", False, x, y, gesture="quick_input")
        app._popup.set_active_tab("translate")
        app._popup.open_for_selection("", False, x, y, quick_input=True)
        app._hooks.popup_visible = True

    def submit_source(self, app: AppController, text: str) -> None:
        ctx = app._active_selection
        if ctx is None or not text.strip() or not app._popup.isVisible():
            return
        original = ctx.original_text
        if ctx.is_editable and original is None:
            original = ctx.text
        app._active_selection = replace(ctx, text=text, original_text=original)
        app._popup_cache.clear()
        app._start_popup_generation(
            app._popup.active_tab, app._popup.current_target_language, app._popup.current_write_tone,
            force_refresh=True, prefer_word_lookup=ctx.gesture != "ocr",
        )

    def outside_click(self, app: AppController) -> None:
        if app._popup.is_pinned or app._tray.is_tray_interaction():
            return
        # Close open popup cleanly on outside click WITHOUT canceling
        # any new drag-selection that started with that outside click!
        if app._popup.isVisible():
            app._popup.close_popup()
        app._hooks.popup_visible = False

    def cancel_stream(self, app: AppController) -> None:
        if app._stream_cancel_event is not None:
            app._stream_cancel_event.set()
            app._stream_cancel_event = None
        app._popup_req_id += 1

    def start_generation(
        self,
        app: AppController,
        tab: str,
        target_lang: str,
        tone: str,
        force_refresh: bool,
        persist_tab: bool = True,
        prefer_word_lookup: bool = False,
    ) -> None:
        ctx = app._active_selection
        if ctx is None or not ctx.text.strip():
            return

        # Persist last used tab and dropdown options
        changed = False
        if persist_tab and app._state.last_tab != tab:
            app._state.last_tab = tab
            changed = True
        if tab == "translate" and app._state.last_target_lang != target_lang:
            app._state.last_target_lang = target_lang
            changed = True
        if tab == "write":
            write_lang = app._popup.current_write_language
            if (app._state.last_write_tone, app._state.last_write_lang) != (tone, write_lang):
                app._state.last_write_tone = tone
                app._state.last_write_lang = write_lang
                changed = True
        if changed:
            save_state(app._state, app._state_path)

        use_word_lookup = prefer_word_lookup or ctx.gesture in ("ocr", "quick_input") or (
            ctx.gesture == "double_click"
            and not ctx.is_editable
            and ctx.process_name in app._config.floating_icon.double_click_translate_processes
        )

        is_dict_card = False
        app._word_result = None
        app._offline_entry = None
        app._popup.set_offline_card(False)
        if tab == "translate":
            definitions = dictionary_language(app._config.ui.dictionary_language)
            if (
                app._config.dictionary.offline_enabled and is_single_english_word(ctx.text)
                and (target_id(target_lang) in (AUTO_TARGET_OPTION, definitions)
                     or (ctx.gesture == "ocr" and prefer_word_lookup))
            ):
                app._offline_entry = app._offline_dict.lookup(ctx.text)
            if entry := app._offline_entry:
                app._cancel_popup_stream()
                app._last_popup_had_key_error = False
                app._word_result = LemmaResult(entry.surface, entry.word, entry.word != entry.surface.lower())
                app._word_language = definitions
                app._popup.set_context_badges(translate_direction=("dictionary", definitions))
                app._popup.set_word_hint(entry.word, entry.surface)
                app._popup.set_favorite_state(app._dict_store.record_surface(entry.word, entry.surface))
                app._popup.set_offline_card(True)
                app._popup.show_cached_result(entry.card_text(definitions), True, Message("dict_hit"))
                return
            system_prompt, src_label, resolved_target = build_translate_prompt(
                ctx.text,
                target_lang,
                app._config.prompts,
                prefer_word_lookup=use_word_lookup,
                dictionary_language=app._config.ui.dictionary_language,
            )
            is_dict_card = src_label == "dictionary"
            app._popup.set_context_badges(translate_direction=(src_label, resolved_target))
            if is_dict_card:
                app._word_language = resolved_target
                word = lemmatize_english_word(ctx.text)
                app._word_result = word
                app._popup.set_word_hint(word.lemma, word.surface)
                app._popup.set_favorite_state(app._dict_store.record_surface(word.lemma, word.surface))
            cache_key = ("dictionary" if is_dict_card else "translate", resolved_target)
            mode_tag = "popup:dictionary" if is_dict_card else "popup:translate"
        else:
            custom_inst = app._popup.current_custom_instruction
            system_prompt, mode_hint = build_write_prompt(
                ctx.text,
                tone,
                app._config.prompts,
                custom_instruction=custom_inst,
                output_language=write_lang,
            )
            app._popup.set_context_badges(write_hint=mode_hint)
            cache_key = ("write", tone, write_lang, custom_inst)
            mode_tag = f"popup:write:{tone}"

        app._cancel_popup_stream()

        if not force_refresh and cache_key in app._popup_cache:
            app._popup.show_cached_result(
                app._popup_cache[cache_key], is_word_lookup=is_dict_card
            )
            return

        # Persistent local dictionary cache: instant 0ms & 0-token lookup for previously queried words!
        if is_dict_card and not force_refresh:
            persisted = app._dict_store.get_cached(word.lemma, resolved_target)
            if not persisted and word.changed:
                persisted = app._dict_store.get_cached(word.surface, resolved_target)
            if persisted:
                app._popup_cache[cache_key] = persisted
                app._popup.show_cached_result(
                    persisted, is_word_lookup=True, status_text=Message("cached")
                )
                return

        self._stream(
            app, system_prompt, word.lemma if is_dict_card else ctx.text, mode_tag, cache_key, is_dict_card
        )

    def deep_dive(self, app: AppController) -> None:
        entry = app._offline_entry
        if not entry or not app._popup.isVisible() or app._popup.active_tab != "translate":
            return
        credentials = app._request_credentials()
        if not credentials[1] and not is_loopback_url(credentials[0]):
            app._popup.show_error(Message("missing_key"), show_key_button=True)
            return
        language = app._word_language
        prompts = app._config.prompts
        prompt = prompts.word_lookup_en if language == "en" else prompts.word_lookup
        prompt += (
            "\nFor this in-depth entry, expand the usual brief format with natural example sentences in context, "
            "common collocations and distinctions from similar words. Keep the requested definition language."
        )
        app._cancel_popup_stream()
        app._offline_entry = None
        app._popup.set_offline_card(False)
        self._stream(app, prompt, entry.word, "popup:dictionary", ("deep_dive", language), True, credentials)

    def _stream(
        self, app: AppController, system_prompt: str, source_text: str, mode_tag: str,
        cache_key: tuple[str, ...], is_dict_card: bool, credentials: tuple[str, str | None] | None = None,
    ) -> None:
        req_id = app._popup_req_id
        cancel_event = threading.Event()
        app._stream_cancel_event = cancel_event
        app._last_popup_had_key_error = False
        app._popup.begin_streaming(is_word_lookup=is_dict_card)

        def _stream_worker() -> None:
            t0 = time.perf_counter()
            try:
                base_url, api_key = credentials or app._request_credentials()
                full_text = app._llm.stream_completion(
                    system_prompt=system_prompt,
                    user_text=source_text,
                    api_key=api_key,
                    expected_base_url=base_url,
                    on_chunk=lambda c: app._sig_stream_chunk.emit(req_id, c),
                    cancel_event=cancel_event,
                    mode_tag=mode_tag,
                )
                elapsed = time.perf_counter() - t0
                app._sig_stream_done.emit(req_id, full_text, elapsed, cache_key)
            except LLMError as exc:
                if exc.code == "cancelled":
                    return
                app._sig_stream_error.emit(req_id, exc.code, exc.user_message)
            except Exception:
                app._sig_stream_error.emit(req_id, "unknown", Message("generate_error"))

        threading.Thread(
            target=_stream_worker, name="GlobalRewriter-Stream", daemon=True
        ).start()

    def stream_chunk(self, app: AppController, req_id: int, chunk: str) -> None:
        if req_id != app._popup_req_id or not app._popup.isVisible():
            return
        app._popup.append_stream_chunk(chunk)

    def stream_done(
        self, app: AppController, req_id: int, full_text: str, elapsed_s: float, cache_key: tuple[str, ...]
    ) -> None:
        if req_id != app._popup_req_id:
            return
        app._popup_cache[cache_key] = full_text
        if cache_key[0] == "dictionary" and app._word_result is not None:
            # A language switch during streaming must not relabel this result.
            app._dict_store.put_cached(app._word_result.lemma, full_text, cache_key[1])
        if app._popup.isVisible():
            app._popup.finish_streaming(full_text, elapsed_s)

    def stream_error(self, app: AppController, req_id: int, code: str, message: str) -> None:
        if req_id != app._popup_req_id or not app._popup.isVisible():
            return
        show_key_btn = code in ("missing_key", "auth")
        app._last_popup_had_key_error = show_key_btn
        app._popup.show_error(message, show_key_button=show_key_btn)

    def copy_text(self, app: AppController, text: str) -> bool:
        try:
            # Explicit user Copy SHOULD appear in Windows Clipboard History (Win+V).
            app._clipboard.write_text(text, exclude_from_history=False)
            return True
        except Exception:
            app._tray.notify(APP_NAME, tr("copy_error"), is_error=True)
            return False

    def close(self, app: AppController) -> None:
        app._hooks.popup_visible = False
        app._cancel_popup_stream()
        if app._active_selection and app._active_selection.gesture == "quick_input":
            app._active_selection = None
            app._popup_cache.clear()

    def resize(self, app: AppController, width: int, height: int) -> None:
        if (width, height) != (app._state.popup_width, app._state.popup_height):
            app._state.popup_width = width
            app._state.popup_height = height
            save_state(app._state, app._state_path)

    def pronounce_word(self, app: AppController, accent: str) -> None:
        ctx = app._active_selection
        if ctx is None:
            return
        self.pronounce(
            app._word_result.lemma if app._word_result else ctx.text.strip(),
            accent=accent,
            proxy=app._config.api.proxy,
            online_enabled=app._config.api.online_pronunciation,
        )

    def toggle_favorite(self, app: AppController, definition_text: str) -> None:
        ctx = app._active_selection
        if ctx is None:
            return
        word = app._word_result or lemmatize_english_word(ctx.text)
        entry = app._offline_entry
        lang = app._word_language or dictionary_language(app._config.ui.dictionary_language)
        if entry:
            if lang == "en" and not entry.definition:
                lang = "zh-CN"
            elif lang == "zh-CN" and not entry.translation:
                lang = "en"
        try:
            starred = app._dict_store.toggle_favorite(
                word.surface, entry.card_text(lang, include_badges=False) if entry else definition_text,
                lemma=word.lemma, lang=lang, source="ecdict" if entry else "ai",
                tags=entry.tags if entry else None, raw_text=definition_text,
            )
        except (OSError, ValueError):
            app._tray.notify(APP_NAME, tr("vocab_save_failed"), is_error=True)
            return
        app._popup.set_favorite_state(starred)
        app._tray.set_vocab_count(app._dict_store.favorite_count())

    def export_vocab(self, app: AppController) -> None:
        if app._dict_store.favorite_count() == 0:
            app._tray.notify(
                APP_NAME,
                tr("vocab_empty"),
                is_error=False,
            )
            return
        file_path, selected_filter = QFileDialog.getSaveFileName(
            None,
            f"{APP_NAME} — {tr('export_title')}",
            Path(tr("vocab_file")).stem,
            tr("filters"),
        )
        if not file_path:
            return
        try:
            if not Path(file_path).suffix:
                suffix = next((s for s in (".tsv", ".csv") if f"*{s}" in selected_filter), ".md")
                file_path += suffix
                if Path(file_path).exists():
                    raise FileExistsError
            count = app._dict_store.export_favorites(Path(file_path))
            app._tray.notify(
                APP_NAME,
                tr("exported", count=count, name=Path(file_path).name),
                is_error=False,
            )
        except Exception:
            app._tray.notify(APP_NAME, tr("export_error"), is_error=True)
