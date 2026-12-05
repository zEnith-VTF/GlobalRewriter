# Contributing to GlobalRewriter

感谢你考虑为 **GlobalRewriter** 贡献代码、反馈问题或改进文档！本项目坚持**轻量化、原生 Windows 11 体验、零冗余依赖与强隐私保护**的设计原则。

## 开发环境准备

- **操作系统**：Windows 11（推荐 64 位，支持 Per-Monitor DPI v2）
- **Python**：3.11+

```powershell
# 1. 创建并激活隔离虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装运行与开发依赖
pip install -r requirements-dev.txt

# 3. 从源码运行
$env:PYTHONPATH = "src"
python -m global_rewriter
```

## 运行测试

提交 PR 前，请确保全部单元测试在 Windows 环境下通过：

```powershell
.\.venv\Scripts\pytest -v
```

新增核心模块或修复 Bug 时，请一并补充对应单元测试（参考 `tests/` 目录，网络请求使用 `httpx.MockTransport` 离线模拟，避免在 CI 中触发真实外网调用）。

## 本地打包单文件 EXE

```powershell
.\.venv\Scripts\pyinstaller --clean --noconfirm GlobalRewriter.spec
```

构建产物位于 `dist\GlobalRewriter.exe`。请注意保持依赖精简，避免引入 Electron/WebView 或重型依赖导致内存突破 80 MB 预算。

## 代码与安全规范

1. **绝不落盘明文密钥**：API Key 只能通过环境变量 `REWRITER_API_KEY` 或 Windows 凭据管理器（`keyring`）读取，严禁写入 `config.toml` 或日志。
2. **日志脱敏**：日志只记录元数据（模式、耗时、字符数、脱敏后的错误类型），绝不记录用户选中的原文、模型返回的正文或 `Authorization` 请求头。
3. **Win32 结构体类型统一**：涉及 `user32` 回调与窗口坐标的模块请统一使用标准 `ctypes.wintypes.POINT` / `ctypes.wintypes.RECT`，避免共享 DLL 函数原型产生 `ctypes.ArgumentError`。
4. **提交风格**：建议采用清晰的 Conventional Commits（如 `feat: ...`、`fix: ...`、`docs: ...`、`test: ...`）。
