# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the code-context MCP engine (cc_serve).

Produces a standalone cc_serve.exe (one-folder build) that runs with NO Python
on the target machine. Bundles: torch (CPU), sentence-transformers + the
all-MiniLM-L6-v2 model (offline), the 5 tree-sitter grammars, sqlite-vec, and
the db schema/migrations.

Build:  .venv\\Scripts\\pyinstaller.exe cc_serve.spec --noconfirm
Output: dist/cc_serve/cc_serve.exe  (+ its _internal folder)
"""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

PROJECT_ROOT = Path(os.getcwd())
PKG = PROJECT_ROOT / "code_context"

# ---- datas: package data files resolved via Path(__file__).parent at runtime ----
datas = [
    (str(PKG / "db" / "schema.sql"), "code_context/db"),
    (str(PKG / "db" / "migrations"), "code_context/db/migrations"),
]

# bundle the flat, offline embedding model (exported by scripts/export_model.py)
_model_dir = PROJECT_ROOT / "models" / "all-MiniLM-L6-v2"
if _model_dir.is_dir():
    datas.append((str(_model_dir), "models/all-MiniLM-L6-v2"))
else:
    raise SystemExit(
        "Model dir missing: run  .venv\\Scripts\\python.exe scripts\\export_model.py  first."
    )

binaries = []
hiddenimports = []

# ---- collect heavy / native packages fully (modules + data + binaries) ----
for pkg in (
    "torch",
    "sentence_transformers",
    "transformers",
    "tokenizers",
    "safetensors",
    "huggingface_hub",
    "sklearn",
    "scipy",
    "sqlite_vec",
    "tree_sitter",
    "tree_sitter_python",
    "tree_sitter_javascript",
    "tree_sitter_typescript",
    "tree_sitter_java",
    "tree_sitter_c_sharp",
    "tree_sitter_go",
    "tree_sitter_rust",
    "tree_sitter_kotlin",
    "tree_sitter_php",
    "tree_sitter_ruby",
    "tree_sitter_c",
    "tree_sitter_cpp",
    "tree_sitter_dart",
    "fastmcp",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# pure-python deps that are safe as plain hidden imports
hiddenimports += [
    "numpy",
    "networkx",
    "watchdog",
    "watchdog.observers",
    "pathspec",
    "filelock",
    "yaml",
    "pydantic",
    "pydantic_settings",
    "typer",
    "rich",
    "code_context",
]
hiddenimports += collect_submodules("code_context")

# torch is large and drags optional test/backends; trim obvious dead weight.
excludes = [
    "tkinter",
    "matplotlib",
    "pytest",
    "IPython",
    "notebook",
]

block_cipher = None

a = Analysis(
    ["scripts/cc_serve_frozen.py"],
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

# Drop runtime-irrelevant, deeply-nested files that (a) bloat the bundle and
# (b) blow past Windows MAX_PATH during NSIS packaging. torch/include is 38MB of
# C++ headers only needed to COMPILE extensions — never loaded at runtime. Also
# strip bundled tests and __pycache__.
def _keep(dest: str) -> bool:
    d = dest.replace("\\", "/").lower()
    if "/torch/include/" in d or d.endswith("/torch/include"):
        return False
    if "/torch/test/" in d:
        return False
    if "/__pycache__/" in d or d.endswith(".pyc"):
        return False
    if "/torch/utils/model_dump/" in d:  # web assets, unused
        return False
    # vendored third-party LICENSE trees have absurdly deep paths that blow past
    # Windows MAX_PATH during NSIS packaging; they're legal text, unused at runtime.
    if "/licenses/third_party/" in d or "/third_party/" in d and d.endswith((".rst", ".txt", ".md")):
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
    name="cc_serve",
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
    name="cc_serve",
)
