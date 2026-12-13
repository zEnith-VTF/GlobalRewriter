# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller single-file (--onefile --noconsole) spec for GlobalRewriter."""

from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

hiddenimports = [
    "keyring.backends.Windows",
    "win32ctypes.core",
    "win32ctypes.core.ctypes",
    "comtypes.stream",
    "comtypes.client",
] + collect_submodules("win32ctypes")

excludes = [
    "tkinter",
    "unittest",
    "pytest",
    "psutil",
    "PIL",  # Only scripts/render_previews.py uses Pillow.
    "PyQt5.QtWebEngine",
    "PyQt5.QtWebEngineWidgets",
    "PyQt5.QtWebEngineCore",
    "PyQt5.QtQml",
    "PyQt5.QtQuick",
    "PyQt5.QtQuickWidgets",
    "PyQt5.QtMultimedia",
    "PyQt5.QtMultimediaWidgets",
    "PyQt5.QtSql",
    "PyQt5.QtNetwork",
    "PyQt5.QtTest",
    "PyQt5.QtDesigner",
    "PyQt5.QtHelp",
    "PyQt5.QtOpenGL",
    "PyQt5.QtPrintSupport",
    "PyQt5.QtXml",
    "PyQt5.QtXmlPatterns",
    "PyQt5.QtSvg",
    "PyQt5.QtBluetooth",
    "PyQt5.QtLocation",
    "PyQt5.QtNfc",
    "PyQt5.QtPositioning",
    "PyQt5.QtSensors",
    "PyQt5.QtSerialPort",
    "PyQt5.QtWebChannel",
    "PyQt5.QtWebSockets",
    "PyQt5.QtDBus",
]

a = Analysis(
    ["src/global_rewriter/main.py"],
    pathex=["src"],
    binaries=[],
    datas=[("config.example.toml", ".")],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Trim large unused Qt5 DLLs/translations if pulled transitively.
_DROP_PREFIXES = (
    "qt5network",
    "qt5qml",
    "qt5quick",
    "qt5web",
    "qt5multimedia",
    "qt5sql",
    "qt5svg",
    "qt5opengl",
    "qt5printsupport",
    "qt5dbus",
    "d3dcompiler_",
    "opengl32sw",
    "libegl",
    "libglesv2",
)
a.binaries = [
    b for b in a.binaries if not b[0].lower().split("\\")[-1].startswith(_DROP_PREFIXES)
]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="GlobalRewriter",
    icon="assets/GlobalRewriter.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
