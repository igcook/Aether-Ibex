# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller --onedir --windowed build spec for IBEX // AETHER RK-2038.
Build on Windows 10/11:
    pyinstaller --clean build_exe.spec
Output:
    dist/IbexPlanner/IbexPlanner.exe
"""

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
)

datas = [
    ("frontend", "frontend"),
    ("assets", "assets"),
]
binaries = []
hiddenimports = [
    "webview",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "sounddevice",
    "dateparser",
    "dateparser.search",
    "onnxruntime",
    "openwakeword",
    "faster_whisper",
    "ctranslate2",
]

# Collect openWakeWord ONNX resources
datas += collect_data_files("openwakeword")

# Collect faster-whisper and ctranslate2 packages + native binaries
for pkg in ("faster_whisper", "ctranslate2"):
    pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_bins
    hiddenimports += pkg_hidden

# Collect ONNX Runtime dynamic libraries
binaries += collect_dynamic_libs("onnxruntime")

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="IbexPlanner",
    icon="assets/icons/ibex.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="IbexPlanner",
)
