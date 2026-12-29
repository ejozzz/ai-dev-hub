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


@lru_cache(maxsize=None)
def _go_parser() -> LanguageParser:
    from .go_parser import GoParser
    return GoParser()


@lru_cache(maxsize=None)
def _rust_parser() -> LanguageParser:
    from .rust_parser import RustParser
    return RustParser()


@lru_cache(maxsize=None)
def _kotlin_parser() -> LanguageParser:
    from .kotlin_parser import KotlinParser
    return KotlinParser()


@lru_cache(maxsize=None)
def _php_parser() -> LanguageParser:
    from .php_parser import PhpParser
    return PhpParser()


@lru_cache(maxsize=None)
def _ruby_parser() -> LanguageParser:
    from .ruby_parser import RubyParser
    return RubyParser()


@lru_cache(maxsize=None)
def _c_cpp_parser() -> LanguageParser:
    from .c_cpp_parser import CCppParser
    return CCppParser()


@lru_cache(maxsize=None)
def _dart_parser() -> LanguageParser:
    from .dart_parser import DartParser
    return DartParser()


@lru_cache(maxsize=None)
def _sql_parser() -> LanguageParser:
    from .sql_parser import SqlParser
    return SqlParser()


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
    ".go": "go",
    ".rs": "rust",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".php": "php",
    ".rb": "ruby",
    ".rake": "ruby",
    ".gemspec": "ruby",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".dart": "dart",
    ".sql": "sql",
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
    if lang == "go":
        return _go_parser()
    if lang == "rust":
        return _rust_parser()
    if lang == "kotlin":
        return _kotlin_parser()
    if lang == "php":
        return _php_parser()
    if lang == "ruby":
        return _ruby_parser()
    if lang in ("c", "cpp"):
        return _c_cpp_parser()
    if lang == "dart":
        return _dart_parser()
    if lang == "sql":
        return _sql_parser()
    if lang == "view":
        return _view_parser()
    if lang == "doc":
        return _doc_parser()
    return _js_parser()


def supported_extensions() -> tuple[str, ...]:
    return tuple(_EXT_TO_LANG.keys())
