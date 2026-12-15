"""Version information and tools which run independently of the settings draft."""

from PyQt5.QtCore import Qt

from global_rewriter import APP_NAME, __version__
from global_rewriter.i18n import render
from global_rewriter.ui.icons import render_brand_pixmap
from global_rewriter.ui.settings.widgets import SettingsCard, button, label, row


class AboutPage:
    def build_about(self, page):
        version = SettingsCard("card_version", badge="instant")
        icon = label()
        icon.setPixmap(render_brand_pixmap(36))
        self._version_label = label(name="Product")
        self._version_label.setText(f"{APP_NAME} v{__version__}")
        product = row(icon, self._version_label)
        product.addStretch()
        version.body.addLayout(product)
        version.body.addWidget(label("about_desc", "SubHint", wrap=True))
        self._update_btn = button("update_check")
        self._update_btn.clicked.connect(self.check_updates_requested.emit)
        self._update_status = label(name="TestStatus", wrap=True)
        actions = row(self._update_btn, self._update_status)
        actions.setStretch(1, 1)
        version.body.addLayout(actions)
        page.addWidget(version)

        tools = SettingsCard("card_tools", badge="instant")
        self._open_cfg_btn = button("open_advanced")
        self._open_cfg_btn.clicked.connect(self.open_config_file_requested.emit)
        self._reload_btn = button("reload")
        self._reload_btn.clicked.connect(self._reload_settings)
        actions = row(self._open_cfg_btn, self._reload_btn)
        actions.addStretch()
        tools.body.addLayout(actions)
        self._diagnostics_btn = button("export_safe")
        self._diagnostics_btn.clicked.connect(self.export_diagnostics_requested.emit)
        tools.body.addWidget(self._diagnostics_btn, 0, Qt.AlignLeft)
        tools.body.addWidget(label("diagnostics_notice", "SubHint", wrap=True))
        page.addWidget(tools)

    def _reload_settings(self):
        # End the modal draft first. The controller reloads once exec_ has returned.
        if not self._dictionary_panel.busy:
            self.reject()
            self.reload_config_requested.emit()

    def set_update_status(self, message: str = "", *, busy: bool = False, error: bool = False) -> None:
        self._update_btn.setEnabled(not busy)
        self._update_message = message
        self._update_status.setText(render(message))
        self._update_status.setProperty("kind", "info" if busy else "err" if error else "ok")
        self._update_status.style().unpolish(self._update_status)
        self._update_status.style().polish(self._update_status)
