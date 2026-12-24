# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for UI/UX Design Harness MCP server.

Produces a standalone uiux_design_harness.exe that speaks MCP over stdio.
Bundles: mcp, pydantic, playwright, pillow.
"""

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

PROJECT_ROOT = Path(os.getcwd())

datas = []
binaries = []
hiddenimports = []

for pkg in (
    "mcp",
    "pydantic",
    "pydantic_core",
    "PIL",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += [
    "uiux_design_harness",
    "uiux_design_harness.server",
    "uiux_design_harness.models",
    "uiux_design_harness.aesthetic_engine",
    "uiux_design_harness.token_bridge",
    "uiux_design_harness.templates",
    "uiux_design_harness.renderer",
    "uiux_design_harness.stress_tester",
    "uiux_design_harness.a11y_auditor",
    "uiux_design_harness.vibe_synthesizer",
    "uiux_design_harness.textures",
    "uiux_design_harness.layout_patterns",
    "uiux_design_harness.state_matrix",
    "uiux_design_harness.craft_critic",
    "uiux_design_harness.vision_simulator",
    "uiux_design_harness.dual_theme",
    "uiux_design_harness.auto_repair",
    "uiux_design_harness.component_transpiler",
    "uiux_design_harness.motion_studio",
    "uiux_design_harness.design_book",
]
hiddenimports += collect_submodules("uiux_design_harness")

excludes = [
    "tkinter",
    "matplotlib",
    "pytest",
    "unittest",
]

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
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="uiux_design_harness",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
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
    upx=True,
    upx_exclude=[],
    name="uiux_design_harness",
)
