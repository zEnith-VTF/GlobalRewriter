<div align="center">

# GlobalRewriter

**在 Windows 11 上划词或截屏翻译、双击查词，逐词核对改写后再替换。**

[English](README.md) · [简体中文](README_ZH.md)

[![Latest release](https://img.shields.io/github/v/release/zEnith-VTF/GlobalRewriter?label=Release&color=1262D6)](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest)
[![CI](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml/badge.svg)](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml)
[![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)](#start)
[![Portable EXE 29.180 MB](https://img.shields.io/badge/Portable%20EXE-29.180%20MB-1262D6)](#footprint)
[![Private commit 40.293 MiB](https://img.shields.io/badge/Private%20commit-40.293%20MiB-1262D6)](#footprint)
[![814 tests](https://img.shields.io/badge/Tests-814%20passed-22863A)](#source)
[![License MIT](https://img.shields.io/badge/License-MIT-22863A)](LICENSE)

<p align="center">
  <img src="docs/images/demo.gif" width="864" alt="双击查词、划词翻译、逐词对比并原位替换的英文界面演示" />
</p>

[快速开始](#start) · [截屏识别翻译](#ocr) · [数据流向](#privacy) · [校验 EXE](#verify) · [实测基准](#footprint)

</div>

<p align="center">
  <img src="docs/images/zh/preview_floating_badge.png" alt="选区旁的浮动图标" width="460" />
</p>

| 流式翻译 | 词典卡片 |
| --- | --- |
| <img src="docs/images/zh/preview_translate.png" alt="流式翻译" width="100%" /> | <img src="docs/images/zh/preview_dictionary.png" alt="词典卡片" width="100%" /> |

<p align="center">
  <img src="docs/images/zh/preview_write_diff.png" alt="写作页签中的逐词对比" width="538" />
</p>

预览使用[真实 Qt 控件渲染](scripts/render_previews.py)，示例文字、连接状态和耗时均为模拟数据。

<a id="start"></a>
## 快速开始

### 安装

**便携版 EXE**　从[同一次发布](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest)下载 `GlobalRewriter.exe` 和 `SHA256SUMS.txt`，[校验文件](#verify)后启动。无需安装 Python。

**Scoop**　已安装 Scoop 的用户可以添加项目自有仓库，再安装仓库中的已发布版本。添加仓库只需一次。

```powershell
scoop bucket add zenith-vtf https://github.com/zEnith-VTF/scoop-bucket
scoop install zenith-vtf/globalrewriter
```

Windows 离线识别无需 API Key。首次启动会弹出非模态欢迎引导窗，一览四大入口与当前快捷键。需要翻译或改写时，右键托盘图标，打开**设置…**，选择下列一种服务。

**测试前先核对服务商。** Windows 凭据管理器为每个官方预设和每个自定义来源（协议、主机、端口）分别保存 Key。留空会保留当前服务商的 Key。旧共享密钥只会迁到首次配置的远程服务商，且仅在对应槽位为空时迁移。**`REWRITER_API_KEY` 会覆盖所有远程服务商的已存密钥。** 本机回环地址不会使用这两种云端凭据。

### 1. DeepSeek、OpenAI 或 Gemini

选择 **DeepSeek**、**OpenAI** 或 **Google Gemini (OpenAI 兼容)**，核对 HTTPS 接口地址，填入对应服务商的 API Key，选择账号有权使用的模型。可以点**拉取列表**，也可以输入模型 ID。点**测试连接**，再点**保存并生效**。服务商可能按使用量收费。

### 2. OpenRouter

选择 **OpenRouter**，核对 `https://openrouter.ai/api/v1`。填入一枚 [OpenRouter Key](https://openrouter.ai/docs/quickstart)，选用可用的 `provider/model`，测试并保存。之后在同一预设下改模型 ID 即可切换，费用和路由取决于所选模型与服务商。

### 3. 本机 Ollama

安装 [Ollama](https://ollama.com/)，在联网时下载[本地模型](https://ollama.com/library/qwen2.5:7b)。下载耗时和硬件要求因模型而异。

```powershell
ollama pull qwen2.5:7b
```

启动 Ollama，选择**本地 Ollama**，核对 `http://127.0.0.1:11434/v1` 和模型 `qwen2.5:7b`。**API Key 留空即可**。拉取列表、测试连接、翻译和写作都不会发送认证头，也不会覆盖云端凭据。本机回环请求直连，不经过代理或重定向。如果其他本地服务要求 Key，手动输入的值仅对本次会话的当前地址生效。关闭**启用在线词典发音**，测试并保存。使用已下载的本地模型和 Windows SAPI 时可完全断网运行，无云端 API 费用。

**首次体验**　选中编辑器里的一句话，点击浮动图标（或**左键单击托盘图标**直接打开**快捷翻译与润色窗**）。先试**翻译**，再试**写作 → 对比差异**。在支持的浏览器只读网页中双击一个英文单词即可打开词典卡片。

<a id="ocr"></a>
## 二段式截屏识别翻译（OCR）

按 **Ctrl+Alt+Q** 或从托盘选择**截屏识别 OCR**，屏幕会出现跟随光标的 1px 全屏十字辅助线，支持跨越不同 DPI 缩放比例的显示器。框选图片、扫描版 PDF 或游戏中的文字后，选区不会立刻关闭，而是进入**微调态**——可拖拽**四角与四边中点共 8 个控制手柄**精确缩放，或拖动选区内部整体平移。任意处点右键或按 **Esc** 可零编码直接取消。

<p align="center">
  <img src="docs/images/zh/preview_screenshot_ocr.png" alt="二段式截屏 OCR 微调态，展示 8 控制手柄、尺寸胶囊与 4 按钮悬浮动作条" width="760" />
</p>

选区下方会自动出现按当前显示器 DPI 缩放的悬浮动作条（贴近屏幕底边时自动翻转至选区上方或内底边），提供三条路径：

- **识别翻译（`Enter` 或选区内双击）** — 默认走 Windows 11 原生 `Windows.Media.Ocr` 离线识别（无需 API Key），自动清理中文字符间多余空格，并在主弹窗默认展开可编辑的**原文**条。单个英文单词命中 ECDICT 离线词库直接展示词典卡片；整句进入**翻译**或可切换到**写作**。
- **复制文字（`C`）** — 默认走纯离线 Windows OCR **零 Token 消耗、不弹翻译窗**，直接将纯文本写入系统剪贴板（保留 `Win+V` 剪贴板历史），并通过托盘轻提示告知字数，同时立刻释放内存 PNG。若离线识别失败（无文字或缺语言包），优雅回退到主弹窗展示错误并保留原截图供**改用 AI 视觉识别**。
- **视觉模型（`V`）** — 直接将当前选区截图发送至所配视觉模型（支持本机 Ollama 视觉模型），识别后在主弹窗展示。
- **离线语种与游戏截图** — 离线语种取决于本机 Windows OCR 语言包（可在 Windows 语言设置中添加日、韩等语种）。游戏请使用**无边框窗口化或窗口模式**（独占全屏 DirectX 可能截出黑屏）。应用仅在普通用户态通过 GDI 截取画面，不向游戏进程注入代码。

### Fluent 五栏设置中心、深浅双主题与检查更新

从托盘或弹窗顶部打开**设置…**，即可统一管理**模型与接口**、**词典与发音**、**截屏识别**、**通用与快捷键**（内置交互式全局快捷键录制器、冲突校验与应用黑名单编辑）以及**关于与诊断**。支持**深色**、**浅色**与**跟随系统**三种外观主题即时热切换，取消时自动还原预览。**检查更新**仅在主动点击时发起一次不带凭据的 GitHub 请求，绝不后台轮询或静默下载。

| 深色模式 — 模型与接口 | 浅色模式 — 通用与快捷键 |
| --- | --- |
| <img src="docs/images/zh/preview_settings.png" alt="深色模式五栏 Fluent 设置中心（模型与接口）" width="100%" /> | <img src="docs/images/zh/preview_light_mode.png" alt="浅色模式五栏 Fluent 设置中心（外观主题、Fluent 复选框与全局快捷键）" width="100%" /> |

## 日常使用

- **托盘左键快捷窗与精简菜单** — 左键单击托盘图标即刻呼出快捷翻译与润色窗，不探测剪贴板或前台窗口；输入或粘贴文本后按 `Ctrl+Enter` 即可查词、翻译或改写。右键托盘菜单精简为 4 个清晰分组，并收拢**划词触发**子菜单，随深浅主题实时换肤。
- **三区主弹窗** — 点击**原文**可展开并原位修改源文本，直接重新翻译或改写（OCR 改字同时保留原截图供视觉重识）；点**固定**可锁定弹窗，忽略外部点击与误触划词。在只读、查词、OCR 与快捷输入视图中自动隐藏**替换原文**并将**复制**升级为主按钮。
- **翻译**可自动判断中英互译方向，也可以指定目标语言或自定义语言。流式输出全程零布局抖动，仅在用户手动拖拽边框/右下角缩放时记忆窗口尺寸。
- **写作**默认使用**同语言润色**，保留原文语言。选择**英语**可沿用中译英改写或英文润色，也可选**简体中文**或 `[translation].target_languages` 中的其他语言。写作与翻译分别记住语言选择。可以选择地道、正式、随意、只修语法，也可以输入临时指令后按回车或点击右侧执行按钮。**对比差异**逐词标出改动，复制和替换只输出干净文本。
- **词典**在支持的浏览器页面双击单个英文单词时触发，目标语言须为自动或与释义语言一致。*ran* 和 *running* 等词形共用原型 *run* 的缓存释义和收藏状态，英文例句与中文译文统一呈现在连续左蓝线引用卡片中。点星标即可收藏。旧单词本会在下次变更时升级并保留原始记录。
- 托盘的**导出收藏生词本**支持 Markdown、UTF-8 CSV 或 [Anki TSV](https://docs.ankiweb.net/manual/importing/text-files#file-headers)。在 Anki 2.1.54 或更高版本中导入时，将前五列依次映射到单词、音标、词性、释义和例句字段。文件头已将第六列指定为标签。
- 设置中的**离线词库 (ECDICT)** 支持在词库发布后下载精简高频档或完整词典档，也可导入兼容的 `.sqlite` 或 `.sqlite.gz`。安装位置为 `%LOCALAPPDATA%\GlobalRewriter\dicts\ecdict.sqlite`。本地命中无需密钥。点**AI 详解**会向当前模型请求例句、搭配和辨析。未命中仍走原有缓存和模型流程。参见[词库构建说明](CONTRIBUTING.md#building-optional-ecdict-packs)。
- **界面语言与外观主题** — 可在托盘或设置中即时切换界面语言（`auto`、`zh-CN`、`en`）以及深色/浅色/跟随系统主题（`auto`、`dark`、`light`），不触发额外模型请求。**词典释义语言**可跟随界面或固定为中、英文。
- **高级配置 (config.toml)** — 全局快捷键与划词黑名单进程现已支持在**设置 → 通用与快捷键**中可视化编辑；更多提示词与延迟项仍可在 `config.toml` 中微调。参见[配置模板](config.example.toml)。

| 按键 | 操作 |
| --- | --- |
| `Ctrl+Alt+Q` | 打开二段式截屏 OCR（`Enter`/双击识别翻译、`C` 纯离线复制文字、`V` 视觉模型、`Esc`/右键取消） |
| `Ctrl+Alt+E` | 按当前托盘模式原位改写 |
| `Ctrl+Alt+F` / `Ctrl+Alt+G` | 正式英文 / 润色英文 |
| `Ctrl+Alt+Z` | 在原窗口撤销上一次替换 |
| `Ctrl+Enter` / `Esc` | 替换可编辑选区（或提交原文编辑） / 关闭弹窗 |

改写快捷键默认输出英语，独立于写作页签。可在**设置 → 通用与快捷键**中直接切换输出语言，或在 `config.toml` 的 `[hotkeys]` 下设置 `output_language = "same"` 按原文语言润色。

```toml
[ui]
ui_language = "auto"
dictionary_language = "auto"
theme = "auto"

[api]
online_pronunciation = true
```

两个语言字段都接受 `auto`、`zh-CN` 或 `en`，`theme` 接受 `auto`、`dark` 或 `light`。请在已有配置段内编辑，避免重复添加。

<a id="privacy"></a>
## 隐私与数据流向

| 触发场景 | 数据与去向 |
| --- | --- |
| 截屏识别翻译 | 二段式框选期间在内存中暂存桌面画面，取消时零 PNG 编码并立即释放。选**复制文字（`C`）**默认纯离线运行 Windows OCR、零网络与零 Token 消耗，直写普通剪贴板并立刻释放内存 PNG；选**识别翻译（`Enter`）**则沿用下方翻译与查词规则。 |
| 视觉识别 | 点击**视觉模型（`V`）**或**改用 AI 视觉识别**会单次将框选图片及转录指令发送给所配模型（可能位于远端）。选用视觉引擎后每次框选均发送图片；开启自动回退后仅在离线失败时发送。 |
| 外观主题（`theme = "auto"`） | 仅在本机只读查询注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme`，不写入注册表，无网络请求。 |
| 检查更新 | 仅在点击时向 `https://api.github.com/repos/zEnith-VTF/GlobalRewriter/releases/latest` 发起一次 GET 请求，带应用版本，不发送凭据、截图或原文。无启动检查或后台轮询。 |
| 划选文本 | Windows UI Automation 在本机读取选区。剪贴板回退会尝试恢复原有多种格式，并为临时写入设置排除历史记录标记。主动点击**复制**会正常写入剪贴板。 |
| 翻译、写作、快捷键改写或双击查词 | 需要生成结果时，选中文本和提示词只发往你配置的 LLM `base_url` 或本机 Ollama。双击查词可自动触发，可从托盘关闭。请同时考虑代理、重定向和下游服务商的数据政策。 |
| 拉取模型或测试连接 | 所选接口会收到模型列表请求或简短的测试提示词，以及适用的凭据。 |
| 点击美式或英式发音 | 在线发音**默认开启**。音频缓存未命中时，单词会发往 `dict.youdao.com`，MP3 缓存在 `%LOCALAPPDATA%\GlobalRewriter\audio_cache`。失败时回退到 Windows SAPI。关闭后发音仅调用本机 SAPI，不发网络请求，也不读写在线音频缓存。 |
| 遥测、埋点与自动联网统计 | **无。** |

在 `%APPDATA%\GlobalRewriter\` 下，`config.toml` 保存设置与提示词，`state.json` 保存界面选择，`dict_cache.json` 按语言缓存单词与释义，`vocabulary.json` 保存收藏。旧版无前缀缓存按中文释义读取。这些文件可能含可直接阅读的私人内容。`logs\rewriter.log` 记录脱敏诊断信息，分享片段前仍需人工检查。

从托盘菜单选择**导出诊断信息…**，可将运行环境版本、部分配置和最近最多 100 行脱敏日志保存为本地文本文件。程序不会自动发送报告。分享前请检查接口域名、模型名称和快捷键等信息。

TOML 中的明文 `api_key` 会被忽略。启动或重新加载时可确认清除，也可以迁入当前远程服务商的空槽位。请另行检查 `config.toml.v1.bak`，并轮换可能已暴露的密钥。**远程 `http://` 接口会明文传输 Key 和选中文本。** 设置页会警告但允许保存。远程服务请使用 HTTPS。`localhost`、`127.0.0.1`、`[::1]` 等本机回环地址不显示该告警。详见 [SECURITY.md](SECURITY.md)。

<a id="verify"></a>
## 未签名程序、SmartScreen 与校验

本项目为开源 PyInstaller 单文件程序，尚未购买商业代码签名证书，EXE 未签名。[Windows SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) 可能提示下载的程序缺少信誉记录。全局低级鼠标钩子 `WH_MOUSE_LL` 用于识别划词手势，`SendInput` 支持复制和粘贴回退。这些行为也可能引发杀软误报。请先核实告警再决定是否运行。

把同一发布版本的 `GlobalRewriter.exe` 与 `SHA256SUMS.txt` 放在一起，在该目录打开 PowerShell。

```powershell
Get-FileHash GlobalRewriter.exe -Algorithm SHA256
$expected = @(Get-Content -LiteralPath .\SHA256SUMS.txt |
    Where-Object { $_ -match '^[0-9a-f]{64}\s+GlobalRewriter\.exe$' })
$actual = (Get-FileHash -LiteralPath .\GlobalRewriter.exe -Algorithm SHA256).Hash
if ($expected.Count -ne 1 -or $actual -ne ($expected[0] -split '\s+')[0]) {
    throw 'Missing or mismatched checksum. Do not run the EXE.'
}
'SHA-256 matches'
```

匹配表示文件与公布的校验值一致，不能单独证明发布者身份。可查看[公开发布构建日志](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/release.yml)和[工作流](.github/workflows/release.yml)，也可[运行源码](#source)。

### 构建来源证明

从 v1.2.0 起，发布工作流会为 `GlobalRewriter.exe` 和 `SHA256SUMS.txt` 生成 [GitHub 制品证明](https://docs.github.com/en/actions/concepts/security/artifact-attestations)。在下载目录中使用 [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) 验证 EXE。

```powershell
gh attestation verify .\GlobalRewriter.exe -R zEnith-VTF/GlobalRewriter
```

带签名的 SLSA 构建来源证明可确认这份 EXE 由本仓库的公开 GitHub Actions 工作流基于哪个源码提交构建。上面的命令会核对仓库。要限定到某个发布版本的提交，请追加 `--source-digest <commit-sha>`，将占位符替换为该提交的完整 Git 哈希。EXE 本身没有商业 Authenticode 代码签名，SmartScreen 仍可能提示风险。

### VirusTotal 公开扫描报告

从 v1.2.0 起，每个 Release 页面都会附上 VirusTotal 查询链接。也可以在 `SHA256SUMS.txt` 中找到 `GlobalRewriter.exe` 对应的 64 个十六进制字符，用它们替换 `https://www.virustotal.com/gui/file/<sha256>` 中的 `<sha256>` 后访问。查询只需哈希。新版本可能尚未收录，扫描未发现威胁也不能保证文件安全。

## 工作流对照

以下依据各项目链接中的公开说明整理。**—** 表示未确认该项完整能力。浏览器扩展与可安装第三方插件的生态分别看待。没有进行跨产品内存跑分。

| 项目 | 平台 | 是否自备 API Key | 截图 OCR | 逐词对比 | 浏览器双击查词 + Anki | 插件 | 技术栈与定位 | 协议 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **GlobalRewriter** | 仅 Windows 11 | 云端需要，本机 Ollama 无需 | Windows 离线识别 + 可选视觉模型 | 有 | 有，TSV 导入 | 无 | PyQt5 + Win32，单文件托盘应用 | MIT |
| [STranslate](https://github.com/STranslate/STranslate) | Windows | 取决于服务，有[本地选项](https://stranslate.zggsong.com/) | 有 | — | 有生词工具，完整组合 — | [有](https://stranslate.zggsong.com/plugins/) | WPF，多服务翻译 | MIT |
| [WritingTools](https://github.com/theJayTea/WritingTools) | Windows、Linux、macOS | 云端需要，本地可选 | — | — | — | — | [Python + PySide6](https://github.com/theJayTea/WritingTools/blob/main/Windows_and_Linux/requirements.txt)，Mac 用 Swift，全局写作 | GPL-3.0 |
| [nextai-translator](https://github.com/nextai-translator/nextai-translator) | Windows、macOS、Linux、浏览器 | 文档中的云端方案需要 | 支持截图翻译 | — | 有生词本，完整组合 — | — | [Tauri + React](https://github.com/nextai-translator/nextai-translator/blob/main/package.json)，桌面与浏览器 | [AGPL-3.0](https://github.com/nextai-translator/nextai-translator/blob/main/LICENSE) |
| [Pot（已归档）](https://github.com/pot-app/pot-desktop) | Windows、macOS、Linux | 取决于服务，支持本地 Ollama | 有 | — | [支持 Anki](https://github.com/pot-app/pot-desktop/blob/master/README_EN.md)，完整组合 — | 有 | Tauri，多引擎翻译 | GPL-3.0 |

<a id="footprint"></a>
## 架构与体积性能实测

PyQt5 构建界面，httpx 流式获取模型响应，keyring 对接 Windows 凭据管理器，comtypes 与 pywin32 连接系统能力。七个锁定版本的 WinRT 包提供原生 OCR 和内存图像解码接口。客户端使用 Win32 输入钩子、UI Automation 和逐显示器 DPI 感知。EXE 不含内嵌浏览器引擎、Pillow 或 ONNX Runtime。

以下为 **v1.4.0** 本地构建的一次实测结果。环境为 Windows 11 x64 `10.0.26300.0`、24 个逻辑处理器、Python 3.11.0、PyInstaller 6.22.3、PowerShell 7.6.11。正式发布包与其他机器的结果可能不同。

| 指标 | 实测结果 |
| --- | --- |
| 单文件 EXE | 29,179,575 字节，换算后约 27.828 MiB 或 29.180 MB |
| [私有工作集](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters_ex2) | 37,679,104 字节（35.934 MiB） |
| [私有提交内存](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.privatememorysize64) | 42,250,240 字节（40.293 MiB） |
| [工作集](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.workingset64)相加 | 82,046,976 字节（78.246 MiB） |
| 按整机归一化的空闲 CPU | 稳定 18 秒后采样 8.0019 秒，观测值 0% |

[测量脚本](scripts/measure_footprint.ps1)在 `build/footprint/` 下使用隔离配置。托盘与钩子已加载，暂停输入处理，不注册快捷键，跳过凭据和开机自启状态查询。期间不执行翻译，Qt 事件循环在 30 秒后正常退出。统计包括单文件启动器和 GUI 子进程。私有工作集只计算驻留的私有内存页。`PrivateMemorySize64` 为私有提交字节，可能包含已换出的内存。`WorkingSet64` 为驻留页面，相加可能重复计算共享页。内存取采样结束时的快照。CPU 为两个进程的 CPU 时间增量之和除以实际采样时长和逻辑处理器数，再乘 100。本次采样的两个进程共计使用 0.0 秒 CPU 时间，其他运行条件下可能不同。

两档可选词库均由 [ECDICT 的 MIT 许可数据](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a) 构建，单独分发。下表为词库版本 `ecdict-v1` 的实测数据。上面的 EXE 大小和空闲基准均未计入词库。

| 词库 | 词条数 | 下载大小（gzip） | 安装大小（SQLite） |
| --- | ---: | ---: | ---: |
| 精简高频档 | 59,137 | 7,054,610 字节 | 13,606,912 字节 |
| 完整词典档 | 770,611 | 39,196,369 字节 | 90,746,880 字节 |

<a id="source"></a>
## 从源码运行、测试与复现

使用 Windows 11、Python 3.11 x64 和 PowerShell 复现锁定的依赖环境。请先检出希望评估的源码版本。

```powershell
git clone https://github.com/zEnith-VTF/GlobalRewriter.git
cd GlobalRewriter
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock --only-binary=:all:
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m global_rewriter
```

如果正在运行输出目录中的程序，请先从托盘退出该程序再重新打包。在项目根目录用 PowerShell 7.2+ 运行测试、打包并测量。测量期间请保持桌面空闲。v1.4.0 通过 **814 项测试**，包含 Windows 集成测试。

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock --only-binary=:all:
.\.venv\Scripts\python.exe -m pytest -v -W error
$env:PYTHONHASHSEED = "0"
$env:SOURCE_DATE_EPOCH = git log -1 --format=%ct
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm GlobalRewriter.spec
.\scripts\measure_footprint.ps1
```

## 参与贡献与许可

[贡献指南](CONTRIBUTING.md) · [更新日志](CHANGELOG.md) · [报告问题或建议功能](https://github.com/zEnith-VTF/GlobalRewriter/issues/new/choose) · [安全政策](SECURITY.md) · [MIT 许可证](LICENSE)
