"""Ruby tree-sitter parser.

Extracts classes, modules, instance/singleton methods, require/load imports,
superclass and mixin (include/extend/prepend) inheritance, and calls.
"""

from __future__ import annotations

import tree_sitter_ruby as tsruby
from tree_sitter import Language, Node, Parser

from .base import (
    LanguageParser,
    ParsedFile,
    RawCall,
    RawImport,
    RawInherit,
    RawSymbol,
    iter_tree,
)

_RUBY_LANGUAGE = Language(tsruby.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _simple_const(raw: str) -> str:
    return raw.strip().lstrip(":").rsplit("::", 1)[-1]


def _doc_comment(node: Node, source: bytes) -> str | None:
    lines: list[str] = []
    cur = node.prev_named_sibling
    while cur is not None and cur.type == "comment":
        txt = _text(cur, source).strip()
        if txt.startswith("#"):
            lines.append(txt[1:].strip())
        cur = cur.prev_named_sibling
    if not lines:
        return None
    lines.reverse()
    return "\n".join(lines).strip() or None


class RubyParser(LanguageParser):
    extensions = (".rb", ".rake", ".gemspec")
    lang_name = "ruby"

    def __init__(self) -> None:
        self._parser = Parser(_RUBY_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "class":
                return self._emit_class(node, source, parent, pf)
            if t == "module":
                return self._emit_module(node, source, parent, pf)
            if t in ("method", "singleton_method"):
                return self._emit_method(node, source, parent, pf)
            if t == "call":
                self._handle_call(node, source, parent, pf)
                return parent
            return parent

        iter_tree(root, visit)
        return pf

    def _span(self, node: Node):
        return (
            node.start_point[0] + 1,
            node.end_point[0] + 1,
            node.start_point[1],
            node.end_point[1],
        )

    def _first_line(self, node: Node, source: bytes) -> str:
        raw = _text(node, source)
        first = raw.splitlines()[0] if raw else ""
        return " ".join(first.split()).strip()

    def _emit_class(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _simple_const(_text(name_node, source))
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(
                name,
                "class",
                ls,
                le,
                cs,
                ce,
                parent,
                self._first_line(node, source),
                _doc_comment(node, source),
            )
        )
        super_node = node.child_by_field_name("superclass")
        if super_node is not None:
            raw_super = _text(super_node, source).lstrip("<").strip()
            sup = _simple_const(raw_super)
            if sup:
                out.inherits.append(
                    RawInherit(subtype=name, supertypes=[sup], kind="extends", line=ls)
                )
        return name

    def _emit_module(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _simple_const(_text(name_node, source))
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(
                name,
                "module",
                ls,
                le,
                cs,
                ce,
                parent,
                self._first_line(node, source),
                _doc_comment(node, source),
            )
        )
        return name

    def _emit_method(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        kind = "method" if parent else "function"
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(
                name,
                kind,
                ls,
                le,
                cs,
                ce,
                parent,
                self._first_line(node, source),
                _doc_comment(node, source),
            )
        )
        return name

    def _string_arg(self, args_node: Node | None, source: bytes) -> str | None:
        if args_node is None or not args_node.named_children:
            return None
        first = args_node.named_children[0]
        if first.type in ("string", "simple_symbol"):
            return _text(first, source).strip().strip("\"'")
        return None

    def _handle_call(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        method_node = node.child_by_field_name("method")
        if method_node is None:
            return
        mname = _text(method_node, source).strip()
        recv_node = node.child_by_field_name("receiver")
        args_node = node.child_by_field_name("arguments")
        line = node.start_point[0] + 1

        if recv_node is None and mname in ("require", "require_relative", "load"):
            mod = self._string_arg(args_node, source)
            if mod:
                out.imports.append(RawImport(module=mod, names=[], line=line))
            return

        if recv_node is None and parent and mname in ("include", "extend", "prepend"):
            if args_node is not None:
                mixins = [
                    _simple_const(_text(c, source))
                    for c in args_node.named_children
                    if c.type in ("constant", "scope_resolution")
                ]
                if mixins:
                    out.inherits.append(
                        RawInherit(
                            subtype=parent,
                            supertypes=mixins,
                            kind="implements",
                            line=line,
                        )
                    )
            return

        callee = f"{_text(recv_node, source).strip()}.{mname}" if recv_node is not None else mname
        out.calls.append(RawCall(callee_text=callee, line=line, enclosing_symbol=parent))
