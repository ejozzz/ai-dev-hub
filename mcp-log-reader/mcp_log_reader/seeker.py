"""Fast seek-based tail and timestamp-window log extractor."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

from .models import WindowSlice
from .parser import MultiLineEventStreamer, extract_timestamp


def tail_log_file(file_path: Path, lines: int = 100, buffer_size: int = 65536) -> List[str]:
    """Extract the last N lines of an uncompressed file via backward seek."""
    if not file_path.exists():
        return []

    file_size = file_path.stat().st_size
    if file_size == 0:
        return []

    lines_found: List[str] = []
    with open(file_path, "rb") as f:
        remaining_size = file_size
        offset = 0
        chunks: List[bytes] = []

        while remaining_size > 0 and len(lines_found) <= lines:
            read_size = min(buffer_size, remaining_size)
            remaining_size -= read_size
            f.seek(remaining_size)
            chunk = f.read(read_size)
            chunks.append(chunk)

            # Count newlines in combined chunks
            total_data = b"".join(reversed(chunks))
            decoded = total_data.decode("utf-8", errors="replace")
            lines_found = decoded.splitlines()

    return lines_found[-lines:]


def get_context_around_line(
    file_path: Path, target_line: int, context_lines: int = 20
) -> Tuple[List[str], str, List[str]]:
    """Get context lines before and after a specific 1-based line number."""
    if not file_path.exists() or target_line < 1:
        return [], "", []

    start = max(1, target_line - context_lines)
    end = target_line + context_lines

    before: List[str] = []
    match_line = ""
    after: List[str] = []

    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        for idx, line in enumerate(f, 1):
            if idx < start:
                continue
            if idx > end:
                break
            clean_line = line.rstrip("\r\n")
            if idx < target_line:
                before.append(clean_line)
            elif idx == target_line:
                match_line = clean_line
            else:
                after.append(clean_line)

    return before, match_line, after


def parse_flexible_datetime(dt_str: str) -> Optional[datetime]:
    """Parse various log timestamp formats into a datetime object."""
    clean = dt_str.strip("[]")
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%Y-%m-%d %H:%M:%S,%f",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S.%f",
    ]
    # Trim to 19 chars (YYYY-MM-DD HH:MM:SS) if longer
    base = clean[:19].replace("T", " ")
    for fmt in ["%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"]:
        try:
            return datetime.strptime(base, fmt)
        except ValueError:
            continue
    return None


def extract_incident_window(
    cache_dir: Path, target_time_str: str, span_minutes: int = 5, max_events: int = 100
) -> WindowSlice:
    """Slice log events across all files that fall within target_time +- span_minutes."""
    target_dt = parse_flexible_datetime(target_time_str)
    if not target_dt:
        return WindowSlice(
            target_time=target_time_str,
            span_minutes=span_minutes,
            total_events=0,
            events=[f"Error: Unable to parse timestamp format: {target_time_str}"],
        )

    delta = timedelta(minutes=span_minutes)
    start_dt = target_dt - delta
    end_dt = target_dt + delta

    matched_events: List[str] = []

    for log_file in cache_dir.rglob("*.log"):
        if not log_file.is_file():
            continue

        rel_path = log_file.relative_to(cache_dir).as_posix()
        streamer = MultiLineEventStreamer(log_file)

        for s_line, e_line, event_text, ts in streamer.stream_events():
            if not ts:
                continue
            event_dt = parse_flexible_datetime(ts)
            if event_dt and start_dt <= event_dt <= end_dt:
                header = f"[{rel_path}:{s_line}] {ts}"
                # Keep event concise
                first_lines = event_text.strip().split("\n")[:5]
                matched_events.append(f"{header} -> " + " | ".join(first_lines))
                if len(matched_events) >= max_events:
                    break

        if len(matched_events) >= max_events:
            break

    return WindowSlice(
        target_time=target_time_str,
        span_minutes=span_minutes,
        total_events=len(matched_events),
        events=matched_events,
    )
