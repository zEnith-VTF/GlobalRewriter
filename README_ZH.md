<div align="center">

# GlobalRewriter

**轻量级 Windows 11 全局划词翻译、双击查词与 AI 写作润色助手**

[English](README.md) · [简体中文](README_ZH.md)

[![Latest Release](https://img.shields.io/github/v/release/zEnith-VTF/GlobalRewriter?label=Release&color=1262D6)](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest)
[![CI](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml/badge.svg)](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml)
[![Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078D4?logo=windows11&logoColor=white)](#快速开始)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#从源码运行)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E.svg)](LICENSE)
[![OpenAI Compatible](https://img.shields.io/badge/API-OpenAI%20Compatible-1262D6)](#模型与接口配置)
[![RAM Budget](https://img.shields.io/badge/Private%20RAM-~34%20MB-4ADE80)](#架构与性能)

*仿 DeepL 哑光深灰质感 · 单文件绿色运行 · 零后台空转 CPU · 兼容 DeepSeek / OpenAI / Gemini / OpenRouter / 本地 Ollama*

</div>

---

## 为什么做 GlobalRewriter？

在 Windows 上同时想要**划词翻译**、**网页双击查单词发音**和**AI 写作改写（带 Diff 对比）**，往往要么得装几百 MB 的 Electron 全家桶，要么切换系统代理/TUN 就频繁断连，或者每次查重词都要白白消耗 Token。

**GlobalRewriter** 完全基于原生 Win32 API + 精简 PyQt5（FreeType 抗锯齿渲染）打造：打包后仅一个 **~26.5 MB 绿色 `.exe`**，常驻系统托盘仅占 **~34 MB 私有内存**、**0% 空闲 CPU**，不污染 `Win+V` 剪贴板历史，也不在任何明文配置或日志中保存你的 API Key 与划词内容。

---

## 界面预览

### 1. 划词即现的深炭灰浮标（浅色 / 深色界面自适应）

> 通过 Windows UI Automation 精准获取选区矩形（在微信、Electron、游戏引擎编辑器等非标准控件中自动回退），浮标贴合在文字右下角 **3dp** 处，上缘与文字底部对齐，点击即开不抢焦点。

<p align="center">
  <img src="docs/images/preview_floating_badge.png" alt="划词浮标位置预览" width="460" />
</p>

### 2. 翻译弹窗 · 网页双击词典卡片（美/英发音 + 本地 0ms 缓存 + 生词收藏）

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/preview_translate.png" alt="翻译模式" width="100%" /><br/>
      <b>流式双向翻译</b>（中↔英自动检测 / 多目标语言切换 / 一键替换或复制）
    </td>
    <td align="center" width="50%">
      <img src="docs/images/preview_dictionary.png" alt="词典模式" width="100%" /><br/>
      <b>网页双击即查词典卡</b>（音标 / 核心释义高亮 / 美英真人发音 / <code>★</code> 收藏导出）
    </td>
  </tr>
</table>

### 3. 写作润色（临时自定义指令 + 词级红绿 Diff 对比）· 图形化模型切换设置

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/preview_write_diff.png" alt="写作润色与 Diff 对比" width="100%" /><br/>
      <b>写作润色 + 临时指令 + 词级 Diff</b>（红删绿增直观对比，复制/替换仍输出纯净文本）
    </td>
    <td align="center" width="50%">
      <img src="docs/images/preview_settings.png" alt="模型与 API 设置" width="100%" /><br/>
      <b>可视化设置与模型切换</b>（主流预设 / 动态拉取 <code>/models</code> / 实时测速 Ping）
    </td>
  </tr>
</table>

---

## 核心特性

- **极简无打扰的划词交互**
  - 原生 Win32 钩子 + Windows UI Automation 优先读取选区文本与精确边界；不支持 UIA 的应用自动回退到多格式剪贴板备份/恢复方案，并显式标记 `ExcludeClipboardContentFromMonitorProcessing`，**绝不污染 Windows `Win+V` 剪贴板历史**。
  - 鼠标划词后在选区右下方弹出 34×34 哑光深炭灰浮标；弹窗已打开时直接划选新段落，自动关闭旧弹窗并跟随新选区。
  - 在 Chrome / Edge / Firefox / Brave / Arc / Vivaldi 等浏览器只读页面中**双击单词**，直接免点击弹出词典卡片（可在托盘随时开关）。
- **DeepL 风格双模式弹窗 + FreeType 高清渲染**
  - **翻译 Tab**：自动检测中↔英方向或手动指定目标语言，SSE 流式输出；只读页面自动禁用「替换」并保留「复制」。
  - **写作 Tab**：支持地道、正式、随意、只修语法 4 种预设语气，并内置**临时自定义指令输入框**（例如输入“更简洁，适合发在英文 PR 评论里”按回车即刻重写）。
  - **词级行内 Diff（`对比`）**：写作模式下可随时开启/关闭红删绿增 Diff 视图，直观看到 AI 改了哪些词；点击「复制」或「替换」依然使用纯净改写文本。
  - Windows 上启用 Qt **FreeType 抗锯齿字体引擎**，消除高分屏与普通屏下的中文/音标锯齿。
- **内置本地词典缓存、美/英发音与生词本**
  - 查过的英文单词自动持久化至本地 `dict_cache.json`，二次查词 **0ms 秒出、0 Token 消耗**。
  - 词典卡片提供 **🔊 美 / 🔊 英** 发音按钮（自动缓存音频并内置离线 Windows SAPI5 兜底）与 **☆ / ★** 收藏开关。
  - 托盘一键**导出单词本**，支持 **Markdown (`.md`)**、**Excel UTF-8 CSV (`.csv`)** 以及 **Anki 制表符卡片 (`.tsv`)**。
- **开箱即用的可视化设置与动态代理自愈**
  - 从弹窗右上角 `⚙` 或托盘菜单打开「模型与 API 设置」，内置 DeepSeek、OpenAI、Google Gemini (OpenAI 兼容)、OpenRouter、本地 Ollama 与自定义预设，支持异步拉取 `/models` 列表与一键 `测试连接` 测速。
  - 自动合并 Windows 注册表系统代理与环境变量（规避 `NO_PROXY` 短路问题），自动保留本地 Ollama 直连，并感知系统代理 / TUN 切换自动重建连接池。
- **全场景极速快捷键（无弹窗原地改写 + 撤销）**
  - 支持全局快捷键原地改写并自动恢复剪贴板，内置中文输入法（IME）组字保护与修饰键释放等待，避免误触发与按键粘连；按 `Ctrl+Alt+Z` 一键撤销回原文。

---

## 快速开始

### 方式一：直接下载绿色单文件（推荐）

1. 前往本仓库的 [Releases](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest) 页面下载 `GlobalRewriter.exe`。
2. 双击运行（无需安装、不依赖 Python 环境），程序将静默驻留在系统托盘。
3. 右键托盘图标 → **「设置与切换模型…」**，选择你的服务商（如 DeepSeek / OpenAI / Ollama），粘贴 API Key 并点击 **「测试连接」→「保存并生效」** 即可开始划词使用！

### 方式二：从源码运行

需要 **Windows 11** 与 **Python 3.11+**：

```powershell
git clone https://github.com/zEnith-VTF/GlobalRewriter.git
cd GlobalRewriter

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:PYTHONPATH = "src"
python -m global_rewriter
```

---

## 默认快捷键

| 快捷键 | 功能 | 说明 |
| :--- | :--- | :--- |
| `Ctrl+Alt+E` | 原地改写（跟随托盘当前模式） | 默认「地道英文」，可在托盘菜单切换 |
| `Ctrl+Alt+F` | 原地改写为正式商务英文 | 固定正式书面语气 |
| `Ctrl+Alt+G` | 原地英文润色 | 修正中式英语与语法错误 |
| `Ctrl+Alt+Z` | 撤销最近一次原地替换 | 自动校验目标窗口一致后还原原文 |
| `Ctrl+Enter` | 弹窗内快速替换原文 | 仅在可编辑文本框中启用 |
| `Esc` | 关闭翻译/写作弹窗 | 点击弹窗外部同样自动关闭 |

> 所有快捷键、触发延迟、进程黑名单、Prompt 模板均可点击设置页左下角 **「高级配置 (config.toml)」** 自由定制（配置位于 `%APPDATA%\GlobalRewriter\config.toml`）。

---

## 模型与接口配置

支持任何兼容 OpenAI Chat Completions (`/v1/chat/completions`) 协议的服务商：

| 服务商预设 | 默认 Base URL | 推荐模型示例 |
| :--- | :--- | :--- |
| **DeepSeek** | `https://api.deepseek.com/v1` | `deepseek-chat`, `deepseek-reasoner` |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini`, `gpt-4.1-mini`, `gpt-4o` |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.5-flash`, `gemini-2.5-pro` |
| **OpenRouter** | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku` |
| **本地 Ollama** | `http://127.0.0.1:11434/v1` | `qwen2.5:7b`, `llama3.1:8b` |
| **自定义** | 任意 OpenAI 兼容网关 | 自由填写或点击「拉取列表」 |

> **环境变量支持**：也可以设置系统环境变量 `REWRITER_API_KEY`，其优先级高于 Windows 凭据管理器。

---

## 隐私与安全设计

- **明文零落盘**：API Key 仅加密保存在 Windows 凭据管理器（Credential Manager）或读取自环境变量 `REWRITER_API_KEY`；即使在 `config.toml` 中误填明文 `api_key` 也会被自动忽略并给出警告。
- **日志严格脱敏**：日志文件（`%APPDATA%\GlobalRewriter\logs\rewriter.log`）仅记录模式、字符长度、耗时与脱敏错误码，**绝不记录任何划词原文、翻译内容或 API Key**。
- **剪贴板零污染**：剪贴板回退读取/粘贴时会完整备份多格式内容（CF_UNICODETEXT / HTML / RTF / DIB 等），写入时添加 Windows 剪贴板历史排除标志，并在操作结束后智能恢复。

---

## 架构与性能

- **极简技术栈**：仅依赖 `PyQt5`、`httpx`、`keyring`、`comtypes`、`pywin32` 五个核心包，无 Electron / Chromium 负担。
- **实测资源占用**：单文件 `GlobalRewriter.exe` 常驻后台 **Private Working Set ~34 MB**（总工作集 < 80 MB），空闲 CPU 占用 **~0.0%**。
- **模块划分**：
  - `src/global_rewriter/win32_input.py` / `uia_helper.py` / `clipboard_win.py` / `win32_dpi.py`：原生 Win32 钩子、热键、UIA 选区探测、多格式剪贴板与 Per-Monitor DPI 坐标换算
  - `src/global_rewriter/llm_client.py` / `prompts.py` / `language.py`：流式 SSE 客户端、动态系统代理合并、自动语种路由与提示词模板
  - `src/global_rewriter/dict_store.py` / `pronunciation.py` / `diff_view.py`：持久化词典缓存、生词本导出、美/英音频播放与词级 Diff 引擎
  - `src/global_rewriter/ui/`：统一品牌矢量图标、浮标、DeepL 风格弹窗、设置弹窗与系统托盘

---

## 测试与本地打包

```powershell
# 安装开发依赖并运行全部 66 项单元测试
pip install -r requirements-dev.txt
pytest -v

# 打包为单文件绿色版 dist\GlobalRewriter.exe
pyinstaller --clean --noconfirm GlobalRewriter.spec
```

---

## 贡献与开源协议

欢迎提交 Issue 与 Pull Request，请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 了解开发与测试约定。

本项目基于 [MIT License](LICENSE) 开源。
