"""Cache directory management for incident log bundles."""

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Optional

from .models import BundleManifest


def get_default_cache_root() -> Path:
    """Return the default root directory for incident caches."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        root = Path(local_app_data) / "AIIncidentCache"
    else:
        root = Path.home() / ".cache" / "AIIncidentCache"
    root.mkdir(parents=True, exist_ok=True)
    return root


def compute_bundle_id(source_path: Path) -> str:
    """Compute a deterministic hash for a source file or directory."""
    h = hashlib.sha256()
    h.update(str(source_path.resolve()).lower().encode("utf-8"))
    
    # Include mtime of directory or file
    try:
        stat = source_path.stat()
        h.update(str(stat.st_mtime_ns).encode("utf-8"))
    except OSError:
        pass

    return h.hexdigest()[:16]


class IncidentCacheManager:
    """Manages isolated cache directories for ingested log bundles."""

    def __init__(self, cache_root: Optional[Path] = None):
        self.root = cache_root or get_default_cache_root()

    def get_bundle_dir(self, bundle_id: str) -> Path:
        return self.root / bundle_id

    def is_cached(self, bundle_id: str) -> bool:
        bundle_dir = self.get_bundle_dir(bundle_id)
        manifest_file = bundle_dir / "manifest.json"
        return bundle_dir.exists() and manifest_file.exists()

    def save_manifest(self, manifest: BundleManifest) -> Path:
        bundle_dir = self.get_bundle_dir(manifest.bundle_id)
        bundle_dir.mkdir(parents=True, exist_ok=True)
        manifest_file = bundle_dir / "manifest.json"
        with open(manifest_file, "w", encoding="utf-8") as f:
            json.dump(manifest.model_dump(), f, indent=2)
        return manifest_file

    def load_manifest(self, bundle_id: str) -> Optional[BundleManifest]:
        bundle_dir = self.get_bundle_dir(bundle_id)
        manifest_file = bundle_dir / "manifest.json"
        if not manifest_file.exists():
            return None
        with open(manifest_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        return BundleManifest(**data)

    def purge_bundle(self, bundle_id: str) -> bool:
        bundle_dir = self.get_bundle_dir(bundle_id)
        if bundle_dir.exists():
            shutil.rmtree(bundle_dir, ignore_errors=True)
            return True
        return False

    def cleanup_old_bundles(self, max_age_days: int = 7, max_total_gb: float = 20.0):
        """Evict older bundles if age exceeds limit or total size exceeds budget."""
        now = time.time()
        max_age_seconds = max_age_days * 86400

        bundles = []
        total_size = 0

        for item in self.root.iterdir():
            if item.is_dir():
                try:
                    mtime = item.stat().st_mtime
                    size = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                    total_size += size
                    bundles.append((item, mtime, size))
                except OSError:
                    continue

        # Evict by age
        for bundle_dir, mtime, size in bundles:
            if now - mtime > max_age_seconds:
                shutil.rmtree(bundle_dir, ignore_errors=True)
                total_size -= size

        # Evict by size budget (oldest first)
        max_bytes = max_total_gb * (1024**3)
        if total_size > max_bytes:
            bundles.sort(key=lambda x: x[1])  # oldest mtime first
            for bundle_dir, _, size in bundles:
                if total_size <= max_bytes:
                    break
                shutil.rmtree(bundle_dir, ignore_errors=True)
                total_size -= size
