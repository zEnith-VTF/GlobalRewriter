"""Endpoint, model probing and staged credential changes."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PyQt5.QtCore import QSignalBlocker
from PyQt5.QtWidgets import QComboBox, QLineEdit

from global_rewriter.i18n import Message, render, tr
from global_rewriter.llm_client import LLMClient, LLMError, is_loopback_url
from global_rewriter.secrets_store import (
    ENV_VAR_NAME, delete_api_key, get_api_key, mask_api_key, provider_slot_for_url, set_api_key,
    verified_credential_change,
)
from global_rewriter.ui.settings.widgets import Combo, SettingsCard, button, label, row


def needs_http_warning(base_url: str) -> bool:
    return base_url.strip().lower().startswith("http://") and not is_loopback_url(base_url)


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    models: tuple[str, ...]


PROVIDER_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset("DeepSeek", "https://api.deepseek.com/v1", ("deepseek-chat", "deepseek-reasoner")),
    ProviderPreset("OpenAI", "https://api.openai.com/v1", ("gpt-4o-mini", "gpt-4.1-mini", "gpt-4o")),
    ProviderPreset(
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    ),
    ProviderPreset(
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        ("openai/gpt-4o-mini", "anthropic/claude-3.5-haiku", "google/gemini-2.5-flash"),
    ),
    ProviderPreset("ollama", "http://127.0.0.1:11434/v1", ("qwen2.5:7b", "llama3.1:8b")),
    ProviderPreset("custom_provider", "", ()),
)


class ModelPage:
    def build_model(self, page):
        endpoints = SettingsCard("card_model", badge="instant_probe")
        page.addWidget(endpoints)
        self._preset_combo = Combo()
        for preset in PROVIDER_PRESETS:
            self._preset_combo.addItem(preset.name, preset)
        endpoints.field("provider", self._preset_combo)
        initial = self._initial_cfg
        url = initial.base_url.rstrip("/")
        idx = self._preset_index(url)
        self._preset_combo.setCurrentIndex(idx)
        self._base_url_edit = QLineEdit(url)
        endpoints.field("url", self._base_url_edit)
        self._http_warning = label("http_warning", "HttpWarning", wrap=True)
        self._http_warning.setVisible(needs_http_warning(url))
        endpoints.form.addRow(self._http_warning)
        self._model_combo = Combo()
        self._model_combo.setEditable(True)
        self._model_combo.setInsertPolicy(QComboBox.NoInsert)
        self._populate_models(PROVIDER_PRESETS[idx].models, initial.model)
        self._fetch_btn = button("fetch")
        self._fetch_btn.clicked.connect(self._on_fetch_models)
        endpoints.field("model", row(self._model_combo, self._fetch_btn))

        auth = SettingsCard("card_auth")
        page.addWidget(auth)
        self._key_edit = QLineEdit(self.result_local_api_key or "")
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_toggle_btn = button("show")
        self._key_toggle_btn.setCheckable(True)
        self._key_toggle_btn.toggled.connect(self._toggle_key_visibility)
        self._key_clear_btn = button("clear", "DangerBtn")
        self._key_clear_btn.clicked.connect(self._on_clear_key)
        self._pending_clear = False
        self._key_edit.textChanged.connect(self._key_edited)
        auth.field("key_label", row(self._key_edit, self._key_toggle_btn, self._key_clear_btn))
        self._key_status_label = label(name="SubHint", wrap=True)
        auth.form.addRow("", self._key_status_label)
        self._proxy_edit = QLineEdit(initial.proxy)
        auth.field("proxy", self._proxy_edit)
        self._test_btn = button("test")
        self._test_btn.clicked.connect(self._on_test_connection)
        self._status_label = label(name="TestStatus", wrap=True)
        self._status_label.setProperty("kind", "info")
        actions = row(self._test_btn, self._status_label)
        actions.setStretch(1, 1)
        auth.body.addLayout(actions)
        self._probe_revision = 0
        self._fetch_revision = self._test_revision = None
        for field in (self._base_url_edit, self._key_edit, self._proxy_edit):
            field.textChanged.connect(self._probe_inputs_changed)
        self._model_combo.currentTextChanged.connect(self._probe_inputs_changed)
        self._base_url_edit.textChanged.connect(self._on_endpoint_changed)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        self._refresh_key_status()
        self._sig_models_loaded.connect(self._on_models_loaded)
        self._sig_test_done.connect(self._on_test_done)

    def _probe_inputs_changed(self):
        # A slow reply from an earlier endpoint must not overwrite the new draft.
        self._probe_revision += 1
        if self._status_message:
            self._set_status("")

    @staticmethod
    def _preset_index(url):
        return next(
            (i for i, preset in enumerate(PROVIDER_PRESETS) if preset.base_url == url.strip().rstrip("/")),
            len(PROVIDER_PRESETS) - 1,
        )

    def translate_model(self):
        with QSignalBlocker(self._preset_combo):
            for index, preset in enumerate(PROVIDER_PRESETS):
                name = tr(preset.name) if preset.name in ("gemini", "ollama", "custom_provider") else preset.name
                self._preset_combo.setItemText(index, name)

        self._fetch_btn.setToolTip(tr("fetch_tip"))
        self._toggle_key_visibility(self._key_toggle_btn.isChecked())
        self._show_key_status()
        self._proxy_edit.setPlaceholderText(tr("proxy_hint"))
        self._status_label.setText(render(self._status_message))

    def _on_endpoint_changed(self, url: str) -> None:
        # Pending credentials belong only to the endpoint where they were entered.
        self._pending_clear = False
        self._before_clear = ""
        self._key_edit.clear()
        self._key_toggle_btn.setChecked(False)
        self._http_warning.setVisible(needs_http_warning(url))
        with QSignalBlocker(self._preset_combo):
            self._preset_combo.setCurrentIndex(self._preset_index(url))
        self._refresh_key_status()

    def _refresh_key_status(self) -> None:
        url = self._base_url_edit.text()
        self._local = is_loopback_url(url)
        self._key_clear_btn.setEnabled(self._local or bool(provider_slot_for_url(url)))
        key, source = (None, "local") if self._local else get_api_key(url)
        if source == "local":
            self._key_status = Message("key_local")
        elif source == "env":
            self._key_status = Message("key_env", name=ENV_VAR_NAME, mask=mask_api_key(key))
        elif source == "keyring":
            self._key_status = Message("key_store", mask=mask_api_key(key))
        else:
            self._key_status = Message("key_empty")
        self._show_key_status()

    def _show_key_status(self):
        self._key_clear_btn.setText(tr("undo_clear" if self._pending_clear else "clear"))
        hint = "key_optional" if self._local else "key_replace" if self._pending_clear else "key_keep"
        self._key_edit.setPlaceholderText(tr(hint))
        text = tr("pending_clear") if self._pending_clear else render(self._key_status)
        self._key_status_label.setText(text)

    def _key_edited(self, text):
        if self._pending_clear and text.strip():
            self._pending_clear = False
            self._before_clear = ""
            self._show_key_status()

    def _on_clear_key(self):
        self._probe_inputs_changed()
        if self._pending_clear:
            self._pending_clear = False
            self._key_edit.setText(self._before_clear)
            self._before_clear = ""
        else:
            self._before_clear = self._key_edit.text()
            self._pending_clear = True
            self._key_edit.clear()
        self._key_toggle_btn.setChecked(False)
        self._show_key_status()
        self._update_dirty()

    def commit_credential(self):
        if self._local or not self.api_key_changed:
            return
        value = "" if self._pending_clear else self._key_edit.text().strip()
        try:
            with verified_credential_change(self.result_base_url, value):
                if self._pending_clear:
                    delete_api_key(self.result_base_url)
                else:
                    set_api_key(value, self.result_base_url)
        except Exception as exc:
            raise ValueError(Message("key_clear_error" if self._pending_clear else "key_save_error")) from exc

    def _populate_models(self, models: tuple[str, ...] | list[str], selected: str) -> None:
        self._model_combo.clear()
        seen: list[str] = []
        if selected.strip():
            seen.append(selected.strip())
        for m in models:
            if m and m not in seen:
                seen.append(m)
        for m in seen:
            self._model_combo.addItem(m)
        self._model_combo.setCurrentText(selected.strip() or (seen[0] if seen else ""))

    def _set_status(self, message: str, kind: str = "info") -> None:
        self._status_message = message
        self._status_label.setText(render(message))
        self._status_label.setProperty("kind", kind)
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)

    def _on_preset_changed(self, index: int) -> None:
        if index < 0:
            return
        preset: ProviderPreset = self._preset_combo.itemData(index)
        if not preset:
            return
        self._base_url_edit.setText(preset.base_url)
        if preset.models:
            self._populate_models(preset.models, preset.models[0])

    def _toggle_key_visibility(self, checked: bool) -> None:
        self._key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._key_toggle_btn.setText(tr("hide" if checked else "show"))

    def _effective_api_key_for_probe(self) -> str | None:
        if self._pending_clear:
            return None
        typed = self._key_edit.text().strip()
        if self._local:
            return typed or None
        stored, source = get_api_key(self._base_url_edit.text())
        return stored if source == "env" else typed or stored

    def _on_fetch_models(self) -> None:
        base_url = self._base_url_edit.text().strip()
        if not base_url:
            self._set_status(Message("need_url"), "err")
            return
        api_key = self._effective_api_key_for_probe()
        proxy = self._proxy_edit.text().strip()

        self._fetch_btn.setEnabled(False)
        self._fetch_revision = self._probe_revision
        self._set_status(Message("fetching"), "info")

        def _worker() -> None:
            try:
                models = LLMClient.list_models(base_url, api_key, proxy=proxy)
                self._sig_models_loaded.emit(models, "")
            except LLMError as exc:
                self._sig_models_loaded.emit([], exc.user_message)
            except Exception:
                self._sig_models_loaded.emit([], Message("fetch_error"))

        threading.Thread(target=_worker, name="GlobalRewriter-Models", daemon=True).start()

    def _on_models_loaded(self, models: list[str], error_msg: str) -> None:
        self._fetch_btn.setEnabled(True)
        revision, self._fetch_revision = self._fetch_revision, None
        if revision is not None and revision != self._probe_revision:
            return
        if error_msg:
            self._set_status(error_msg, "err")
            return
        if not models:
            self._set_status(Message("no_models"), "info")
            return
        current = self._model_combo.currentText().strip()
        self._populate_models(models, current if current in models else models[0])
        self._set_status(Message("fetched", count=len(models)), "ok")

    def _on_test_connection(self) -> None:
        base_url = self._base_url_edit.text().strip()
        model = self._model_combo.currentText().strip()
        if not base_url or not model:
            self._set_status(Message("need_model"), "err")
            return
        api_key = self._effective_api_key_for_probe()
        proxy = self._proxy_edit.text().strip()

        self._test_btn.setEnabled(False)
        self._test_revision = self._probe_revision
        self._set_status(Message("testing"), "info")

        def _worker() -> None:
            try:
                ok, msg = LLMClient.test_connection(
                    base_url=base_url, model=model, api_key=api_key, proxy=proxy
                )
            except Exception:
                ok, msg = False, Message("test_error")
            self._sig_test_done.emit(ok, msg)

        threading.Thread(target=_worker, name="GlobalRewriter-Ping", daemon=True).start()

    def _on_test_done(self, ok: bool, msg: str) -> None:
        self._test_btn.setEnabled(True)
        revision, self._test_revision = self._test_revision, None
        if revision is not None and revision != self._probe_revision:
            return
        self._set_status(msg, "ok" if ok else "err")
