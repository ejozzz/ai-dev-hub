"""Parallel recursive ingestion of multi-zip log archives and loose log files."""

import concurrent.futures
import gzip
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

from .cache import IncidentCacheManager, compute_bundle_id
from .models import BundleManifest, FileInfo


def _extract_and_normalize_file(src_path: Path, dest_dir: Path) -> List[Tuple[str, int, int]]:
    """Extract a single file (zip, gz, or plain log) into dest_dir, returning metadata."""
    results: List[Tuple[str, int, int]] = []
    
    if src_path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(src_path, "r") as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    
                    # Normalize target file name
                    member_name = member.filename.replace("\\", "/")
                    target_file = dest_dir / member_name
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    
                    with zf.open(member) as source, open(target_file, "wb") as target:
                        shutil.copyfileobj(source, target)
                    
                    # Check if member itself is .gz or .zip (nested compression)
                    if target_file.suffix.lower() == ".gz" or target_file.name.lower().endswith(".log.gz"):
                        decompressed_path = target_file.with_suffix("")
                        if not decompressed_path.name.lower().endswith(".log"):
                            decompressed_path = decompressed_path.with_suffix(".log")
                        with gzip.open(target_file, "rb") as gz_in, open(decompressed_path, "wb") as gz_out:
                            shutil.copyfileobj(gz_in, gz_out)
                        try:
                            target_file.unlink()
                        except OSError:
                            pass
                        target_file = decompressed_path
                    elif target_file.suffix.lower() == ".zip":
                        # Nested zip: recurse into subfolder
                        sub_dest = target_file.parent / target_file.stem
                        sub_dest.mkdir(parents=True, exist_ok=True)
                        sub_results = _extract_and_normalize_file(target_file, sub_dest)
                        try:
                            target_file.unlink()
                        except OSError:
                            pass
                        results.extend(sub_results)
                        continue

                    # Count lines and size
                    size = target_file.stat().st_size
                    line_count = 0
                    try:
                        with open(target_file, "rb") as count_f:
                            for _ in count_f:
                                line_count += 1
                    except OSError:
                        pass
                    
                    rel_path = target_file.relative_to(dest_dir).as_posix()
                    results.append((rel_path, size, line_count))
        except (zipfile.BadZipFile, OSError) as e:
            # Handle corrupted or unreadable zip
            pass
    elif src_path.suffix.lower() == ".gz" or src_path.name.lower().endswith(".log.gz"):
        target_name = src_path.stem
        if not target_name.lower().endswith(".log"):
            target_name += ".log"
        target_file = dest_dir / target_name
        try:
            with gzip.open(src_path, "rb") as gz_in, open(target_file, "wb") as gz_out:
                shutil.copyfileobj(gz_in, gz_out)
            size = target_file.stat().st_size
            line_count = 0
            with open(target_file, "rb") as count_f:
                for _ in count_f:
                    line_count += 1
            rel_path = target_file.relative_to(dest_dir).as_posix()
            results.append((rel_path, size, line_count))
        except OSError:
            pass
    else:
        # Plain log/txt file
        target_file = dest_dir / src_path.name
        try:
            shutil.copy2(src_path, target_file)
            size = target_file.stat().st_size
            line_count = 0
            with open(target_file, "rb") as count_f:
                for _ in count_f:
                    line_count += 1
            rel_path = target_file.relative_to(dest_dir).as_posix()
            results.append((rel_path, size, line_count))
        except OSError:
            pass

    return results


class BundleIngestor:
    """Ingests loose log files, single zips, or 20+ zips into the incident cache."""

    def __init__(self, cache_mgr: IncidentCacheManager):
        self.cache_mgr = cache_mgr

    def ingest(self, source_path_str: str, force_reindex: bool = False) -> BundleManifest:
        source_path = Path(source_path_str).resolve()
        if not source_path.exists():
            raise FileNotFoundError(f"Source path does not exist: {source_path}")

        bundle_id = compute_bundle_id(source_path)
        
        # Check cache hit
        if not force_reindex and self.cache_mgr.is_cached(bundle_id):
            manifest = self.cache_mgr.load_manifest(bundle_id)
            if manifest:
                return manifest

        bundle_dir = self.cache_mgr.get_bundle_dir(bundle_id)
        if bundle_dir.exists():
            shutil.rmtree(bundle_dir, ignore_errors=True)
        
        logs_dest = bundle_dir / "logs"
        logs_dest.mkdir(parents=True, exist_ok=True)

        # Collect source candidate files
        candidates: List[Path] = []
        if source_path.is_file():
            candidates.append(source_path)
        else:
            for item in source_path.iterdir():
                if item.is_file():
                    name_lower = item.name.lower()
                    if name_lower.endswith((".zip", ".log", ".txt", ".out", ".gz")):
                        candidates.append(item)

        file_infos: List[FileInfo] = []
        nodes_set = set()

        # Parallel extraction
        max_workers = min(len(candidates) or 1, os.cpu_count() or 4)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_file = {
                executor.submit(_extract_and_normalize_file, cand, logs_dest): cand
                for cand in candidates
            }
            for future in concurrent.futures.as_completed(future_to_file):
                cand = future_to_file[future]
                try:
                    extracted_list = future.result()
                    for rel_path, size, lines in extracted_list:
                        # Extract possible node name from folder structure or filename
                        node = rel_path.split("/")[0] if "/" in rel_path else None
                        if node:
                            nodes_set.add(node)
                        file_infos.append(
                            FileInfo(
                                relative_path=rel_path,
                                size_bytes=size,
                                line_count=lines,
                                node=node,
                            )
                        )
                except Exception as e:
                    # Log failure to extract individual item gracefully
                    pass

        total_size = sum(f.size_bytes for f in file_infos)
        manifest = BundleManifest(
            bundle_id=bundle_id,
            source_path=str(source_path),
            cache_path=str(logs_dest),
            created_at=datetime.now(timezone.utc).isoformat(),
            total_files=len(file_infos),
            total_size_bytes=total_size,
            nodes=sorted(list(nodes_set)),
            files=file_infos,
        )

        self.cache_mgr.save_manifest(manifest)
        return manifest
