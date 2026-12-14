<div align="center">

# GlobalRewriter

**在 Windows 11 上划词或截屏翻译、双击查词，逐词核对改写后再替换。**

[English](README.md) · [简体中文](README_ZH.md)

[![Latest release](https://img.shields.io/github/v/release/zEnith-VTF/GlobalRewriter?label=Release&color=1262D6)](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest)
[![CI](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml/badge.svg)](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml)
[![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)](#start)
[![Portable EXE 29.101 MB](https://img.shields.io/badge/Portable%20EXE-29.101%20MB-1262D6)](#footprint)
[![Private commit 36.031 MiB](https://img.shields.io/badge/Private%20commit-36.031%20MiB-1262D6)](#footprint)
[![649 tests](https://img.shields.io/badge/Tests-649%20passed-22863A)](#source)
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

Windows 离线识别无需 API Key。需要翻译或改写时，右键托盘图标，打开**设置与切换模型…**，选择下列一种服务。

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

**首次体验**　选中编辑器里的一句话，点击浮动图标。先试**翻译**，再试**写作 → 对比**。在支持的浏览器只读网页中双击一个英文单词即可打开词典卡片。

<a id="ocr"></a>
## v1.3.0 截屏识别翻译（OCR）

按 **Ctrl+Alt+Q** 或从托盘选择**截屏识别翻译**，拖动鼠标框选图片、扫描版 PDF 或游戏中的文字。支持跨越不同 DPI 缩放比例的显示器框选。按 **Esc** 或点右键取消框选。

默认使用 Windows 11 原生 `Windows.Media.Ocr` 离线识别，无需密钥。截图只在内存中处理，不保存图片文件，并自动清理中文字符间的多余空格。**识别完成后会立即查词或翻译。** 即使截图留在本机，识别出的文字仍可能发往你配置的模型。

- **单个英文单词**命中已安装的 ECDICT 离线词库时，直接显示词典卡片。点星标收藏，再从托盘选择**导出单词本**，生成可导入 Anki 的 TSV 文件。
- **整句文字**直接进入**翻译**页签。切换到**写作**即可改写，点**复制原文**可保留识别结果。截图内容只读，无法原位替换。
- **离线语种**取决于本机安装的 Windows OCR 语言包。中文版 Windows 11 通常自带中英文。日语、韩语等可在 Windows 语言设置中添加相应的 OCR 语言包，再到应用内选择识别语言。
- **AI 视觉重识**可让当前接口的视觉模型重新读取框选图片，也支持本机 Ollama 视觉模型。离线识别失败时可点**改用 AI 视觉识别**。设置中的视觉识别引擎和自动回退均需主动启用。保留默认设置时，仅在手动重识时发送图片。
- **游戏截图**请使用**无边框窗口化或窗口模式**。独占全屏 DirectX 画面可能截出黑屏。应用只在普通用户态截取桌面画面，不向游戏进程注入代码。

### 手动检查更新

从托盘或设置页底部点**检查更新**，每次检查只发起一次不带凭据的请求，启动时和后台都不会自动检查。发现新版后，可打开 GitHub 官方发布页，或复制 `scoop update globalrewriter` 自行执行。应用不会自动下载或安装更新。

<p align="center">
  <img src="docs/images/zh/preview_settings.png" alt="设置中的 Windows 离线识别、可选视觉回退、ECDICT 和检查更新按钮" width="700" />
</p>

## 日常使用

- **翻译**可自动判断中英互译方向，也可以指定目标语言或自定义语言。结果流式显示在可调大小的双页签弹窗中。只读选区可复制，替换按钮禁用。
- **写作**默认使用**同语言润色**，保留原文语言。选择**英语**可沿用中译英改写或英文润色，也可选**简体中文**或 `[translation].target_languages` 中的其他语言。写作与翻译分别记住语言选择。可以选择地道、正式、随意、只修语法，也可以输入临时指令后按回车。**对比**逐词标出改动，复制和替换只输出干净文本。
- **词典**在支持的浏览器页面双击单个英文单词时触发，目标语言须为自动或与释义语言一致。*ran* 和 *running* 等词形共用原型 *run* 的缓存释义和收藏状态。点星标即可收藏。旧单词本会在下次变更时升级并保留原始记录。
- 托盘的**导出单词本**支持 Markdown、UTF-8 CSV 或 [Anki TSV](https://docs.ankiweb.net/manual/importing/text-files#file-headers)。在 Anki 2.1.54 或更高版本中导入时，将前五列依次映射到单词、音标、词性、释义和例句字段。文件头已将第六列指定为标签。
- 设置中的**离线词库 (ECDICT)** 支持在词库发布后下载精简高频档或完整词典档，也可导入兼容的 `.sqlite` 或 `.sqlite.gz`。安装位置为 `%LOCALAPPDATA%\GlobalRewriter\dicts\ecdict.sqlite`。本地命中无需密钥。点**AI 详解**会向当前模型请求例句、搭配和辨析。未命中仍走原有缓存和模型流程。参见[词库构建说明](CONTRIBUTING.md#building-optional-ecdict-packs)。
- 托盘**语言 / Language** 和设置页**界面语言**支持即时切换英文、简体中文或跟随系统。中文 Windows 区域默认简体中文，其他区域默认英文。**词典释义语言**可跟随界面或固定为中、英文。切换语言保留已打开的结果，不发起新请求。要获取新语言的释义，请点重新生成。
- 通过**高级配置 (config.toml)** 可调整提示词、服务商、快捷键、划词延迟与应用排除列表。手动编辑后点托盘的**重新加载配置**。客户端支持 OpenAI 兼容的 Chat Completions、模型列表和自动代理刷新。参见[配置模板](config.example.toml)。

| 按键 | 操作 |
| --- | --- |
| `Ctrl+Alt+Q` | 框选屏幕区域，识别文字并翻译或查词 |
| `Ctrl+Alt+E` | 按当前托盘模式原位改写 |
| `Ctrl+Alt+F` / `Ctrl+Alt+G` | 正式英文 / 润色英文 |
| `Ctrl+Alt+Z` | 在原窗口撤销上一次替换 |
| `Ctrl+Enter` / `Esc` | 在弹窗中替换可编辑选区 / 关闭弹窗 |

改写快捷键默认输出英语，独立于写作页签。在 `config.toml` 的 `[hotkeys]` 下设置 `output_language = "same"` 可按原文语言润色，也可用 `"ja"` 等目标语言。保存后从托盘重载配置。改回 `"en"` 即可使用原来的英文提示词。

```toml
[ui]
ui_language = "auto"
dictionary_language = "auto"

[api]
online_pronunciation = true
```

两个语言字段都接受 `auto`、`zh-CN` 或 `en`。请在已有配置段内编辑，避免重复添加。

<a id="privacy"></a>
## 隐私与数据流向

| 触发场景 | 数据与去向 |
| --- | --- |
| 截屏识别翻译 | 框选时在内存中暂存完整桌面画面，选定后保留裁剪图供识别和重试，关闭或取消时释放。Windows OCR 在本机运行。识别文字沿用下方翻译和查词规则。**复制原文**使用普通剪贴板。 |
| 视觉识别 | 手动重识会将框选图片及转录指令发送给配置的模型，该接口可能位于远端。选用视觉引擎后，每次框选都会发送图片。主动开启自动回退后，Windows OCR 失败时会自动发送图片。 |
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

以下为 **v1.3.0** 本地构建的一次实测结果。环境为 Windows 11 x64 `10.0.26300.0`、24 个逻辑处理器、Python 3.11.0、PyInstaller 6.22.3、PowerShell 7.6.11。正式发布包与其他机器的结果可能不同。

| 指标 | 实测结果 |
| --- | --- |
| 单文件 EXE | 29,100,574 字节，换算后约 27.752 MiB 或 29.101 MB |
| [私有工作集](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters_ex2) | 33,869,824 字节（32.301 MiB） |
| [私有提交内存](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.privatememorysize64) | 37,781,504 字节（36.031 MiB） |
| [工作集](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.workingset64)相加 | 79,937,536 字节（76.234 MiB） |
| 按整机归一化的空闲 CPU | 稳定 18 秒后采样 8.0039 秒，观测值 0.008134% |

[测量脚本](scripts/measure_footprint.ps1)在 `build/footprint/` 下使用隔离配置。托盘与钩子已加载，暂停输入处理，不注册快捷键，跳过凭据和开机自启状态查询。期间不执行翻译，Qt 事件循环在 30 秒后正常退出。统计包括单文件启动器和 GUI 子进程。私有工作集只计算驻留的私有内存页。`PrivateMemorySize64` 为私有提交字节，可能包含已换出的内存。`WorkingSet64` 为驻留页面，相加可能重复计算共享页。内存取采样结束时的快照。CPU 为两个进程的 CPU 时间增量之和除以实际采样时长和逻辑处理器数，再乘 100。本次采样的两个进程共计使用 0.015625 秒 CPU 时间，其他运行条件下可能不同。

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

如果正在运行输出目录中的程序，请先从托盘退出该程序再重新打包。在项目根目录用 PowerShell 7.2+ 运行测试、打包并测量。测量期间请保持桌面空闲。v1.3.0 通过 **649 项测试**，包含 Windows 集成测试。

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
