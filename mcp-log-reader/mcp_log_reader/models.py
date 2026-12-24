"""Data models for mcp-log-reader."""

from typing import List, Optional
from pydantic import BaseModel, Field


class FileInfo(BaseModel):
    relative_path: str
    size_bytes: int
    line_count: int = 0
    node: Optional[str] = None


class BundleManifest(BaseModel):
    bundle_id: str
    source_path: str
    cache_path: str
    created_at: str
    total_files: int
    total_size_bytes: int
    earliest_timestamp: Optional[str] = None
    latest_timestamp: Optional[str] = None
    nodes: List[str] = Field(default_factory=list)
    files: List[FileInfo] = Field(default_factory=list)


class ErrorSignature(BaseModel):
    signature_id: str
    exception_class: str
    root_frame: str
    sample_message: str
    count: int = 1
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    sample_file: str
    sample_line: int
    full_stack_trace: Optional[str] = None


class LogMatch(BaseModel):
    file_path: str
    line_number: int
    line_text: str
    context_before: List[str] = Field(default_factory=list)
    context_after: List[str] = Field(default_factory=list)


class WindowSlice(BaseModel):
    target_time: str
    span_minutes: int
    total_events: int
    events: List[str] = Field(default_factory=list)
