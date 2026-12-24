"""Export the embedding model into a flat local directory for bundling.

Loads the configured model from the HF cache (must be downloaded once online)
and re-saves it as plain files under models/<name> so PyInstaller can bundle it
without HuggingFace's symlink/blob cache layout. The frozen binary then loads
the model from this directory with no network access.

Run once (online, or with the model already cached):
    .venv\\Scripts\\python.exe scripts\\export_model.py
"""

from __future__ import annotations

import sys
from pathlib import Path

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
OUT_DIR = Path(__file__).resolve().parent.parent / "models" / "all-MiniLM-L6-v2"


def main() -> int:
    from sentence_transformers import SentenceTransformer

    print(f"Loading {MODEL_NAME} ...")
    model = SentenceTransformer(MODEL_NAME, device="cpu")
    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    print(f"Saving flat copy to {OUT_DIR} ...")
    model.save(str(OUT_DIR))

    # sanity check: reload from the flat dir and encode
    reloaded = SentenceTransformer(str(OUT_DIR), device="cpu")
    v = reloaded.encode(["hello world"])
    print(f"OK — reloaded from flat dir, embedding dim = {len(v[0])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
