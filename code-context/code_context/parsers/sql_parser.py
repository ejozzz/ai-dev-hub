"""Multi-dialect SQL parser (Oracle PL/SQL, PostgreSQL, MySQL, T-SQL, SQLite).

Zero-dependency regex/line scanner (mirroring ViewParser / DocParser) so it
handles dialect-specific DDL and procedural syntax with error_ratio = 0.0.

Extracts:
  * CREATE [OR REPLACE] [GLOBAL TEMPORARY | TEMPORARY | TEMP] TABLE -> kind='table'
  * CREATE [OR REPLACE] [MATERIALIZED] VIEW                        -> kind='view'
  * CREATE [OR REPLACE] FUNCTION                                   -> kind='function'
  * CREATE [OR REPLACE] PROC[EDURE]                                -> kind='procedure'
  * CREATE [OR REPLACE] PACKAGE [BODY]                             -> kind='module'
  * CREATE [OR REPLACE] TRIGGER                                    -> kind='trigger'
  * CREATE [UNIQUE] INDEX ... ON table                             -> kind='index'
  * REFERENCES / FROM / JOIN / ON / CALL / EXEC references         -> RawCall
"""

from __future__ import annotations

import re

from .base import LanguageParser, ParsedFile, RawCall, RawSymbol

_IDENT = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][A-Za-z0-9_$#]*)'
_QNAME = rf"{_IDENT}(?:\s*\.\s*{_IDENT})?"

_CREATE_RE = re.compile(
    rf"""
    \bCREATE\s+
    (?:OR\s+REPLACE\s+)?
    (?:OR\s+ALTER\s+)?
    (?:
        (?:GLOBAL\s+TEMPORARY|TEMPORARY|TEMP|UNLOGGED|EXTERNAL)?\s*(?P<table_kw>TABLE)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<table_name>{_QNAME})
        | (?:FORCE\s+)?(?:NOFORCE\s+)?(?:MATERIALIZED\s+)?(?P<view_kw>VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<view_name>{_QNAME})
        | (?P<fn_kw>FUNCTION)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<fn_name>{_QNAME})
        | (?P<proc_kw>PROCEDURE|PROC)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<proc_name>{_QNAME})
        | (?P<pkg_kw>PACKAGE)\s+(?:BODY\s+)?(?P<pkg_name>{_QNAME})
        | (?P<trg_kw>TRIGGER)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<trg_name>{_QNAME})
        | (?:UNIQUE\s+|BITMAP\s+|CLUSTERED\s+|NONCLUSTERED\s+)?(?P<idx_kw>INDEX)\s+(?:IF\s+NOT\s+EXISTS\s+|CONCURRENTLY\s+)?(?P<idx_name>{_QNAME})\s+ON\s+(?P<idx_table>{_QNAME})
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

_REF_RE = re.compile(
    rf"\b(?:REFERENCES|FROM|JOIN|CALL|EXEC|EXECUTE)\s+(?P<target>{_QNAME})",
    re.IGNORECASE,
)
_TRIGGER_ON_RE = re.compile(rf"\bON\s+(?P<target>{_QNAME})", re.IGNORECASE)
_SQL_NOISE_TARGETS = {
    "DUAL", "SELECT", "WHERE", "SET", "VALUES", "LATERAL", "UNNEST", "GENERATE_SERIES",
    "EACH", "ALL", "INSERT", "UPDATE", "DELETE", "BEGIN", "END", "NOW", "SYSDATE",
}


def _strip_comments_keep_lines(text: str) -> str:
    """Replace /* ... */ and -- ... comments with spaces while preserving newlines."""
    out = list(text)
    n = len(out)
    i = 0
    in_single = False
    while i < n:
        ch = out[i]
        nxt = out[i + 1] if i + 1 < n else ""
        if in_single:
            if ch == "'" and nxt == "'":
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == "-" and nxt == "-":
            while i < n and out[i] != "\n":
                out[i] = " "
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out[i] = " "
            out[i + 1] = " "
            i += 2
            while i < n:
                if out[i] == "*" and (i + 1 < n and out[i + 1] == "/"):
                    out[i] = " "
                    out[i + 1] = " "
                    i += 2
                    break
                if out[i] != "\n":
                    out[i] = " "
                i += 1
            continue
        i += 1
    return "".join(out)


def _clean_ident(raw: str) -> str:
    part = raw.strip().split(".")[-1].strip()
    if len(part) >= 2 and (
        (part[0] == '"' and part[-1] == '"')
        or (part[0] == "`" and part[-1] == "`")
        or (part[0] == "[" and part[-1] == "]")
    ):
        part = part[1:-1]
    return part.strip()


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _find_stmt_end(text: str, start: int, kind: str) -> int:
    """Estimate statement end offset (respects BEGIN...END / $$ blocks roughly)."""
    if kind in ("function", "procedure", "module", "trigger"):
        # Look for Oracle `/` terminator on its own line or `END;`
        slash = re.search(r"(?m)^\s*/\s*$", text[start:])
        end_kw = re.search(r"\bEND\s*(?:" + _IDENT + r"\s*)?;", text[start:], re.IGNORECASE)
        if slash and (not end_kw or slash.start() < end_kw.end() + 40):
            return start + slash.end()
        if end_kw:
            return start + end_kw.end()
    semi = text.find(";", start)
    return semi + 1 if semi != -1 else len(text)


class SqlParser(LanguageParser):
    extensions = (".sql",)
    lang_name = "sql"

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        raw_text = source.decode("utf-8", errors="replace")
        text = _strip_comments_keep_lines(raw_text)
        pf = ParsedFile()
        pf.error_ratio = 0.0

        matches = list(_CREATE_RE.finditer(text))
        for idx, m in enumerate(matches):
            if m.group("table_kw"):
                kind, raw_name = "table", m.group("table_name")
            elif m.group("view_kw"):
                kind, raw_name = "view", m.group("view_name")
            elif m.group("fn_kw"):
                kind, raw_name = "function", m.group("fn_name")
            elif m.group("proc_kw"):
                kind, raw_name = "procedure", m.group("proc_name")
            elif m.group("pkg_kw"):
                kind, raw_name = "module", m.group("pkg_name")
            elif m.group("trg_kw"):
                kind, raw_name = "trigger", m.group("trg_name")
            else:
                kind, raw_name = "index", m.group("idx_name")

            name = _clean_ident(raw_name)
            start = m.start()
            next_start = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            end = min(_find_stmt_end(text, start, kind), next_start)
            ls = _line_of(text, start)
            le = _line_of(text, max(start, end - 1))
            first_line = raw_text[start:end].splitlines()[0] if end > start else name
            sig = " ".join(first_line.split()).strip()

            pf.symbols.append(
                RawSymbol(
                    name=name,
                    kind=kind,
                    line_start=ls,
                    line_end=max(ls, le),
                    col_start=0,
                    col_end=0,
                    parent=None,
                    signature=sig[:200],
                    docstring=None,
                )
            )

            body = text[start:end]
            seen_refs: set[str] = set()
            if kind == "index" and m.group("idx_table"):
                tbl = _clean_ident(m.group("idx_table"))
                if tbl and tbl.upper() != name.upper():
                    seen_refs.add(tbl.upper())
                    pf.calls.append(RawCall(tbl, ls, name))
            if kind == "trigger":
                tm = _TRIGGER_ON_RE.search(body)
                if tm:
                    tbl = _clean_ident(tm.group("target"))
                    if tbl and tbl.upper() not in _SQL_NOISE_TARGETS and tbl.upper() != name.upper():
                        seen_refs.add(tbl.upper())
                        pf.calls.append(RawCall(tbl, _line_of(text, start + tm.start()), name))

            for rm in _REF_RE.finditer(body):
                target = _clean_ident(rm.group("target"))
                key = target.upper()
                if not target or key in _SQL_NOISE_TARGETS or key == name.upper() or key in seen_refs:
                    continue
                seen_refs.add(key)
                pf.calls.append(RawCall(target, _line_of(text, start + rm.start()), name))

        return pf
