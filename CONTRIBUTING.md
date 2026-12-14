# Contributing to GlobalRewriter

Thank you for considering contributing to **GlobalRewriter**! This project prioritizes a **lightweight footprint, native Windows 11 ergonomics, minimal dependencies, and strict privacy**.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) in all project spaces. Use the [pull request template](.github/PULL_REQUEST_TEMPLATE.md) to explain your changes and record test results, UI checks and packaging impact.

## Development Setup

- **OS**: Windows 11 (64-bit recommended, Per-Monitor DPI v2)
- **Python**: 3.11+

```powershell
# 1. Create and activate an isolated virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime & development dependencies
pip install -r requirements-dev.txt

# 3. Launch from source
$env:PYTHONPATH = "src"
python -m global_rewriter
```

## Running Tests

Ensure all unit tests pass on Windows before opening a Pull Request:

```powershell
.\.venv\Scripts\pytest -v -W error
```

When adding features or fixing bugs, please include corresponding unit tests under `tests/`. Network tests must use `httpx.MockTransport` so CI runs completely offline without hitting real endpoints.

## Building the Single-File Executable

```powershell
.\.venv\Scripts\pyinstaller --clean --noconfirm GlobalRewriter.spec
```

The portable binary is output to `dist\GlobalRewriter.exe`. Please keep dependencies lean so background RAM stays comfortably below the 80 MB budget.

## Code & Privacy Guidelines

1. **No plaintext secrets**: API keys must only come from `REWRITER_API_KEY` or Windows Credential Manager (`keyring`) — never written to `config.toml` or logs.
2. **Redacted logging**: Logs may only record metadata (mode, latency, character counts, sanitized error codes) — never user selections, model output, or `Authorization` headers.
3. **Consistent Win32 ctypes structs**: Use standard `ctypes.wintypes.POINT` / `ctypes.wintypes.RECT` across all Win32 modules to avoid `ctypes.ArgumentError` on shared `user32` prototypes.
4. **Commit style**: Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`) are encouraged.
