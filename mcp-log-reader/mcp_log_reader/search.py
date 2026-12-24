"""Compiled Ripgrep search engine with fallback for uncompressed incident cache."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from .models import LogMatch


def _bundled_ripgrep() -> Optional[str]:
    """When frozen by PyInstaller, a copy of rg.exe is bundled next to the app.

    PyInstaller one-folder sets ``sys._MEIPASS`` to the bundle root (``_internal``
    on v6), where the spec's ``datas`` land. The vendored ``rg.exe`` is bundled
    there, so an installed build never depends on the user having ripgrep.
    """
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", None)
        if base:
            cand = Path(base) / "rg.exe"
            if cand.is_file():
                return str(cand)
    return None


def find_ripgrep_path() -> Optional[str]:
    """Find rg.exe executable: bundled copy first, then host system."""
    # Bundled with the frozen app (installed build) — authoritative, offline.
    bundled = _bundled_ripgrep()
    if bundled:
        return bundled

    # Check PATH first
    which_rg = shutil.which("rg") or shutil.which("rg.exe")
    if which_rg:
        return which_rg

    # Check common Windows winget / scoop / chocolatey paths
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local_app_data) / "Microsoft" / "WinGet" / "Links" / "rg.exe",
        Path.home() / "scoop" / "shims" / "rg.exe",
        Path("C:/ProgramData/chocolatey/bin/rg.exe"),
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)

    return None


class IncidentSearchEngine:
    """Executes high-performance text and regex searches across the incident cache."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.rg_path = find_ripgrep_path()

    def search(
        self,
        query: str,
        is_regex: bool = False,
        case_sensitive: bool = False,
        context_lines: int = 2,
        limit: int = 200,
    ) -> List[LogMatch]:
        """Search query across all uncompressed log files in cache_dir."""
        if self.rg_path:
            return self._search_ripgrep(
                query, is_regex, case_sensitive, context_lines, limit
            )
        else:
            return self._search_python_fallback(
                query, is_regex, case_sensitive, context_lines, limit
            )

    def _search_ripgrep(
        self,
        query: str,
        is_regex: bool,
        case_sensitive: bool,
        context_lines: int,
        limit: int,
    ) -> List[LogMatch]:
        cmd = [
            self.rg_path,
            "--json",
            "--max-count", str(limit),
            "-C", str(context_lines),
        ]
        if not is_regex:
            cmd.append("--fixed-strings")
        if not case_sensitive:
            cmd.append("--ignore-case")
        
        cmd.extend(["--", query, str(self.cache_dir)])

        matches: List[LogMatch] = []
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            
            # Parse ripgrep JSON output
            current_context_before: List[str] = []
            pending_match: Optional[LogMatch] = None

            for line in proc.stdout.splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    msg_type = obj.get("type")
                    data = obj.get("data", {})
                    
                    if msg_type == "context":
                        text = data.get("lines", {}).get("text", "").rstrip("\r\n")
                        if pending_match is not None:
                            pending_match.context_after.append(text)
                        else:
                            current_context_before.append(text)
                    elif msg_type == "match":
                        if pending_match is not None:
                            matches.append(pending_match)
                            if len(matches) >= limit:
                                break
                            current_context_before = []
                        
                        file_path = data.get("path", {}).get("text", "")
                        try:
                            rel_path = Path(file_path).relative_to(self.cache_dir).as_posix()
                        except ValueError:
                            rel_path = file_path
                        
                        line_num = data.get("line_number", 0)
                        line_text = data.get("lines", {}).get("text", "").rstrip("\r\n")
                        
                        pending_match = LogMatch(
                            file_path=rel_path,
                            line_number=line_num,
                            line_text=line_text[:500],
                            context_before=current_context_before[-context_lines:],
                            context_after=[],
                        )
                        current_context_before = []
                except json.JSONDecodeError:
                    continue

            if pending_match is not None and len(matches) < limit:
                matches.append(pending_match)

        except (subprocess.TimeoutExpired, OSError):
            return self._search_python_fallback(
                query, is_regex, case_sensitive, context_lines, limit
            )

        return matches

    def _search_python_fallback(
        self,
        query: str,
        is_regex: bool,
        case_sensitive: bool,
        context_lines: int,
        limit: int,
    ) -> List[LogMatch]:
        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.compile(query if is_regex else re.escape(query), flags)

        matches: List[LogMatch] = []
        for log_file in self.cache_dir.rglob("*.log"):
            if not log_file.is_file():
                continue
            
            rel_file = log_file.relative_to(self.cache_dir).as_posix()
            try:
                with open(log_file, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()
                
                for idx, line in enumerate(lines):
                    if pattern.search(line):
                        before = [
                            lines[j].rstrip("\r\n")
                            for j in range(max(0, idx - context_lines), idx)
                        ]
                        after = [
                            lines[j].rstrip("\r\n")
                            for j in range(idx + 1, min(len(lines), idx + 1 + context_lines))
                        ]
                        matches.append(
                            LogMatch(
                                file_path=rel_file,
                                line_number=idx + 1,
                                line_text=line.rstrip("\r\n")[:500],
                                context_before=before,
                                context_after=after,
                            )
                        )
                        if len(matches) >= limit:
                            return matches
            except OSError:
                continue

        return matches
