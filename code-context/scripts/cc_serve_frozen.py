"""Frozen entry point for cc_serve (PyInstaller).

Runs BEFORE any heavy imports so it can point the engine at the bundled,
offline model and keep HuggingFace from touching the network. When frozen,
PyInstaller unpacks datas under sys._MEIPASS; the model lives there under
``models/all-MiniLM-L6-v2``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _bundle_root() -> Path:
    # When frozen, resources are unpacked to _MEIPASS; otherwise use the repo dir.
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def _prepare_env() -> None:
    root = _bundle_root()
    model_dir = root / "models" / "all-MiniLM-L6-v2"
    if model_dir.is_dir():
        # Absolute local path -> SentenceTransformer loads it directly, no HF id.
        os.environ.setdefault("CC_EMBED_MODEL", str(model_dir))
    # Belt-and-suspenders: never hit the network for models/tokenizers.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    # Keep any HF cache writes inside a per-user dir (not the read-only install).
    os.environ.setdefault(
        "HF_HOME", str(Path.home() / ".code-context" / "hf-cache")
    )


def main() -> None:
    _prepare_env()
    from code_context.scripts.serve import main as serve_main

    serve_main()


if __name__ == "__main__":
    main()
