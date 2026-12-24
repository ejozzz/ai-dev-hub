# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the mcp-log-reader MCP server (mcp_log_reader).

Produces a standalone mcp_log_reader.exe (one-folder build) that runs with NO
Python on the target machine. Speaks MCP over stdio. Bundles: fastmcp, pydantic,
and a vendored rg.exe (ripgrep) so the native-accelerated search works offline
out of the box (the server also has a pure-Python fallback when rg is absent).

Build:  .venv\\Scripts\\pyinstaller.exe mcp_log_reader.spec --noconfirm
Output: dist/mcp_log_reader/mcp_log_reader.exe  (+ its _internal folder)
"""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

PROJECT_ROOT = Path(os.getcwd())

datas = []
binaries = []
hiddenimports = []

# ---- collect packages fully (modules + data + native binaries) ----
for pkg in (
    "fastmcp",
    "mcp",
    "pydantic",
    "pydantic_core",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# pure-python deps that are safe as plain hidden imports
hiddenimports += [
    "_cffi_backend",
    "mcp_log_reader",
]
hiddenimports += collect_submodules("mcp_log_reader")

# ---- bundle the vendored ripgrep binary so search is fast offline ----
# find_ripgrep_path() looks for rg.exe at sys._MEIPASS when frozen; land it there.
# GATE: fail the freeze if the vendored binary is missing rather than silently
# shipping a build that falls back to the slow pure-Python search.
_rg = PROJECT_ROOT / "vendor" / "rg.exe"
if not _rg.is_file():
    raise SystemExit(
        "vendor/rg.exe is missing — copy a ripgrep rg.exe into vendor/ before freezing"
    )
datas += [(str(_rg), ".")]

excludes = [
    "tkinter",
    "matplotlib",
    "pytest",
    "IPython",
    "notebook",
    "pandas",
]

block_cipher = None

a = Analysis(
    ["frozen_entry.py"],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    cipher=block_cipher,
)

# Drop __pycache__/.pyc to keep the bundle lean and avoid Windows MAX_PATH
# problems during NSIS packaging.
def _keep(dest: str) -> bool:
    d = dest.replace("\\", "/").lower()
    if "/__pycache__/" in d or d.endswith(".pyc"):
        return False
    return True


a.datas = TOC([(dest, src, typ) for (dest, src, typ) in a.datas if _keep(dest)])
a.binaries = TOC([(dest, src, typ) for (dest, src, typ) in a.binaries if _keep(dest)])

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="mcp_log_reader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,          # stdio MCP server — must keep a console/stdio channel
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="mcp_log_reader",
)
