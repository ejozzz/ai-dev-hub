"""Markdown / plain-text document parser (for UR/CR/SRS docs indexed as a doc repo).

Emits each markdown heading as a `section` symbol so documents are outline-able and
searchable by section (e.g. "Order Processing", "Disbursement Checklist"). Heading
nesting is tracked via a level stack so a subsection's parent is the enclosing heading.
No calls / imports / http — docs are text. error_ratio is always 0.

Plain .txt (no headings) yields a single file-level section so the whole file is still
chunked + embedded + searchable.
"""

from __future__ import annotations

import re

from .base import LanguageParser, ParsedFile, RawSymbol

_HEADING_RE = re.compile(r"^(?P<hashes>#{1,6})\s+(?P<title>.+?)\s*#*\s*$")
# also treat an underlined Setext H1/H2 (=== / ---) as a heading
_SETEXT_RE = re.compile(r"^(=+|-+)\s*$")


class DocParser(LanguageParser):
    extensions = (".md", ".markdown", ".txt")
    lang_name = "doc"

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        text = source.decode("utf-8", errors="replace")
        lines = text.splitlines()
        pf = ParsedFile()
        pf.error_ratio = 0.0

        # (level, name) stack for parent resolution
        stack: list[tuple[int, str]] = []
        seen: dict[str, int] = {}
        open_section: dict | None = None  # {name, level, start}

        def _unique(name: str) -> str:
            n = seen.get(name, 0)
            seen[name] = n + 1
            return name if n == 0 else f"{name}#{n + 1}"

        def _close(section: dict | None, end_line: int) -> None:
            if section is None:
                return
            name = section["uname"]
            pf.symbols.append(RawSymbol(
                name=name, kind="section",
                line_start=section["start"], line_end=max(section["start"], end_line),
                col_start=0, col_end=0, parent=section["parent"],
                signature=section["title"][:200], docstring=None))

        any_heading = False
        i = 0
        while i < len(lines):
            line = lines[i]
            m = _HEADING_RE.match(line)
            level = None
            title = None
            if m:
                level = len(m.group("hashes"))
                title = m.group("title").strip()
            elif (i + 1 < len(lines) and _SETEXT_RE.match(lines[i + 1] or "")
                  and line.strip()):
                # Setext: current line is the title, next line is ===/---
                level = 1 if lines[i + 1].strip().startswith("=") else 2
                title = line.strip()

            if level is not None and title:
                any_heading = True
                # close the previous open section at the line before this heading
                _close(open_section, i)
                # pop stack to the parent level
                while stack and stack[-1][0] >= level:
                    stack.pop()
                parent = stack[-1][1] if stack else None
                uname = _unique(title[:80])
                stack.append((level, uname))
                open_section = {"uname": uname, "title": title, "level": level,
                                "start": i + 1, "parent": parent}
                if m is None:
                    i += 1  # skip the setext underline line
            i += 1

        _close(open_section, len(lines))

        if not any_heading:
            # no headings (plain .txt) -> one file-level section for the whole doc
            name = path.rsplit("/", 1)[-1]
            pf.symbols.append(RawSymbol(
                name=name, kind="section", line_start=1,
                line_end=max(1, len(lines)), col_start=0, col_end=0,
                parent=None, signature=name, docstring=None))
        return pf
