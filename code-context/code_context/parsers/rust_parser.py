"""Rust tree-sitter parser.

Extracts structs, enums, traits, type aliases, modules, macros, functions,
methods inside impl/trait blocks, trait implementations, use imports, and calls.
"""

from __future__ import annotations

import tree_sitter_rust as tsrust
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

_RUST_LANGUAGE = Language(tsrust.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _base_type(raw: str) -> str:
    s = raw.strip().lstrip("&")
    if s.startswith("mut "):
        s = s[4:].strip()
    s = s.split("<", 1)[0].strip()
    if "::" in s:
        s = s.rsplit("::", 1)[-1]
    return s.strip()


def _doc_comment(node: Node, source: bytes) -> str | None:
    lines: list[str] = []
    cur = node.prev_named_sibling
    while cur is not None and cur.type in ("line_comment", "block_comment"):
        txt = _text(cur, source).strip()
        if txt.startswith("///") or txt.startswith("//!"):
            lines.append(txt[3:].strip())
        elif txt.startswith("/**"):
            lines.append(txt.strip("/*").strip())
            break
        else:
            break
        cur = cur.prev_named_sibling
    if not lines:
        return None
    lines.reverse()
    return "\n".join(lines).strip() or None


def _parse_use_tree(node: Node, source: bytes) -> tuple[str, list[str]]:
    t = node.type
    if t == "scoped_use_list":
        path_node = node.child_by_field_name("path")
        list_node = node.child_by_field_name("list")
        module = _text(path_node, source).strip() if path_node is not None else ""
        names: list[str] = []
        if list_node is not None:
            for item in list_node.named_children:
                if item.type == "identifier":
                    names.append(_text(item, source).strip())
                elif item.type == "self":
                    names.append("self")
                elif item.type == "use_as_clause":
                    alias = item.child_by_field_name("alias")
                    if alias is not None:
                        names.append(_text(alias, source).strip())
                elif item.type == "scoped_identifier":
                    n = item.child_by_field_name("name")
                    if n is not None:
                        names.append(_text(n, source).strip())
                elif item.type == "use_wildcard":
                    names.append("*")
        return module, names
    if t == "scoped_identifier":
        path_node = node.child_by_field_name("path")
        name_node = node.child_by_field_name("name")
        module = _text(path_node, source).strip() if path_node is not None else ""
        name = _text(name_node, source).strip() if name_node is not None else ""
        return module, ([name] if name else [])
    if t == "use_as_clause":
        path_node = node.child_by_field_name("path")
        alias_node = node.child_by_field_name("alias")
        mod, _ = _parse_use_tree(path_node, source) if path_node is not None else ("", [])
        alias = _text(alias_node, source).strip() if alias_node is not None else ""
        return mod, ([alias] if alias else [])
    if t == "use_wildcard":
        full = _text(node, source).strip()
        mod = full.removesuffix("::*").strip()
        return mod, []
    return _text(node, source).strip(), []


class RustParser(LanguageParser):
    extensions = (".rs",)
    lang_name = "rust"

    def __init__(self) -> None:
        self._parser = Parser(_RUST_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "struct_item":
                return self._emit_item(node, source, parent, pf, "struct")
            if t == "enum_item":
                return self._emit_item(node, source, parent, pf, "enum")
            if t == "trait_item":
                return self._emit_item(node, source, parent, pf, "trait")
            if t == "type_item":
                return self._emit_item(node, source, parent, pf, "type", body_field=None)
            if t == "mod_item":
                return self._emit_item(node, source, parent, pf, "module")
            if t == "macro_definition":
                return self._emit_item(node, source, parent, pf, "macro", body_field=None)
            if t == "impl_item":
                return self._handle_impl(node, source, parent, pf)
            if t in ("function_item", "function_signature_item"):
                kind = "method" if parent and node.parent is not None and node.parent.type == "declaration_list" and node.parent.parent is not None and node.parent.parent.type in ("impl_item", "trait_item") else "function"
                return self._emit_item(node, source, parent, pf, kind, body_field="body")
            if t == "use_declaration":
                self._emit_use(node, source, pf)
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

    def _signature(self, node: Node, source: bytes, body_field: str | None) -> str:
        body = node.child_by_field_name(body_field) if body_field else None
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{;").strip()

    def _emit_item(
        self,
        node: Node,
        source: bytes,
        parent: str | None,
        out: ParsedFile,
        kind: str,
        body_field: str | None = "body",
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
                self._signature(node, source, body_field),
                _doc_comment(node, source),
            )
        )
        return name

    def _handle_impl(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        type_node = node.child_by_field_name("type")
        if type_node is None:
            return parent
        target = _base_type(_text(type_node, source))
        trait_node = node.child_by_field_name("trait")
        if trait_node is not None and target:
            trait_name = _base_type(_text(trait_node, source))
            if trait_name:
                out.inherits.append(
                    RawInherit(
                        subtype=target,
                        supertypes=[trait_name],
                        kind="implements",
                        line=node.start_point[0] + 1,
                    )
                )
        return target or parent

    def _emit_use(self, node: Node, source: bytes, out: ParsedFile) -> None:
        arg = node.child_by_field_name("argument")
        if arg is None:
            return
        module, names = _parse_use_tree(arg, source)
        if module:
            out.imports.append(
                RawImport(module=module, names=names, line=node.start_point[0] + 1)
            )

    def _emit_call(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        fn = node.child_by_field_name("function")
        if fn is None:
            return
        callee = _text(fn, source).strip()
        if callee:
            out.calls.append(
                RawCall(
                    callee_text=callee,
                    line=node.start_point[0] + 1,
                    enclosing_symbol=parent,
                )
            )
