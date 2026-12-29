"""PHP tree-sitter parser.

Extracts classes, interfaces, traits, enums, functions, methods, namespace use
imports, extends/implements relations, and function/member/static/constructor calls.
"""

from __future__ import annotations

import tree_sitter_php as tsphp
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

_PHP_LANGUAGE = Language(tsphp.language_php())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _phpdoc(node: Node, source: bytes) -> str | None:
    prev = node.prev_named_sibling
    if prev is not None and prev.type == "comment":
        txt = _text(prev, source)
        if txt.startswith("/**"):
            return txt.strip("/*").strip()
    return None


def _simple_name(raw: str) -> str:
    return raw.strip().lstrip("\\").rsplit("\\", 1)[-1]


class PhpParser(LanguageParser):
    extensions = (".php",)
    lang_name = "php"

    def __init__(self) -> None:
        self._parser = Parser(_PHP_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "class_declaration":
                return self._emit_type(node, source, parent, pf, "class")
            if t == "interface_declaration":
                return self._emit_type(node, source, parent, pf, "interface")
            if t == "trait_declaration":
                return self._emit_type(node, source, parent, pf, "trait")
            if t == "enum_declaration":
                return self._emit_type(node, source, parent, pf, "enum")
            if t == "method_declaration":
                return self._emit_func(node, source, parent, pf, "method")
            if t == "function_definition":
                return self._emit_func(node, source, parent, pf, "function")
            if t == "namespace_use_declaration":
                self._emit_use(node, source, pf)
                return parent
            if t == "use_declaration" and parent:
                # Trait use inside class body: `use Loggable;`
                traits = [
                    _simple_name(_text(c, source))
                    for c in node.named_children
                    if c.type in ("name", "qualified_name")
                ]
                if traits:
                    pf.inherits.append(
                        RawInherit(
                            subtype=parent,
                            supertypes=traits,
                            kind="implements",
                            line=node.start_point[0] + 1,
                        )
                    )
                return parent
            if t == "function_call_expression":
                fn = node.child_by_field_name("function")
                if fn is not None:
                    pf.calls.append(
                        RawCall(_text(fn, source).strip(), node.start_point[0] + 1, parent)
                    )
                return parent
            if t == "member_call_expression":
                obj = node.child_by_field_name("object")
                name_n = node.child_by_field_name("name")
                if name_n is not None:
                    callee = _text(name_n, source).strip()
                    if obj is not None:
                        callee = f"{_text(obj, source).strip()}.{callee}"
                    pf.calls.append(RawCall(callee, node.start_point[0] + 1, parent))
                return parent
            if t == "scoped_call_expression":
                scope = node.child_by_field_name("scope")
                name_n = node.child_by_field_name("name")
                if name_n is not None:
                    callee = _text(name_n, source).strip()
                    if scope is not None:
                        callee = f"{_text(scope, source).strip()}::{callee}"
                    pf.calls.append(RawCall(callee, node.start_point[0] + 1, parent))
                return parent
            if t == "object_creation_expression":
                tn = next(
                    (c for c in node.named_children if c.type in ("name", "qualified_name")),
                    None,
                )
                if tn is not None:
                    pf.calls.append(
                        RawCall(_simple_name(_text(tn, source)), node.start_point[0] + 1, parent)
                    )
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

    def _signature(self, node: Node, source: bytes, body_field: str = "body") -> str:
        body = node.child_by_field_name(body_field)
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{;").strip()

    def _emit_type(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile, kind: str
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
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
                self._signature(node, source, "body"),
                _phpdoc(node, source),
            )
        )
        for c in node.named_children:
            if c.type == "base_clause":
                bases = [
                    _simple_name(_text(x, source))
                    for x in c.named_children
                    if x.type in ("name", "qualified_name")
                ]
                if bases:
                    out.inherits.append(
                        RawInherit(subtype=name, supertypes=bases, kind="extends", line=ls)
                    )
            elif c.type == "class_interface_clause":
                ifaces = [
                    _simple_name(_text(x, source))
                    for x in c.named_children
                    if x.type in ("name", "qualified_name")
                ]
                if ifaces:
                    out.inherits.append(
                        RawInherit(subtype=name, supertypes=ifaces, kind="implements", line=ls)
                    )
        return name

    def _emit_func(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile, kind: str
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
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
                self._signature(node, source, "body"),
                _phpdoc(node, source),
            )
        )
        return name

    def _emit_use(self, node: Node, source: bytes, out: ParsedFile) -> None:
        line = node.start_point[0] + 1
        prefix_node = next(
            (c for c in node.named_children if c.type == "namespace_name"), None
        )
        group_node = node.child_by_field_name("body")
        if group_node is not None and group_node.type == "namespace_use_group":
            module = _text(prefix_node, source).strip() if prefix_node is not None else ""
            names: list[str] = []
            for clause in group_node.named_children:
                if clause.type == "namespace_use_clause":
                    raw = _text(clause, source).strip().split(" as ")[0].strip()
                    names.append(_simple_name(raw))
            if module:
                out.imports.append(RawImport(module=module, names=names, line=line))
            return

        for clause in node.named_children:
            if clause.type == "namespace_use_clause":
                full = _text(clause, source).strip().split(" as ")[0].strip().lstrip("\\")
                if "\\" in full:
                    module, name = full.rsplit("\\", 1)
                    out.imports.append(RawImport(module=module, names=[name], line=line))
                elif full:
                    out.imports.append(RawImport(module=full, names=[], line=line))
