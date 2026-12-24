# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the MCP-Memory server (mcp_memory).

Produces a standalone mcp_memory.exe (one-folder build) that runs with NO
Python on the target machine. Speaks MCP over stdio.
Bundles: fastmcp, mcp, pydantic, pydantic_settings, sqlite_vec, etc.

Build:  ..\code-context\.venv\Scripts\pyinstaller.exe mcp_memory.spec --noconfirm
Output: dist/mcp_memory/mcp_memory.exe (+ its _internal folder)
"""

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

PROJECT_ROOT = Path(os.getcwd())

datas = []
binaries = []
hiddenimports = []

# Collect packages fully
for pkg in (
    "fastmcp",
    "mcp",
    "pydantic",
    "pydantic_core",
    "pydantic_settings",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Pure python modules and local package
hiddenimports += [
    "mcp_memory",
    "mcp_memory.server",
    "mcp_memory.db",
    "mcp_memory.models",
    "mcp_memory.scrubber",
    "mcp_memory.scanner",
    "mcp_memory.config",
]
hiddenimports += collect_submodules("mcp_memory")

excludes = [
    "tkinter",
    "matplotlib",
    "pytest",
    "IPython",
    "notebook",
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
    name="mcp_memory",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,          # stdio MCP server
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
    name="mcp_memory",
)
