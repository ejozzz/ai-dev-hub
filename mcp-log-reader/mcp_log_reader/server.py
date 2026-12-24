"""FastMCP Server for high-performance production log and multi-zip analysis."""

import os
from pathlib import Path
from typing import Optional

from fastmcp import FastMCP

from .cache import IncidentCacheManager
from .ingest import BundleIngestor
from .parser import ExceptionTriageScanner
from .search import IncidentSearchEngine
from .seeker import extract_incident_window, get_context_around_line, tail_log_file

# Initialize FastMCP Server
mcp = FastMCP("mcp-log-reader")

cache_mgr = IncidentCacheManager()
ingestor = BundleIngestor(cache_mgr)


def _resolve_bundle(bundle_id: str) -> Path:
    """Helper to ensure a bundle is ingested and return its uncompressed logs path."""
    manifest = cache_mgr.load_manifest(bundle_id)
    if not manifest:
        raise ValueError(
            f"Bundle '{bundle_id}' not found or not yet ingested. "
            "Please call open_incident_bundle(path) first."
        )
    return Path(manifest.cache_path)


@mcp.tool()
def open_incident_bundle(path: str, force_reindex: bool = False) -> str:
    """Open and ingest an incident folder containing ~24 zips or loose log files into the high-speed cache.

    Args:
        path: Absolute path to a directory containing .zip/.log files or a single .zip file.
        force_reindex: If true, forces re-extraction even if a cached index exists.
    """
    manifest = ingestor.ingest(path, force_reindex=force_reindex)
    size_mb = manifest.total_size_bytes / (1024 * 1024)

    nodes_str = ", ".join(manifest.nodes) if manifest.nodes else "None (Single node)"
    top_files = [f"- `{f.relative_path}` ({f.line_count:,} lines, {f.size_bytes / (1024*1024):.2f} MB)" for f in manifest.files[:5]]
    files_sample = "\n".join(top_files)
    if len(manifest.files) > 5:
        files_sample += f"\n- ... and {len(manifest.files) - 5} more files."

    return (
        f"### ✅ Incident Bundle Ingested Successfully\n\n"
        f"- **Bundle ID:** `{manifest.bundle_id}`\n"
        f"- **Source:** `{manifest.source_path}`\n"
        f"- **Total Files Uncompressed:** {manifest.total_files}\n"
        f"- **Total Raw Size:** {size_mb:.2f} MB\n"
        f"- **Nodes Detected:** {nodes_str}\n\n"
        f"**Sample Files in Cache:**\n{files_sample}\n\n"
        f"*Next Step: Run `triage_errors(bundle_id='{manifest.bundle_id}')` to see unique exception signatures.*"
    )


@mcp.tool()
def triage_errors(bundle_id: str, limit: int = 50) -> str:
    """Group, count, and summarize all multi-line exceptions and error signatures across all logs in the bundle.

    Args:
        bundle_id: The ID returned by open_incident_bundle.
        limit: Maximum number of unique error signatures to return (default: 50, max: 200).
    """
    cache_dir = _resolve_bundle(bundle_id)
    scanner = ExceptionTriageScanner(cache_dir)
    signatures = scanner.triage_all(limit=min(limit, 200))

    if not signatures:
        return f"No errors or exceptions found across the uncompressed logs in bundle `{bundle_id}`."

    out = [f"### 🚨 Exception Triage Summary for Bundle `{bundle_id}`\n"]
    out.append("| Signature ID | Count | Exception Class | Top Frame | Sample File |")
    out.append("| :--- | :---: | :--- | :--- | :--- |")

    for sig in signatures:
        out.append(
            f"| `{sig.signature_id}` | **{sig.count:,}** | `{sig.exception_class}` | `{sig.root_frame}` | `{sig.sample_file}:{sig.sample_line}` |"
        )

    out.append("\n*To inspect a full multi-line stack trace, use `get_error_details(bundle_id, signature_id)`.*")
    return "\n".join(out)


@mcp.tool()
def get_error_details(bundle_id: str, signature_id: str, context_lines: int = 15) -> str:
    """Fetch the full multi-line stack trace and surrounding context for a specific error signature.

    Args:
        bundle_id: The ID returned by open_incident_bundle.
        signature_id: The 8-character signature ID from triage_errors.
        context_lines: Number of surrounding lines to include before and after.
    """
    cache_dir = _resolve_bundle(bundle_id)
    scanner = ExceptionTriageScanner(cache_dir)
    signatures = scanner.triage_all(limit=100)

    target_sig = next((s for s in signatures if s.signature_id == signature_id), None)
    if not target_sig:
        return f"Error signature `{signature_id}` not found in bundle `{bundle_id}`."

    target_file = cache_dir / target_sig.sample_file
    before, match, after = get_context_around_line(
        target_file, target_sig.sample_line, context_lines=context_lines
    )

    before_str = "\n".join(before)
    after_str = "\n".join(after)

    return (
        f"### 🔍 Error Signature Details: `{signature_id}`\n"
        f"- **Exception:** `{target_sig.exception_class}`\n"
        f"- **Root Frame:** `{target_sig.root_frame}`\n"
        f"- **Total Occurrences:** {target_sig.count}\n"
        f"- **First Seen:** `{target_sig.first_seen or 'Unknown'}`\n"
        f"- **Last Seen:** `{target_sig.last_seen or 'Unknown'}`\n"
        f"- **Sample Location:** `{target_sig.sample_file}:{target_sig.sample_line}`\n\n"
        f"#### Multi-line Stack Trace:\n```text\n{target_sig.full_stack_trace}\n```\n\n"
        f"#### Surrounding Log Context:\n```text\n{before_str}\n>>> {match}\n{after_str}\n```"
    )


