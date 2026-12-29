"""Kotlin tree-sitter parser.

Extracts classes, interfaces, enums, objects, functions, secondary constructors,
typealiases, imports, delegation/inheritance relations, and calls.
"""

from __future__ import annotations

import tree_sitter_kotlin as tskotlin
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

_KOTLIN_LANGUAGE = Language(tskotlin.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _strip_type(raw: str) -> str:
    s = raw.strip().split("<", 1)[0].split("(", 1)[0].strip()
    if "." in s:
        s = s.rsplit(".", 1)[-1]
    return s.rstrip("?").strip()


def _kdoc(node: Node, source: bytes) -> str | None:
    prev = node.prev_named_sibling
    if prev is not None and prev.type in ("block_comment", "multiline_comment"):
        txt = _text(prev, source)
        if txt.startswith("/**"):
            return txt.strip("/*").strip()
    return None


class KotlinParser(LanguageParser):
    extensions = (".kt", ".kts")
    lang_name = "kotlin"

    def __init__(self) -> None:
        self._parser = Parser(_KOTLIN_LANGUAGE)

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
                return self._emit_class(node, source, parent, pf)
            if t == "object_declaration":
                return self._emit_object(node, source, parent, pf)
            if t == "function_declaration":
                return self._emit_func(node, source, parent, pf)
            if t == "secondary_constructor":
                return self._emit_ctor(node, source, parent, pf)
            if t == "type_alias":
                self._emit_type_alias(node, source, parent, pf)
                return parent
            if t in ("import", "import_header"):
                self._emit_import(node, source, pf)
                return parent
            if t == "call_expression":
                self._emit_call(node, source, parent, pf)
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

    def _class_kind(self, node: Node, source: bytes) -> str:
        for c in node.children:
            if not c.is_named and c.type == "interface":
                return "interface"
            if c.type == "modifiers":
                mods = _text(c, source).split()
                if "enum" in mods:
                    return "enum"
        return "class"

    def _header_until(self, node: Node, source: bytes, stop_types: tuple[str, ...]) -> str:
        end = node.end_byte
        for c in node.named_children:
            if c.type in stop_types:
                end = c.start_byte
                break
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{=").strip()

    def _emit_class(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        kind = self._class_kind(node, source)
        ls, le, cs, ce = self._span(node)
        sig = self._header_until(node, source, ("class_body", "enum_class_body"))
        out.symbols.append(
            RawSymbol(name, kind, ls, le, cs, ce, parent, sig, _kdoc(node, source))
        )

        # Delegation specifiers (inheritance & interface implementations)
        supertypes: list[str] = []
        for c in node.named_children:
            if c.type == "delegation_specifiers":
                for ds in c.named_children:
                    if ds.type == "delegation_specifier":
                        ut = next(
                            (x for x in ds.named_children if x.type in ("user_type", "constructor_invocation")),
                            None,
                        )
                        target = _strip_type(_text(ut if ut is not None else ds, source))
                        if target and target not in supertypes:
                            supertypes.append(target)
        if supertypes:
            out.inherits.append(
                RawInherit(subtype=name, supertypes=supertypes, kind="extends", line=ls)
            )
        return name

    def _emit_object(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        ls, le, cs, ce = self._span(node)
        sig = self._header_until(node, source, ("class_body",))
        out.symbols.append(
            RawSymbol(name, "class", ls, le, cs, ce, parent, sig, _kdoc(node, source))
        )
        return name

    def _emit_func(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        kind = "method" if parent else "function"
        ls, le, cs, ce = self._span(node)
        sig = self._header_until(node, source, ("function_body",))
        out.symbols.append(
            RawSymbol(name, kind, ls, le, cs, ce, parent, sig, _kdoc(node, source))
        )
        return name

    def _emit_ctor(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        if not parent:
            return parent
        ls, le, cs, ce = self._span(node)
        sig = self._header_until(node, source, ("block",))
        out.symbols.append(
            RawSymbol("constructor", "method", ls, le, cs, ce, parent, sig, _kdoc(node, source))
        )
        return "constructor"

    def _emit_type_alias(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        name_node = node.child_by_field_name("type") or node.child_by_field_name("name")
        if name_node is None:
            return
        name = _text(name_node, source).strip()
        ls, le, cs, ce = self._span(node)
        sig = " ".join(_text(node, source).split()).strip()
        out.symbols.append(
            RawSymbol(name, "type", ls, le, cs, ce, parent, sig, _kdoc(node, source))
        )

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile) -> None:
        qid = next(
            (c for c in node.named_children if c.type in ("qualified_identifier", "identifier")),
            None,
        )
        if qid is None:
            return
        full = _text(qid, source).strip()
        if "." in full:
            module, name = full.rsplit(".", 1)
            names = [name] if name and name != "*" else []
        else:
            module, names = full, []
        out.imports.append(
            RawImport(module=module, names=names, line=node.start_point[0] + 1)
        )

    def _emit_call(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        if not node.named_children:
            return
        callee_node = node.named_children[0]
        callee = _text(callee_node, source).strip()
        if callee:
            out.calls.append(
                RawCall(
                    callee_text=callee,
                    line=node.start_point[0] + 1,
                    enclosing_symbol=parent,
                )
            )
