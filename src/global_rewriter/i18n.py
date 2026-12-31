"""Bilingual copy, effective UI language and Qt notifications."""

from __future__ import annotations

from PyQt5.QtCore import QCoreApplication, QLocale, QObject, pyqtSignal, pyqtSlot


LANGUAGES = ("auto", "zh-CN", "en")

# Each entry contains the Simplified Chinese and English versions together.
_COPY = {
    "system": ("跟随系统", "System default"),
    "theme": ("主题外观", "Appearance"),
    "theme_auto": ("跟随系统", "System default"),
    "theme_dark": ("深色", "Dark"),
    "theme_light": ("浅色", "Light"),
    "follow": ("跟随界面语言", "Match interface"),
    "zh-CN": ("简体中文", "Simplified Chinese"),
    "en": ("英语", "English"),
    "zh-TW": ("繁体中文", "Traditional Chinese"),
    "ja": ("日语", "Japanese"),
    "ko": ("韩语", "Korean"),
    "fr": ("法语", "French"),
    "de": ("德语", "German"),
    "es": ("西班牙语", "Spanish"),
    "pt": ("葡萄牙语", "Portuguese"),
    "it": ("意大利语", "Italian"),
    "ru": ("俄语", "Russian"),
    "auto": ("自动 (中↔英)", "Auto (ZH ↔ EN)"),
    "same": ("同语言润色", "Match source"),
    "output_language": ("输出语言", "Output language"),
    "write_same": ("原文润色", "Same language"),
    "write_target": ("多语改写", "Rewrite"),
    "detected": ("自动检测", "Detected"),
    "zh": ("中文", "Chinese"),
    "language": ("语言 / Language", "Language / 语言"),
    "interface": ("界面语言", "Interface language"),
    "definitions": ("词典释义语言", "Dictionary definitions"),
    "definitions_zh": ("中文释义", "Chinese"),
    "definitions_en": ("英文释义", "English"),
    "mode": ("写作快捷键模式", "Writing shortcut mode"),
    "quick_menu": ("快捷翻译与润色窗", "Quick translation and rewriting"),
    "trigger_menu": ("划词触发", "Selection triggers"),
    "welcome_title": ("欢迎使用 {app}", "Welcome to {app}"),
    "welcome_tray": (
        "已在系统托盘就绪。若未看到图标，点击任务栏右下角的 ^ 展开托盘。",
        "Ready in your system tray. If the icon is hidden, click ^ at the right end of the taskbar.",
    ),
    "welcome_selection": ("划词翻译与查词", "Translate a selection"),
    "welcome_selection_hint": (
        "任意应用划词后点击悬浮图标。\n浏览器中双击英文单词即可查词。",
        "Select text and click the floating icon, or double-click an English word in your browser.",
    ),
    "welcome_quick": ("托盘快捷输入", "Quick input"),
    "welcome_quick_hint": (
        "左键单击托盘图标打开快捷窗。\n输入或粘贴文字即可翻译、润色。",
        "Left-click the tray icon to type or paste text for translation or rewriting.",
    ),
    "welcome_ocr": ("截屏文字识别", "Screenshot OCR"),
    "welcome_ocr_hint": (
        "按 {shortcut} 后框选文字。\n微调选区，按回车识别翻译。",
        "Press {shortcut}, select and adjust an area, then press Enter to translate.",
    ),
    "welcome_ocr_menu": (
        "从托盘菜单选择截屏识别，框选并微调后按回车翻译。",
        "Choose Screenshot OCR in the tray. Adjust the area and press Enter to translate.",
    ),
    "welcome_ocr_off": ("可在设置的“截屏识别”页启用。", "Enable Screenshot OCR in Settings."),
    "welcome_write": ("快捷键原地改写", "Rewrite in place"),
    "welcome_write_hint": (
        "用 {modes} 改写或润色。\n按 {undo} 撤销替换。",
        "Use {modes} to rewrite or polish. Undo with {undo}.",
    ),
    "welcome_try": ("先随便试试", "Try it first"),
    "welcome_configure": ("前往配置模型与词库", "Set up model and dictionary"),
    "mode_idiomatic": ("地道英文", "Natural English"),
    "mode_formal": ("正式英文", "Formal English"),
    "mode_polish": ("润色英文", "Polish English"),
    "tone": ("语气", "Tone"),
    "tone_idiomatic": ("地道", "Natural"),
    "tone_formal": ("正式", "Formal"),
    "tone_casual": ("随意", "Casual"),
    "tone_grammar": ("只修语法", "Grammar only"),
    "tone_polish": ("润色", "Polish"),
    "rewrite": ("中→英改写", "To English"),
    "polish": ("英文润色", "Polish English"),
    "custom": ("自定义改写", "Custom rewrite"),
    "dictionary_zh": ("英汉词典", "EN → ZH"),
    "dictionary_en": ("英英词典", "EN → EN"),
    "float": ("浮动图标", "Floating icon"),
    "alt": ("仅按住 Alt 时显示图标", "Show icon only while holding Alt"),
    "double": ("网页双击自动翻译", "Translate on double-click in browsers"),
    "pause": ("暂停划词", "Pause selection"),
    "resume": ("恢复划词", "Resume selection"),
    "paused": ("已暂停", "Paused"),
    "idle": ("运行中", "Running"),
    "busy": ("改写中", "Rewriting"),
    "settings_menu": ("设置…", "Settings…"),
    "key_menu": ("设置 API Key…", "Set API key…"),
    "export": ("导出单词本…", "Export vocabulary…"),
    "export_count": ("导出收藏生词本 ({count})", "Export vocabulary ({count})"),
    "open_config": ("打开配置文件", "Open configuration file"),
    "reload": ("重新加载配置", "Reload configuration"),
    "export_diagnostics": ("导出诊断信息…", "Export diagnostics…"),
    "diagnostics_filter": ("文本文件 (*.txt)", "Text files (*.txt)"),
    "diagnostics_environment": ("运行环境", "Environment"),
    "diagnostics_config": ("配置摘要", "Configuration summary"),
    "diagnostics_logs": ("日志节选（最近 100 行）", "Recent log (last 100 lines)"),
    "diagnostics_no_logs": ("没有可用日志。", "No log entries available."),
    "diagnostics_review": (
        "分享前请检查接口域名、模型名称和其他诊断信息。",
        "Review the endpoint host, model name and other details before sharing.",
    ),
    "diagnostics_saved": (
        "已保存脱敏诊断信息，请在分享前检查内容。",
        "Redacted diagnostics saved. Review the file before sharing.",
    ),
    "diagnostics_failed": (
        "无法导出诊断信息，请选择可写入的 .txt 文件。",
        "Could not export diagnostics. Choose a writable .txt file.",
    ),
    "uncaught_error": (
        "发生意外错误。请在设置的“关于与诊断”中选择“导出脱敏诊断报告…”，检查后再提交问题。",
        "An unexpected error occurred. In Settings, open About & Diagnostics and select "
        "“Export redacted diagnostics…”. Review the file before reporting.",
    ),
    "startup": ("开机自启", "Start with Windows"),
    "quit": ("退出 GlobalRewriter", "Quit GlobalRewriter"),
    "set_key": ("设置 API Key", "Set API key"),
    "key_env": (
        "环境变量 {name}（{mask}）正在覆盖当前服务商的已存密钥。",
        "{name} ({mask}) overrides the saved key for this provider.",
    ),
    "key_store": ("当前生效：Windows 凭据管理器（{mask}）", "Using Windows Credential Manager ({mask})."),
    "key_empty": ("当前尚未配置 API Key。", "No API key configured."),
    "key_info": (
        "API Key 加密保存在 Windows 凭据管理器中，不会写入配置或日志。",
        "Your API key is encrypted in Windows Credential Manager and kept out of configuration files and logs.",
    ),
    "key_placeholder": ("粘贴你的 API Key…", "Paste your API key…"),
    "show": ("显示", "Show"),
    "hide": ("隐藏", "Hide"),
    "clear": ("清除", "Clear"),
    "clear_saved": ("清除已保存的 Key", "Clear saved key"),
    "save": ("保存", "Save"),
    "cancel": ("取消", "Cancel"),
    "ok": ("确定", "OK"),
    "confirm": ("确认", "Confirm"),
    "info": ("提示", "Information"),
    "warning": ("警告", "Warning"),
    "error": ("错误", "Error"),
    "key_required": ("请输入有效的 API Key。", "Enter a valid API key."),
    "key_save_error": (
        "无法保存 API Key。请检查 Windows 凭据管理器。",
        "Could not save the API key. Check Windows Credential Manager.",
    ),
    "key_clear_error": ("无法清除已保存的 API Key。", "Could not remove the saved API key."),
    "key_missing": ("未配置", "Not configured"),
    "key_blank": ("API Key 不能为空", "The API key cannot be empty."),
    "key_saved": ("API Key 已保存到 Windows 凭据管理器。", "API key saved to Windows Credential Manager."),
    "key_override": (
        "环境变量 REWRITER_API_KEY 当前优先生效。",
        "The REWRITER_API_KEY environment variable takes precedence.",
    ),
    "key_cleared": ("已清除凭据管理器中保存的 API Key。", "API key removed from Windows Credential Manager."),
    "settings": ("模型与接口设置", "Model and API settings"),
    "settings_center": ("设置", "Settings"),
    "page_model": ("模型与接口", "Model & API"),
    "page_dictionary": ("词典与发音", "Dictionary & Audio"),
    "page_ocr": ("截屏识别", "Screenshot OCR"),
    "page_general": ("通用与快捷键", "General & Hotkeys"),
    "page_about": ("关于与诊断", "About & Diagnostics"),
    "unsaved": ("●  有未保存的更改", "●  Unsaved changes"),
    "instant": ("即时操作", "Applies immediately"),
    "instant_probe": ("拉取和测试即时执行", "Fetch and test run immediately"),
    "card_model": ("服务端点与模型", "Endpoint and model"),
    "card_auth": ("认证与网络", "Authentication and network"),
    "pending_clear": ("保存后将清除凭据", "Saving will remove the stored credential."),
    "settings_save_error": (
        "设置未保存。请检查配置与状态文件的写入权限。",
        "Settings were not saved. Check write access to the configuration and state files.",
    ),
    "startup_save_error": (
        "无法更改开机自启，设置未保存。",
        "Could not change startup behavior. Settings were not saved.",
    ),
    "undo_clear": ("撤销清除", "Undo clear"),
    "key_replace": ("输入新 Key 可取消清除", "Enter a key to replace it"),
    "card_dictionary": ("离线词库", "Offline dictionary"),
    "card_audio": ("释义、发音与生词本", "Definitions, audio and vocabulary"),
    "pack_notice": ("词库下载、导入与移除即时生效。", "Downloads, imports and removals take effect immediately."),
    "online_audio": ("启用在线词典发音", "Use online pronunciation"),
    "audio_notice": (
        "开启后将单词发送至有道获取音频。关闭后仅使用本机 Windows SAPI。",
        "Youdao receives the word to provide audio. Turn this off to use only local Windows SAPI.",
    ),
    "vocab_count": ("已收藏 {count:,} 个单词", "{count:,} saved words"),
    "export_vocab_btn": ("导出生词本…", "Export vocabulary…"),
    "card_capture": ("截屏触发", "Screenshot capture"),
    "ocr_shortcut": ("截屏快捷键", "Screenshot shortcut"),
    "card_engine": ("识别引擎与语言", "Recognition engine and language"),
    "card_vision": ("视觉模型与隐私", "Vision model and privacy"),
    "ocr_local_hint": (
        "当前为纯离线识别，无需配置视觉模型。", "Offline recognition is active. No vision model is needed.",
    ),
    "card_appearance": ("外观与语言", "Appearance and language"),
    "card_startup": ("划词与启动", "Selection and startup"),
    "show_floating": ("显示划词悬浮图标", "Show floating icon"),
    "hold_alt": ("仅按住 Alt 时显示图标", "Show only while holding Alt"),
    "browser_double": ("浏览器双击单词自动翻译", "Translate browser double-clicks"),
    "card_hotkeys": ("全局快捷键", "Global shortcuts"),
    "reset_hotkeys": ("恢复默认快捷键", "Reset shortcuts"),
    "hk_idiomatic": ("地道改写", "Natural"),
    "hk_formal": ("正式改写", "Formal"),
    "hk_polish": ("英文润色", "Polish English"),
    "hk_undo": ("撤销替换", "Undo replace"),
    "hk_screenshot_ocr": ("截屏识别", "Screenshot OCR"),
    "shortcut_record": ("按下组合键", "Press keys"),
    "shortcut_retry": ("无效，请重试", "Try again"),
    "shortcut_tip": ("点击录入快捷键，按 Esc 取消录入", "Click to record a shortcut. Press Esc to cancel."),
    "shortcut_clear": ("清空截屏快捷键", "Clear screenshot shortcut"),
    "shortcut_off": ("未设置", "Unassigned"),
    "duplicate_settings": (
        "{first}和{second}均使用 {shortcut}，请修改其中一个。",
        "{first} and {second} both use {shortcut}. Choose a different shortcut.",
    ),
    "card_blacklist": ("进程黑名单", "Excluded processes"),
    "blacklist_hint": (
        "在指定应用或全屏游戏中禁用划词。进程名用逗号或换行分隔。",
        "Disable selection in listed apps or games. Separate process names with commas or new lines.",
    ),
    "card_version": ("版本与更新", "Version and updates"),
    "card_tools": ("配置与诊断工具", "Configuration and diagnostics"),
    "about_desc": (
        "划词翻译、快捷改写和截屏识别，适用于 Windows。",
        "Translate selections, rewrite text and read screenshots on Windows.",
    ),
    "open_advanced": ("打开高级配置 (config.toml)", "Open advanced settings (config.toml)"),
    "export_safe": ("导出脱敏诊断报告…", "Export redacted diagnostics…"),
    "diagnostics_notice": (
        "诊断报告不含 API Key 和原文。重载配置会关闭设置并放弃未保存的更改。",
        "Reports exclude API keys and source text. Reloading closes settings and discards unsaved changes.",
    ),
    "gemini": ("Google Gemini (OpenAI 兼容)", "Google Gemini (OpenAI-compatible)"),
    "ollama": ("本地 Ollama", "Local Ollama"),
    "custom_provider": ("自定义 (OpenAI 兼容)", "Custom (OpenAI-compatible)"),
    "provider": ("服务商预设", "Provider"),
    "url": ("接口地址", "Base URL"),
    "model": ("模型名称", "Model"),
    "fetch": ("拉取列表", "Fetch models"),
    "fetch_tip": ("从当前接口的 /models 端点获取可用模型", "List models from the current /models endpoint"),
    "key_label": ("API Key", "API key"),
    "key_keep": ("留空保留原 Key，输入新 Key 则加密保存", "Leave blank to keep the current key"),
    "key_optional": ("本地 Ollama 可留空", "Optional for local Ollama"),
    "key_local": (
        "本机地址不使用云端凭据。手动输入的 Key 仅在本次会话的当前地址生效。",
        "Local endpoints ignore cloud credentials. A key entered here applies only to this endpoint for this session.",
    ),
    "proxy": ("HTTP 代理", "HTTP proxy"),
    "proxy_hint": ("留空跟随系统代理，或填 http://127.0.0.1:10808", "Blank for system proxy, or http://127.0.0.1:10808"),
    "online": (
        "启用在线词典发音（有道音频，关闭后仅用本机 SAPI）",
        "Use Youdao audio for pronunciation (off uses only local SAPI)",
    ),
    "online_tip": ("在线发音会将单词发送至 dict.youdao.com", "Online pronunciation sends the word to dict.youdao.com"),
    "http_warning": (
        "警告：API Key 和选中文本将通过明文 HTTP 传输。请改用 HTTPS，或仅在本机使用 HTTP 连接 Ollama。",
        "Warning: Your API key and selected text will be sent over unencrypted HTTP. "
        "Use HTTPS or limit HTTP to local Ollama.",
    ),
    "test": ("测试连接", "Test connection"),
    "advanced": ("高级配置 (config.toml)", "Advanced (config.toml)"),
    "apply": ("保存并生效", "Save and apply"),
    "need_url": ("请填写接口地址（Base URL）。", "Enter a base URL."),
    "need_model": ("请填写或选择模型名称。", "Enter or choose a model."),
    "fetching": ("正在拉取可用模型列表…", "Fetching models…"),
    "fetch_error": ("拉取模型列表失败，请检查地址与网络。", "Could not fetch models. Check the URL and network."),
    "no_models": ("接口未返回模型列表，可手动输入模型名。", "No models returned. Enter a model name manually."),
    "fetched": ("已拉取 {count} 个可用模型。", "Available models: {count}."),
    "testing": ("正在测试连接与延迟…", "Testing connection and latency…"),
    "tested": ("连接成功！模型 {model} 可用，耗时 {ms} ms。", "Connected to {model} in {ms} ms."),
    "test_error": ("连接测试失败。请检查接口设置。", "Connection test failed. Check the API settings."),
    "translate": ("翻译", "Translate"),
    "write": ("写作", "Write"),
    "source": ("原文", "Source"),
    "source_ocr": ("OCR 识别原文", "OCR text"),
    "quick_input": ("快捷输入", "Quick input"),
    "source_hint": ("编辑原文，按 Ctrl+Enter 运行", "Edit the source and press Ctrl+Enter to run"),
    "quick_hint": (
        "输入或粘贴要翻译或润色的内容，按 Ctrl+Enter 运行…",
        "Type or paste text to translate or rewrite, then press Ctrl+Enter…",
    ),
    "source_run": ("运行 ↵", "Run ↵"),
    "source_run_tip": ("用当前原文运行 (Ctrl+Enter)", "Run with this source (Ctrl+Enter)"),
    "quick_result": ("翻译或润色结果将显示在这里", "Your translation or rewrite will appear here"),
    "pin": ("置顶固定（点击外部不关闭）", "Pin window (keep open on outside clicks)"),
    "unpin": ("取消固定", "Unpin window"),
    "pinned": ("已固定", "Pinned"),
    "offline_badge": ("离线词典", "Offline"),
    "instruction_run": ("执行改写指令 (Enter)", "Apply instruction (Enter)"),
    "configure_api": ("配置接口", "Configure API"),
    "badge_zh": ("中", "ZH"),
    "badge_en": ("英", "EN"),
    "close": ("关闭 (Esc)", "Close (Esc)"),
    "us": ("美", "US"),
    "uk": ("英", "UK"),
    "us_tip": ("朗读美式发音", "Play US pronunciation"),
    "uk_tip": ("朗读英式发音", "Play UK pronunciation"),
    "star": ("收藏到生词本", "Save to vocabulary"),
    "unstar": ("已收藏（点击取消）", "Remove from vocabulary"),
    "diff": ("对比差异", "Diff"),
    "diff_tip": ("高亮对比原文与改写差异", "Highlight changes to the original text"),
    "instruction": ("临时改写指令，如：精简一半（按回车生效）", "Custom instruction, e.g. shorten by half (Enter)"),
    "copy": ("复制", "Copy"),
    "copied": ("已复制", "Copied"),
    "regen": ("重新生成", "Regenerate"),
    "replace": ("替换原文", "Replace"),
    "replace_tip": ("替换原文 (Ctrl+Enter)", "Replace selection (Ctrl+Enter)"),
    "readonly_tip": ("原窗口为只读区域，请使用复制", "Selection is read-only. Use Copy instead."),
    "readonly": ("只读", "Read-only"),
    "cached": ("本地缓存", "Cached"),
    "dict_offline": ("离线词库 (ECDICT)", "Offline dictionary (ECDICT)"),
    "dict_hit": ("离线词库 · ECDICT · 0ms", "Offline · ECDICT · 0ms"),
    "dict_ai": ("AI 详解", "AI Deep Dive"),
    "dict_ai_tip": (
        "将词头发送到当前模型，获取例句、搭配和近义词辨析。",
        "Send the headword to your model for examples, collocations and related words.",
    ),
    "dict_oxford": ("牛津核心词", "Oxford"),
    "dict_collins": ("柯林斯 {count}★", "Collins {count}★"),
    "dict_frequency": ("高频 #{rank}", "High frequency #{rank}"),
    "dict_standard": ("精简高频档", "Standard"),
    "dict_full": ("完整词典档", "Full"),
    "dict_missing": ("未安装", "Not installed"),
    "dict_installed": ("{tier} · {count:,} 个词条 · {size:.1f} MiB", "{tier} · {count:,} entries · {size:.1f} MiB"),
    "dict_download": ("下载", "Download"),
    "dict_import": ("本地导入", "Import file"),
    "dict_file": ("ECDICT 词库 (*.sqlite *.sqlite.gz)", "ECDICT packs (*.sqlite *.sqlite.gz)"),
    "dict_remove": ("移除", "Remove"),
    "dict_remove_confirm": (
        "移除这台电脑上的离线词库？生词本将保留。", "Remove the offline pack? Saved words will stay.",
    ),
    "dict_progress": ("正在处理 · {size:.1f} MiB", "Processing · {size:.1f} MiB"),
    "dict_percent": ("正在处理 · {percent}%", "Processing · {percent}%"),
    "dict_check": ("正在校验词库…", "Checking pack…"),
    "dict_failed": ("词库操作失败，请检查文件、网络和磁盘空间。", "Check the pack, network and disk space."),
    "dict_unsafe_url": ("词库下载仅允许可信的 HTTPS 地址。", "Use a trusted HTTPS address for the pack."),
    "dict_invalid": ("词库格式或版本无效。", "Invalid dictionary format or version."),
    "dict_hash_error": ("SHA-256 校验失败，未安装词库。", "SHA-256 mismatch. Pack not installed."),
    "config_error": ("配置文件解析失败，已使用默认配置。", "Could not read config.toml. Using the default settings."),
    "schema_newer": (
        "{file} 来自更高版本，已禁止写入。请升级后再修改。",
        "{file} uses a newer format. Updates are disabled until you upgrade the app.",
    ),
    "schema_invalid": (
        "{file} 的 schema_version 无效，已禁止写入。请检查版本号。",
        "{file} has an invalid schema_version. Check the version before making changes.",
    ),
    "migration_error": (
        "无法安全迁移 {file}，已保留原文件。",
        "Could not safely upgrade {file}. The original file was kept.",
    ),
    "credential_migration_failed": (
        "无法完成旧密钥迁移。请在设置中检查当前服务商的密钥。",
        "Could not migrate the previous key. Check this provider’s key in Settings.",
    ),
    "plaintext_question": (
        "config.toml 中有明文 api_key，程序已忽略它。是否清除？操作不会修改旧备份。",
        "GlobalRewriter ignored a plaintext api_key in config.toml. Remove it? Existing backups will stay unchanged.",
    ),
    "plaintext_destination": (
        "仅在确认密钥属于 {origin} 时选择迁入。",
        "Move this key only if it belongs to {origin}.",
    ),
    "plaintext_move": ("迁入凭据管理器并清除明文", "Move to Credential Manager && Remove"),
    "plaintext_only": ("仅清除明文", "Remove Only"),
    "plaintext_remove": ("清除明文（保留现有凭据）", "Remove Plaintext"),
    "plaintext_keep": ("暂不处理", "Keep for Now"),
    "plaintext_removed": (
        "已清除配置中的明文。请检查旧备份，如有必要请到服务商后台轮换密钥。",
        "Plaintext removed from config.toml. Check old backups and rotate the key with your provider if needed.",
    ),
    "plaintext_failed": (
        "未能安全清除明文，已保留原设置。请检查配置和凭据后重新加载。",
        "Could not safely remove the plaintext. Check your settings and credentials, then reload.",
    ),
    "plaintext": (
        "已忽略 config.toml 中的明文 api_key。请使用 REWRITER_API_KEY 或在“设置 → 模型与接口”中配置。",
        "Ignored a plaintext api_key in config.toml. Use REWRITER_API_KEY or open Settings → Model & API.",
    ),
    "hotkey_conflict": ("快捷键冲突", "Shortcut conflict"),
    "started": (
        "已启动。请在“设置 → 模型与接口”中填写 API Key，或配置 REWRITER_API_KEY。",
        "Running. Add an API key in Settings → Model & API or use REWRITER_API_KEY.",
    ),
    "generate_error": ("生成时出现未知异常，请稍后重试。", "Could not generate a result. Try again later."),
    "copy_error": ("复制失败，请重试。", "Could not copy. Try again."),
    "selection_lost": (
        "原窗口选区已失效，未执行替换。请重新划词或使用复制。",
        "The selection changed. Select the text again or use Copy.",
    ),
    "replace_error": ("替换失败，请重试或使用复制。", "Could not replace the text. Try again or use Copy."),
    "no_text": ("未选中文本", "No text selected"),
    "too_long": ("选中文本超过 {limit} 字上限，已跳过。", "Selection exceeds the limit of {limit} characters."),
    "rewrite_failed": ("改写失败", "Rewrite failed"),
    "rewrite_error": ("发生未知错误，原文未改动。", "An error occurred. The original text is unchanged."),
    "replace_failed": ("替换失败", "Replace failed"),
    "paste_error": ("粘贴替换时出错，请重试。", "Could not paste the replacement. Try again."),
    "no_undo": ("没有可撤销的替换记录。", "No replacement to undo."),
    "undo_focus": (
        "请切回原窗口或选中替换后的文字，再按撤销快捷键。",
        "Return to the original window or select the replacement, then press Undo again.",
    ),
    "undo_error": ("撤销失败，请尝试 Ctrl+Z。", "Could not undo. Try Ctrl+Z."),
    "vocab_empty": (
        "单词本目前为空。在网页双击英文单词后点 ☆ 即可收藏。",
        "Your vocabulary is empty. Double-click an English word in a browser and select ☆ to save it.",
    ),
    "vocab_file": ("GlobalRewriter_单词本.md", "GlobalRewriter_Vocabulary.md"),
    "export_title": ("导出单词本", "Export vocabulary"),
    "filters": (
        "Markdown (*.md);;CSV 表格 (*.csv);;Anki 导入文本 (*.tsv)",
        "Markdown (*.md);;CSV spreadsheet (*.csv);;Anki import (*.tsv)",
    ),
    "exported": ("已导出 {count} 个生词到 {name}", "Exported {count} entries to {name}"),
    "export_error": ("导出失败。请检查保存位置。", "Export failed. Check the destination."),
    "save_error": ("保存配置失败。请检查配置文件。", "Could not save settings. Check config.toml."),
    "saved": ("设置已生效，当前模型为 {model}。", "Settings applied. Current model: {model}."),
    "open_error": ("无法打开配置文件。", "Could not open config.toml."),
    "reload_title": ("配置重载提示", "Configuration warnings"),
    "reloaded": ("配置与快捷键已重新加载。", "Configuration and shortcuts reloaded."),
    "vocab": ("生词本", "Vocabulary"),
    "vocab_forms": ("遇到的词形", "Seen forms"),
    "vocab_phonetic": ("音标", "Phonetic"),
    "vocab_pos": ("词性", "Part of speech"),
    "vocab_definition": ("释义", "Definition"),
    "vocab_example": ("例句", "Example"),
    "vocab_tags": ("标签", "Tags"),
    "vocab_export_tip": ("导出 Markdown、CSV 或 Anki 六列 TSV", "Export Markdown, CSV or six-column Anki TSV"),
    "vocab_save_failed": (
        "无法保存生词本，请检查文件版本和写入权限。",
        "Could not save vocabulary. Check the file version and write permissions.",
    ),
    "added": ("收藏时间：{date}", "Saved on {date}"),
    "ocr_windows": ("正在使用 Windows 离线识别…", "Reading text offline with Windows…"),
    "ocr_menu": ("截屏识别 OCR", "Screenshot OCR"),
    "update_menu": ("检查更新", "Check for updates"),
    "update_check": ("检查更新", "Check for updates"),
    "update_checking": ("正在检查更新…", "Checking for updates…"),
    "update_latest": ("已是最新版本（v{version}）", "Up to date (v{version})"),
    "update_available": ("发现新版本", "Update available"),
    "update_published": ("发布于 {date}", "Released on {date}"),
    "update_open": ("打开下载页", "Open Releases"),
    "update_browser": ("在浏览器查看发布页", "Open Releases in browser"),
    "update_scoop": ("复制 Scoop 命令", "Copy Scoop command"),
    "update_later": ("稍后", "Later"),
    "update_empty": ("此版本未提供更新摘要。", "No release notes were provided."),
    "update_network": ("无法连接 GitHub，请检查网络或代理设置。", "Cannot reach GitHub. Check the network or proxy."),
    "update_rate_limited": ("GitHub 暂时限制了请求，请稍后再试。", "GitHub rate limit reached. Try again later."),
    "update_timeout": ("检查更新超时，请稍后再试。", "Update check timed out. Try again later."),
    "update_invalid_response": (
        "无法验证正式版本信息，请前往发布页查看。", "Cannot verify a stable release. Check the releases page.",
    ),
    "update_cancelled": ("已取消检查更新。", "Update check cancelled."),
    "update_open_failed": ("无法打开浏览器。", "Could not open the browser."),
    "ocr_busy": ("识别中", "Recognizing"),
    "ocr_drag": (
        "拖拽框选识别区域 · 右键或 Esc 取消",
        "Drag to select text · Right-click or Esc to cancel",
    ),
    "capture_translate": ("识别翻译", "Translate"),
    "capture_copy_only": ("复制文字", "Copy text"),
    "capture_vision": ("视觉模型", "Vision"),
    "ocr_copied": ("已复制识别文字（{count} 字）", "Copied recognized text ({count} characters)"),
    "ocr_capture_error": ("无法截取选区，请重试。", "Could not capture the selection. Try again."),
    "ocr_copy": ("复制原文", "Copy source"),
    "ocr_retry": ("改用 AI 视觉识别", "Retry with Vision"),
    "ocr_again": ("视觉重识", "Vision OCR"),
    "ocr_share": ("将框选截图发送到所选模型。", "Sends the selected image to your configured model."),
    "ocr_enabled": ("启用截屏识别（OCR）", "Enable screenshot OCR"),
    "ocr_engine": ("识别引擎", "OCR engine"),
    "ocr_local": ("Windows 离线 OCR（本地免密钥）", "Windows OCR (offline, no key)"),
    "ocr_remote": ("视觉大模型 OCR（发送框选截图）", "Vision OCR (send selected image)"),
    "ocr_language": ("离线识别语言", "OCR language"),
    "ocr_auto": ("自动", "Auto"),
    "ocr_model": ("视觉模型", "Vision model"),
    "ocr_placeholder": (
        "留空沿用主模型，或填 gpt-4o-mini / qwen2.5vl", "Use main model or enter gpt-4o-mini / qwen2.5vl",
    ),
    "ocr_privacy": (
        "仅向所选接口发送框选截图。使用本机 Ollama 时，图片留在本机。",
        "Only the selected area goes to this endpoint. With local Ollama it stays on this device.",
    ),
    "ocr_fallback": (
        "离线识别失败时自动发送框选截图给视觉模型",
        "Send the selected image to the vision model if offline OCR fails",
    ),
    "ocr_vision": ("正在使用视觉模型识别…", "Reading text with the vision model…"),
    "ocr_no_language_pack": (
        "Windows 未安装可用的 OCR 语言包。请在语言设置中安装，或选择视觉模型。",
        "Install an OCR pack in Windows language settings or choose a vision model.",
    ),
    "ocr_language_missing": (
        "Windows 缺少 {language} OCR 语言包。请在语言设置中安装，或选择视觉模型。",
        "Install the {language} OCR pack in Windows language settings or choose a vision model.",
    ),
    "ocr_no_text": ("未识别到文字，请重新选择清晰的文字区域。", "No text found. Select a clearer area."),
    "ocr_vision_unsupported": (
        "当前模型不支持图片输入，请更换视觉模型。",
        "This model cannot read images. Choose a model with vision support.",
    ),
    "ocr_vision_disabled": (
        "尚未启用视觉识别，未发送截图。",
        "Vision OCR is disabled. No image was sent.",
    ),
    "ocr_disabled": ("截屏识别已关闭。", "Screenshot OCR is disabled."),
    "ocr_cancelled": ("已取消截屏识别。", "Screenshot OCR cancelled."),
    "ocr_auth": ("视觉模型认证失败，请检查凭据。", "Vision authentication failed. Check your credentials."),
    "ocr_engine_unavailable": ("无法识别此图片，请检查识别引擎和图片。", "Check the OCR engine and image."),
    "auth": (
        "API 认证失败 ({status})，请检查 API Key 或权限。",
        "Authentication failed ({status}). Check your API key and permissions.",
    ),
    "not_found": (
        "API 地址或模型不存在 (404)，请检查接口地址和模型。",
        "Endpoint or model not found (404). Check the base URL and model.",
    ),
    "rate_limit": (
        "API 请求过于频繁或额度不足 (429)，请稍后再试。",
        "Rate limit or quota reached (429). Try again later.",
    ),
    "server_error": ("模型服务端错误 ({status})，请稍后重试。", "Model server error ({status}). Try again later."),
    "api_error": ("API 请求失败 (HTTP {status})。", "API request failed (HTTP {status})."),
    "timeout": ("请求超时，请检查网络或代理设置。", "Request timed out. Check your network and proxy."),
    "proxy_error": ("代理连接失败，请检查代理设置。", "Could not connect to the proxy. Check the proxy settings."),
    "network": ("网络连接失败，无法连接到 API 服务器。", "Network error. Could not connect to the API server."),
    "network_error": ("网络请求异常，请检查网络连接。", "Network request failed. Check your connection."),
    "unknown": ("请求异常：{kind}", "Request failed ({kind})."),
    "missing_key": (
        "尚未配置 API Key。请在“设置 → 模型与接口”中填写，或配置 REWRITER_API_KEY。",
        "No API key configured. Open Settings → Model & API or use REWRITER_API_KEY.",
    ),
    "empty_response": ("模型返回内容为空。", "The model returned an empty response."),
    "cancelled": ("已取消生成。", "Generation cancelled."),
    "clipboard_open": ("无法打开系统剪贴板", "Could not open the clipboard."),
    "clipboard_write": ("写入系统剪贴板失败", "Could not write to the clipboard."),
    "shortcut_empty": ("快捷键不能为空", "A shortcut cannot be empty."),
    "shortcut_invalid": ("无效快捷键：{shortcut}", "Invalid shortcut: {shortcut}"),
    "shortcut_main": ("快捷键必须且只能包含一个主键：{shortcut}", "A shortcut needs exactly one main key: {shortcut}"),
    "shortcut_modifier": (
        "全局快捷键至少需要一个修饰键（Ctrl/Alt/Shift/Win）：{shortcut}",
        "Use at least one modifier (Ctrl/Alt/Shift/Win): {shortcut}",
    ),
    "shortcut_key": ("不支持的按键 {key}（来自 {shortcut}）", "Unsupported key {key} in {shortcut}"),
    "shortcut_config": ("快捷键配置无效 ({action})：{error}", "Invalid shortcut for {action}: {error}"),
    "shortcut_duplicate": (
        "快捷键 {shortcut} 在配置文件中重复分配（{first} 与 {second}）",
        "Shortcut {shortcut} is assigned to both {first} and {second}.",
    ),
    "shortcut_taken": (
        "快捷键 {shortcut} 已被其他程序占用",
        "Shortcut {shortcut} is already in use by another application.",
    ),
    "shortcut_fail": ("快捷键 {shortcut} 注册失败（错误码 {code}）", "Could not register {shortcut} (error {code})."),
}
STRINGS = {
    lang: {key: pair[index] for key, pair in _COPY.items()}
    for index, lang in enumerate(("zh-CN", "en"))
}


