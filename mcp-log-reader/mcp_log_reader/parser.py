"""Multi-line log event parser and exception stack-trace aggregator."""

import hashlib
import re
from pathlib import Path
from typing import Dict, Generator, List, Optional, Tuple

from .models import ErrorSignature

TIMESTAMP_REGEX = re.compile(
    r"^(\[?(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2})[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\]?)"
)

SEVERITY_REGEX = re.compile(
    r"\b(ERROR|FATAL|CRITICAL|SEVERE|EXCEPTION|ORA-\d{5})\b",
    re.IGNORECASE,
)

EXCEPTION_CLASS_REGEX = re.compile(
    r"([a-zA-Z_][a-zA-Z0-9_.]*(?:Exception|Error|Fault|Failure)|ORA-\d{5})"
)

TOP_FRAME_REGEX = re.compile(
    r"^\s+at\s+([a-zA-Z0-9_$.]+\([a-zA-Z0-9_$.]+:\d+\)|[a-zA-Z0-9_$.]+\(Native Method\))",
    re.MULTILINE,
)


def extract_timestamp(line: str) -> Optional[str]:
    """Extract standard timestamp string from the start of a log line."""
    m = TIMESTAMP_REGEX.match(line.strip())
    if m:
        return m.group(1).strip("[]")
    return None


class MultiLineEventStreamer:
    """Streams multi-line log events (from timestamp to next timestamp)."""

    def __init__(self, file_path: Path):
        self.file_path = file_path

    def stream_events(self) -> Generator[Tuple[int, int, str, Optional[str]], None, None]:
        """Yields (start_line, end_line, event_text, timestamp)."""
        current_lines: List[str] = []
        event_start_line = 1
        current_ts: Optional[str] = None
        line_num = 0

        with open(self.file_path, "r", encoding="utf-8", errors="replace") as f:
            for line_num, line in enumerate(f, 1):
                ts = extract_timestamp(line)
                if ts is not None:
                    # New event started, emit previous if exists
                    if current_lines:
                        yield (
                            event_start_line,
                            line_num - 1,
                            "".join(current_lines),
                            current_ts,
                        )
                        current_lines = []
                    event_start_line = line_num
                    current_ts = ts
                
                current_lines.append(line)

            if current_lines:
                yield (
                    event_start_line,
                    line_num,
                    "".join(current_lines),
                    current_ts,
                )


def parse_error_signature(
    event_text: str, file_path: str, start_line: int, timestamp: Optional[str]
) -> Optional[ErrorSignature]:
    """Parse an event text into an ErrorSignature if it contains an exception or error."""
    if not SEVERITY_REGEX.search(event_text):
        return None

    # Detect exception class
    ex_match = EXCEPTION_CLASS_REGEX.search(event_text)
    exception_class = ex_match.group(1) if ex_match else "GeneralError"

    # Detect top stack frame
    frame_match = TOP_FRAME_REGEX.search(event_text)
    top_frame = frame_match.group(1) if frame_match else "unknown"

    # Signature hash: SHA1(ExceptionClass + TopFrame)[:8]
    sig_raw = f"{exception_class}:{top_frame}"
    sig_id = hashlib.sha1(sig_raw.encode("utf-8")).hexdigest()[:8]

    # Sample message (first line of event)
    first_line = event_text.strip().split("\n")[0][:200]

    return ErrorSignature(
        signature_id=sig_id,
        exception_class=exception_class,
        root_frame=top_frame,
        sample_message=first_line,
        count=1,
        first_seen=timestamp,
        last_seen=timestamp,
        sample_file=file_path,
        sample_line=start_line,
        full_stack_trace=event_text[:2500],
    )


class ExceptionTriageScanner:
    """Scans and groups unique exceptions across all uncompressed log files in a cache."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir

    def triage_all(self, limit: int = 30) -> List[ErrorSignature]:
        signatures: Dict[str, ErrorSignature] = {}

        for log_file in self.cache_dir.rglob("*.log"):
            if not log_file.is_file():
                continue
            
            rel_file = log_file.relative_to(self.cache_dir).as_posix()
            streamer = MultiLineEventStreamer(log_file)
            
            for start_line, end_line, event_text, ts in streamer.stream_events():
                sig = parse_error_signature(event_text, rel_file, start_line, ts)
                if not sig:
                    continue
                
                if sig.signature_id not in signatures:
                    signatures[sig.signature_id] = sig
                else:
                    existing = signatures[sig.signature_id]
                    existing.count += 1
                    if ts:
                        if not existing.first_seen or ts < existing.first_seen:
                            existing.first_seen = ts
                        if not existing.last_seen or ts > existing.last_seen:
                            existing.last_seen = ts

        # Sort by frequency count descending
        sorted_sigs = sorted(signatures.values(), key=lambda s: s.count, reverse=True)
        return sorted_sigs[:limit]
