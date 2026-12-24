"""Extension → parser registry (spec §5.2)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from .base import LanguageParser


@lru_cache(maxsize=None)
def _python_parser() -> LanguageParser:
    from .python_parser import PythonParser
    return PythonParser()


@lru_cache(maxsize=None)
def _js_parser() -> LanguageParser:
    from .javascript_parser import JavaScriptParser
    return JavaScriptParser()


@lru_cache(maxsize=None)
def _java_parser() -> LanguageParser:
    from .java_parser import JavaParser
    return JavaParser()


@lru_cache(maxsize=None)
def _csharp_parser() -> LanguageParser:
    from .csharp_parser import CSharpParser
    return CSharpParser()


@lru_cache(maxsize=None)
def _view_parser() -> LanguageParser:
    from .view_parser import ViewParser
    return ViewParser()


@lru_cache(maxsize=None)
def _doc_parser() -> LanguageParser:
    from .doc_parser import DocParser
    return DocParser()


_EXT_TO_LANG = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".java": "java",
    ".cs": "csharp",
    # F3 view/template indexer (regex-based, no tree-sitter grammar needed)
    ".cshtml": "view",
    ".razor": "view",
    ".vue": "view",
    ".html": "view",
    ".htm": "view",
    # doc ingestion (UR/CR/SRS converted to markdown, indexed as a separate repo)
    ".md": "doc",
    ".markdown": "doc",
    ".txt": "doc",
}


def lang_for_path(path: str | Path) -> str | None:
    """Return the canonical language name for a path, or None if unsupported."""
    return _EXT_TO_LANG.get(Path(path).suffix.lower())


def parser_for_path(path: str | Path) -> LanguageParser | None:
    """Return a parser instance for the file, or None if unsupported."""
    lang = lang_for_path(path)
    if lang is None:
        return None
    if lang == "python":
        return _python_parser()
    if lang == "java":
        return _java_parser()
    if lang == "csharp":
        return _csharp_parser()
    if lang == "view":
        return _view_parser()
    if lang == "doc":
        return _doc_parser()
    return _js_parser()


def supported_extensions() -> tuple[str, ...]:
    return tuple(_EXT_TO_LANG.keys())
