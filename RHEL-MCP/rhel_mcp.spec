# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the RHEL MCP server (rhel_mcp_server).

Produces a standalone rhel_mcp_server.exe (one-folder build) that runs with NO
Python on the target machine. Speaks MCP over stdio. Bundles: mcp, paramiko and
its native deps (bcrypt, nacl, cffi), cryptography, pydantic + pydantic_core.

Build:  .venv\\Scripts\\pyinstaller.exe rhel_mcp.spec --noconfirm
Output: dist/rhel_mcp_server/rhel_mcp_server.exe  (+ its _internal folder)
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
    "cryptography",
    "paramiko",
    "mcp",
    "pydantic",
    "pydantic_core",
    "bcrypt",
    "nacl",
    "cffi",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# pure-python deps that are safe as plain hidden imports
hiddenimports += [
    "dotenv",            # python-dotenv import name
    "_cffi_backend",
    "rhel_mcp",
]
hiddenimports += collect_submodules("rhel_mcp")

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
    name="rhel_mcp_server",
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
    name="rhel_mcp_server",
)