def system_language() -> str:
    return QLocale.system().name()


def resolve_language(preference: str = "auto") -> str:
    if preference in ("zh-CN", "en"):
        return preference
    return "zh-CN" if system_language().lower().startswith("zh") else "en"


class _Broadcast(QObject):
    changed = pyqtSignal()
    requested = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.requested.connect(self._apply)

    @pyqtSlot(str)
    def _apply(self, preference: str) -> None:
        if language_events.update(preference):
            self.changed.emit()


class LanguageState:
    """Keep preferences independent of the lifetime of any one QApplication."""

    def __init__(self) -> None:
        self.preference = "auto"
        self.effective = resolve_language()

    def update(self, preference: str) -> bool:
        effective = resolve_language(preference)
        if (preference, effective) == (self.preference, self.effective):
            return False
        self.preference, self.effective = preference, effective
        return True

    @property
    def bus(self) -> _Broadcast:
        app = QCoreApplication.instance()
        if not hasattr(app, "_language_broadcast"):
            bus = _Broadcast()
            bus.moveToThread(app.thread())
            app._language_broadcast = bus
        return app._language_broadcast

    @property
    def changed(self):
        return self.bus.changed


language_events = LanguageState()


def set_language(preference: str) -> None:
    """Queue changes from workers on the GUI thread when Qt is running."""
    preference = preference if preference in LANGUAGES else "auto"
    if QCoreApplication.instance() is None:
        language_events.update(preference)
    else:
        language_events.bus.requested.emit(preference)


def dictionary_language(preference: str = "auto") -> str:
    return preference if preference in ("zh-CN", "en") else language_events.effective


def tr(key: str, /, **kwargs) -> str:
    return STRINGS[language_events.effective][key].format(**kwargs)


class Message(str):
    """String-compatible status that can be rendered again after a locale change."""

    def __new__(cls, key: str, /, **kwargs):
        value = super().__new__(cls, tr(key, **kwargs))
        value.key = key
        value.params = kwargs
        return value

    def render(self) -> str:
        params = {
            key: value.render() if isinstance(value, Message) else value
            for key, value in self.params.items()
        }
        return tr(self.key, **params)


def render(message: str) -> str:
    return message.render() if isinstance(message, Message) else message
