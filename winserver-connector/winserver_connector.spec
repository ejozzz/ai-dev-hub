# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Windows Server Connector MCP server
(winserver_connector_server).

Produces a standalone winserver_connector_server.exe (one-folder build) that runs
with NO Python on the target machine. Speaks MCP over stdio. Bundles: mcp, pywinrm
(import name `winrm`) and its deps (requests, requests-ntlm, xmltodict, ntlm_auth,
six), cryptography, pydantic + pydantic_core.

Build:  .venv\\Scripts\\pyinstaller.exe winserver_connector.spec --noconfirm
Output: dist/winserver_connector_server/winserver_connector_server.exe  (+ _internal)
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
    "winrm",          # pywinrm (import name is `winrm`)
    "requests",
    "requests_ntlm",
    "xmltodict",
    "cryptography",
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
    "dotenv",            # python-dotenv import name
    "_cffi_backend",
    "ntlm_auth",         # requests-ntlm transitive
    "six",               # pywinrm/requests transitive
    "winserver_connector",
]
hiddenimports += collect_submodules("winserver_connector")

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
    name="winserver_connector_server",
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
    name="winserver_connector_server",
)
