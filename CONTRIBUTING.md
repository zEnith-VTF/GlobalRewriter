# Contributing to GlobalRewriter

Thank you for considering contributing to **GlobalRewriter**! This project prioritizes a **lightweight footprint, native Windows 11 ergonomics, minimal dependencies, and strict privacy**.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) in all project spaces. Use the [pull request template](.github/PULL_REQUEST_TEMPLATE.md) to explain your changes and record test results, UI checks and packaging impact.

## Development Setup

- **OS**: Windows 11 (64-bit recommended, Per-Monitor DPI v2)
- **Python**: 3.11 x64 for the Windows locks and release builds

```powershell
# 1. Create and activate an isolated virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime & development dependencies
python -m pip install --require-hashes -r requirements-dev.lock --only-binary=:all:

# 3. Launch from source
$env:PYTHONPATH = "src"
python -m global_rewriter
```

## Refreshing dependency locks

Keep the five runtime dependencies in `requirements.txt`. Use `requirements.lock` for a runtime-only install. The development lock includes the runtime, test and build tools. Install Pillow only in a separate preview environment as described in `scripts/render_previews.py`.

After changing the input files, regenerate both locks from the project root with Windows x64 Python 3.11. Keep the resolver separate from the packaging environment.

```powershell
python -m venv build/lock-tools
.\build\lock-tools\Scripts\python.exe -m pip install pip==25.3 pip-tools==7.6.2
foreach ($name in "requirements", "requirements-dev") {
    .\build\lock-tools\Scripts\pip-compile.exe --generate-hashes --strip-extras --allow-unsafe --no-emit-index-url --no-emit-trusted-host --no-header --output-file "$name.lock" "$name.txt"
    if ($LASTEXITCODE) { throw "Could not compile $name.lock" }
    python -m pip install --dry-run --ignore-installed --require-hashes -r "$name.lock" --only-binary=:all:
    if ($LASTEXITCODE) { throw "Could not verify $name.lock" }
}
```

Add `--upgrade` to both compilation runs for an intentional dependency update. Review changes to pins and hashes together. Build from a fresh environment. The commands below use a fixed Python hash seed and the commit timestamp for PyInstaller's Windows executable headers. Windows and Python patch versions can still affect the EXE checksum.

## Running Tests

Ensure all unit tests pass on Windows before opening a Pull Request:

```powershell
.\.venv\Scripts\ruff check src tests scripts
.\.venv\Scripts\pytest -v -W error --cov=global_rewriter --cov-report=term-missing --cov-report=xml
```

When adding features or fixing bugs, please include corresponding unit tests under `tests/`. Network tests must use `httpx.MockTransport` so CI runs completely offline without hitting real endpoints.

## Building the Single-File Executable

```powershell
$env:PYTHONHASHSEED = "0"
$env:SOURCE_DATE_EPOCH = git log -1 --format=%ct
.\.venv\Scripts\pyinstaller --clean --noconfirm GlobalRewriter.spec
.\.venv\Scripts\python scripts/smoke_test.py
```

The smoke check inspects `dist\GlobalRewriter.exe` for size and bundled PIL modules. It runs `--smoke-test` in a temporary profile without credentials, startup checks or input hooks, then checks the Qt readiness and shutdown log entries. Please keep dependencies lean so background RAM stays comfortably below the 80 MB budget.

## Building optional ECDICT packs

Use a local copy of [ECDICT's MIT-licensed CSV](https://github.com/skywind3000/ECDICT). Keep the CSV and all generated assets under `build/`. The converter runs offline and preserves the upstream license notice in SQLite metadata.

```powershell
python scripts/build_ecdict_pack.py build/ecdict.csv --out-dir build/ecdict --pack-version 1
```

Standard selects Oxford, Collins, exam and high-frequency entries (BNC or modern rank up to 60,000), capped at 90,000 headwords. Full keeps all distinct lowercase headwords. The counts depend on the source revision. Both index forms from the full CSV. For a separate dictionary release, attach `ecdict-standard.sqlite.gz`, `ecdict-full.sqlite.gz`, `ecdict-packs.json` and `SHA256SUMS` to the `ecdict-v1` release. For a different host, pass its HTTPS asset directory as `--base-url` and point `[dictionary].pack_manifest_url` at the resulting JSON.

## Packaging and code signing

Use the [packaging guide](docs/PACKAGING.md) to regenerate and validate WinGet and Scoop candidates from published assets. Review the [code signing plan](docs/CODE_SIGNING.md) for SignPath prerequisites and the proposed release checks.

## Code & Privacy Guidelines

1. **No plaintext secrets**: API keys must only come from `REWRITER_API_KEY` or Windows Credential Manager (`keyring`) — never written to `config.toml` or logs.
2. **Redacted logging**: Logs may only record metadata (mode, latency, character counts, sanitized error codes) — never user selections, model output, or `Authorization` headers.
3. **Consistent Win32 ctypes structs**: Use standard `ctypes.wintypes.POINT` / `ctypes.wintypes.RECT` across all Win32 modules to avoid `ctypes.ArgumentError` on shared `user32` prototypes.
4. **Commit style**: Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`) are encouraged.
