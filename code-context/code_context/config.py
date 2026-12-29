"""Configuration model and loader (pydantic settings, loads config.yaml).

See spec §12 and Addendum A (index limits, sync lock).
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


def _default_embed_model() -> str:
    """Model id, or an absolute path to a bundled model when frozen.

    The packaged (PyInstaller) build sets CC_EMBED_MODEL to the absolute path of
    the bundled model directory so the engine loads it offline, with no HF fetch.
    """
    return os.environ.get("CC_EMBED_MODEL") or "sentence-transformers/all-MiniLM-L6-v2"


class EmbedderConfig(BaseModel):
    model: str = Field(default_factory=_default_embed_model)
    device: str = "cpu"
    batch_size: int = 128       # CPU throughput plateaus ~128-256; 128 is a safe default
    normalize: bool = True


class RetrievalConfig(BaseModel):
    top_k: int = 8
    vec_candidates: int = 24
    bm25_candidates: int = 24


class IndexConfig(BaseModel):
    max_file_bytes: int = 1_500_000
    max_error_ratio: float = 0.3


class SyncConfig(BaseModel):
    debounce_seconds: float = 2.0
    watch: bool = True
    lock_timeout_seconds: float = 30.0


class EvalConfig(BaseModel):
    queries_file: str = "eval/queries.yaml"


class Config(BaseModel):
    repo_roots: list[str] = Field(default_factory=lambda: ["."])
    languages: list[str] = Field(default_factory=lambda: [
        "python", "javascript", "typescript", "java", "csharp",
        "go", "rust", "kotlin", "php", "ruby", "c", "cpp", "dart", "sql",
        "view", "doc"])
    ignore: list[str] = Field(default_factory=list)
    embedder: EmbedderConfig = Field(default_factory=EmbedderConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    repomap_budget_tokens: int = 600
    index: IndexConfig = Field(default_factory=IndexConfig)
    sync: SyncConfig = Field(default_factory=SyncConfig)
    eval: EvalConfig = Field(default_factory=EvalConfig)

    # Path of the config file this was loaded from (for resolving relative repo_roots).
    config_path: Path | None = None

    def resolved_repo_roots(self) -> list[Path]:
        base = self.config_path.parent if self.config_path else Path.cwd()
        out: list[Path] = []
        for r in self.repo_roots:
            p = Path(os.path.expanduser(r))
            if not p.is_absolute():
                p = (base / p).resolve()
            out.append(p)
        return out


DEFAULT_CONFIG_NAMES = ("config.yaml", "config.yml")


def find_config(start: Path | None = None) -> Path | None:
    """Walk up from *start* (or CWD) looking for a config.yaml."""
    cur = (start or Path.cwd()).resolve()
    for d in (cur, *cur.parents):
        for name in DEFAULT_CONFIG_NAMES:
            candidate = d / name
            if candidate.is_file():
                return candidate
    return None


def load_config(path: str | Path | None = None) -> Config:
    """Load configuration. If *path* is None, search upward for config.yaml.

    Falls back to defaults if no file is found.
    """
    cfg_path: Path | None
    if path is not None:
        cfg_path = Path(path).resolve()
    else:
        cfg_path = find_config()

    if cfg_path is None or not cfg_path.is_file():
        return Config()

    with open(cfg_path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    cfg = Config(**data)
    cfg.config_path = cfg_path
    return cfg