@mcp.tool()
def search_trace(
    bundle_id: str,
    query: str,
    is_regex: bool = False,
    case_sensitive: bool = False,
    limit: int = 50,
) -> str:
    """Search for a specific session ID, transaction ID, or user pattern using compiled native Ripgrep.

    Args:
        bundle_id: The ID returned by open_incident_bundle.
        query: Search string or regex pattern (e.g. 'SESSION_12893', 'HTTP 500').
        is_regex: Whether to interpret query as a regular expression.
        case_sensitive: Whether match should be case sensitive.
        limit: Maximum matching lines to return (capped at 200).
    """
    cache_dir = _resolve_bundle(bundle_id)
    searcher = IncidentSearchEngine(cache_dir)
    matches = searcher.search(
        query=query,
        is_regex=is_regex,
        case_sensitive=case_sensitive,
        context_lines=2,
        limit=min(limit, 200),
    )

    if not matches:
        return f"No matches found for query `{query}` in bundle `{bundle_id}`."

    out = [f"### 🔎 Search Results for `{query}` (Total: {len(matches)})\n"]
    for idx, m in enumerate(matches, 1):
        out.append(f"**Match #{idx}:** `{m.file_path}:{m.line_number}`")
        code_block = []
        for b in m.context_before:
            code_block.append(f"  {b}")
        code_block.append(f"> {m.line_text}")
        for a in m.context_after:
            code_block.append(f"  {a}")
        out.append("```text\n" + "\n".join(code_block) + "\n```")

    return "\n".join(out)


@mcp.tool()
def get_incident_window(bundle_id: str, target_time: str, span_minutes: int = 5) -> str:
    """Extract all log events across all server nodes surrounding a specific incident timestamp.

    Args:
        bundle_id: The ID returned by open_incident_bundle.
        target_time: Timestamp string (e.g. '2026-10-14 09:30:00' or '2026-10-14T09:30:00').
        span_minutes: Window radius in minutes before and after (default: 5 minutes).
    """
    cache_dir = _resolve_bundle(bundle_id)
    window = extract_incident_window(cache_dir, target_time, span_minutes=span_minutes)

    if window.total_events == 0:
        return f"No events found in bundle `{bundle_id}` within ±{span_minutes} minutes of `{target_time}`."

    out = [
        f"### ⏱️ Incident Window: `{target_time}` (±{span_minutes}m)\n"
        f"**Total Events Captured:** {window.total_events}\n"
    ]
    for ev in window.events[:200]:
        out.append(f"- {ev}")

    if window.total_events > 200:
        out.append(f"\n*... and {window.total_events - 200} more events.*")

    return "\n".join(out)


@mcp.tool()
def tail_log(bundle_id: str, relative_file: str, lines: int = 100) -> str:
    """Instant reverse-seek tail of a specific log file in the incident bundle.

    Args:
        bundle_id: The ID returned by open_incident_bundle.
        relative_file: Relative path of the log file (from open_incident_bundle).
        lines: Number of lines to return from the end of the file (default: 100).
    """
    cache_dir = _resolve_bundle(bundle_id)
    target_file = cache_dir / relative_file

    if not target_file.exists():
        return f"File `{relative_file}` does not exist in bundle `{bundle_id}`."

    tail_lines = tail_log_file(target_file, lines=min(lines, 200))
    return (
        f"### 📜 Tail of `{relative_file}` (Last {len(tail_lines)} lines)\n"
        "```text\n" + "\n".join(tail_lines) + "\n```"
    )


@mcp.tool()
def list_bundle_files(bundle_id: str) -> str:
    """List all extracted log files and cluster nodes available in an incident bundle.

    Args:
        bundle_id: The ID returned by open_incident_bundle.
    """
    manifest = cache_mgr.load_manifest(bundle_id)
    if not manifest:
        return f"Bundle `{bundle_id}` not found."

    out = [f"### 📁 File Manifest for Bundle `{bundle_id}`\n"]
    out.append("| File Path | Lines | Size (KB) | Node |")
    out.append("| :--- | :---: | :---: | :--- |")

    for f in manifest.files:
        size_kb = f.size_bytes / 1024
        node_str = f.node or "default"
        out.append(f"| `{f.relative_path}` | {f.line_count:,} | {size_kb:.1f} | `{node_str}` |")

    return "\n".join(out)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
