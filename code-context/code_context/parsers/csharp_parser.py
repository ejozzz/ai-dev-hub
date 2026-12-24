"""C# tree-sitter parser (spec §5). Direct traversal for stability.

Extracts namespaces, classes, interfaces, structs, records, methods, using
directives, and calls.
"""

from __future__ import annotations

import tree_sitter_c_sharp as tscs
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

_CS_LANGUAGE = Language(tscs.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


class CSharpParser(LanguageParser):
    extensions = (".cs",)
    lang_name = "csharp"

    def __init__(self) -> None:
        self._parser = Parser(_CS_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t in ("class_declaration", "record_declaration", "record_struct_declaration"):
                return self._emit_type(node, source, parent, pf, "class")
            if t == "interface_declaration":
                return self._emit_type(node, source, parent, pf, "interface")
            if t == "struct_declaration":
                return self._emit_type(node, source, parent, pf, "class")
            if t == "enum_declaration":
                return self._emit_type(node, source, parent, pf, "enum")
            if t in ("method_declaration", "constructor_declaration", "local_function_statement"):
                return self._emit_method(node, source, parent, pf)
            if t == "property_declaration":
                self._emit_named(node, source, parent, pf, "property")
                return parent
            if t == "using_directive":
                self._emit_import(node, source, pf)
                return parent
            if t == "invocation_expression":
                self._emit_call(node, source, parent, pf)
                return parent
            if t == "object_creation_expression":
                self._emit_new(node, source, parent, pf)
                return parent
            return parent

        iter_tree(root, visit)

        # F1: harvest C# HTTP client calls (PostRequest/GetAsync/... with literal URL)
        try:
            from ..indexing.http_routes import harvest_csharp_calls
            pf.https.extend(harvest_csharp_calls(root, source, None))
        except Exception:  # noqa: BLE001 — harvesting must never break parsing
            pass

        return pf

    def _name(self, node: Node) -> str | None:
        n = node.child_by_field_name("name")
        return n.text.decode("utf-8") if n is not None else None

    def _span(self, node: Node):
        return (node.start_point[0] + 1, node.end_point[0] + 1,
                node.start_point[1], node.end_point[1])

    def _signature(self, node: Node, source: bytes) -> str:
        body = node.child_by_field_name("body")
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{").strip()[:300]

    def _doc(self, node: Node, source: bytes) -> str | None:
        prev = node.prev_named_sibling
        if prev is not None and prev.type in ("comment",):
            txt = _text(prev, source)
            if "///" in txt:
                return txt.replace("///", " ").strip()
        return None

    def _emit_type(self, node: Node, source: bytes, parent: str | None,
                   out: ParsedFile, kind: str):
        name = self._name(node)
        if name is None:
            return parent
        ls, le, cs, ce = self._span(node)
        out.symbols.append(RawSymbol(name, kind, ls, le, cs, ce, parent,
                                     self._signature(node, source), self._doc(node, source)))
        self._emit_inherits(node, source, name, out)
        return name

    def _emit_inherits(self, node: Node, source: bytes, name: str, out: ParsedFile) -> None:
        """F2: harvest base types for a C# type (`class B : IFoo, Base { }`).

        C# doesn't syntactically separate a base class from interfaces, so all base
        types are recorded as 'implements' (the resolver treats extends/implements the
        same way — it fans call edges to any subtype's same-named method).
        """
        base_list = None
        for c in node.children:
            if c.type == "base_list":
                base_list = c
                break
        if base_list is None:
            return
        names: list[str] = []
        seen: set[str] = set()
        for c in base_list.named_children:
            raw = _text(c, source).split("<")[0].strip()
            simple = raw.split(".")[-1]
            if simple and simple not in seen:
                seen.add(simple)
                names.append(simple)
        if names:
            out.inherits.append(RawInherit(subtype=name, supertypes=names,
                                           kind="implements",
                                           line=node.start_point[0] + 1))

    def _emit_method(self, node: Node, source: bytes, parent: str | None, out: ParsedFile):
        name = self._name(node)
        if name is None:
            return parent
        ls, le, cs, ce = self._span(node)
        out.symbols.append(RawSymbol(name, "method" if parent else "function",
                                     ls, le, cs, ce, parent,
                                     self._signature(node, source), self._doc(node, source)))
        return name

    def _emit_named(self, node: Node, source: bytes, parent: str | None,
                    out: ParsedFile, kind: str) -> None:
        name = self._name(node)
        if name is None:
            return
        ls, le, cs, ce = self._span(node)
        out.symbols.append(RawSymbol(name, kind, ls, le, cs, ce, parent,
                                     self._signature(node, source), None))

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile) -> None:
        ident = None
        for c in node.named_children:
            if c.type in ("qualified_name", "identifier"):
                ident = c
        if ident is None:
            return
        out.imports.append(RawImport(module=_text(ident, source), names=[],
                                     line=node.start_point[0] + 1))

    def _emit_call(self, node: Node, source: bytes, parent: str | None, out: ParsedFile) -> None:
        fn = node.child_by_field_name("function")
        if fn is None:
            return
        callee = _text(fn, source).strip()
        out.calls.append(RawCall(callee_text=callee, line=node.start_point[0] + 1,
                                 enclosing_symbol=parent))

    def _emit_new(self, node: Node, source: bytes, parent: str | None, out: ParsedFile) -> None:
        type_node = node.child_by_field_name("type")
        if type_node is None:
            return
        callee = _text(type_node, source).split("<")[0].strip()
        out.calls.append(RawCall(callee_text=callee, line=node.start_point[0] + 1,
                                 enclosing_symbol=parent))
