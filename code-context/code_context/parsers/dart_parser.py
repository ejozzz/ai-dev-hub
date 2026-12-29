"""Dart tree-sitter parser.

Extracts classes, mixins, enums, extensions, typedefs, top-level functions,
methods/getters/setters/constructors, URI imports, extends/with/implements
relations, and call expressions (Dart represents calls as identifier + selector
argument_part siblings rather than a single call_expression node).
"""

from __future__ import annotations

import re

import tree_sitter_dart as tsdart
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

_DART_LANGUAGE = Language(tsdart.language())
_URI_RE = re.compile(r"""["']([^"']+)["']""")


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _strip_type(raw: str) -> str:
    return raw.strip().split("<", 1)[0].rstrip("?").strip()


def _dartdoc(node: Node, source: bytes) -> str | None:
    lines: list[str] = []
    cur = node.prev_named_sibling
    while cur is not None and cur.type in ("comment", "documentation_comment"):
        txt = _text(cur, source).strip()
        if txt.startswith("///"):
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


def _extract_method_name(sig_node: Node, source: bytes) -> str | None:
    """Pull the function/method/getter/setter name from a Dart signature node."""
    # Direct function_signature child (common in method_signature)
    for c in sig_node.named_children:
        if c.type in ("function_signature", "getter_signature", "setter_signature", "constructor_signature"):
            n = c.child_by_field_name("name")
            if n is not None:
                return _text(n, source).strip()
            ident = next((x for x in c.named_children if x.type == "identifier"), None)
            if ident is not None:
                return _text(ident, source).strip()
    n = sig_node.child_by_field_name("name")
    if n is not None:
        return _text(n, source).strip()
    ident = next((x for x in sig_node.named_children if x.type == "identifier"), None)
    if ident is not None:
        return _text(ident, source).strip()
    return None


class DartParser(LanguageParser):
    extensions = (".dart",)
    lang_name = "dart"

    def __init__(self) -> None:
        self._parser = Parser(_DART_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        # Track the most recent signature node inside a container so its sibling
        # function_body gets the right enclosing_symbol for calls.
        last_sig_name: dict[int, str] = {}

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "import_or_export":
                self._emit_import(node, source, pf)
                return parent
            if t == "class_definition":
                return self._emit_class(node, source, parent, pf)
            if t == "mixin_declaration":
                return self._emit_mixin(node, source, parent, pf)
            if t == "enum_declaration":
                return self._emit_enum(node, source, parent, pf)
            if t == "extension_declaration":
                return self._emit_extension(node, source, parent, pf)
            if t == "type_alias":
                self._emit_type_alias(node, source, parent, pf)
                return parent
            if t in ("function_signature", "method_signature"):
                name = self._emit_sig(node, source, parent, pf)
                if name and node.parent is not None:
                    last_sig_name[node.parent.id] = name
                return parent
            if t == "declaration":
                # Constructor / field declarations inside class_body
                if parent:
                    ctor = next(
                        (c for c in node.named_children if c.type == "constructor_signature"),
                        None,
                    )
                    if ctor is not None:
                        name = _extract_method_name(ctor, source)
                        if name:
                            ls, le, cs, ce = self._span(node)
                            sig = " ".join(_text(node, source).split()).rstrip(";").strip()
                            pf.symbols.append(
                                RawSymbol(name, "method", ls, le, cs, ce, parent, sig, _dartdoc(node, source))
                            )
                return parent
            if t == "function_body":
                if node.parent is not None and node.parent.id in last_sig_name:
                    return last_sig_name[node.parent.id]
                return parent
            if t == "new_expression":
                tn = next(
                    (c for c in node.named_children if c.type in ("type_identifier", "type_not_void")),
                    None,
                )
                if tn is not None:
                    pf.calls.append(
                        RawCall(_strip_type(_text(tn, source)), node.start_point[0] + 1, parent)
                    )
                return parent
            # Dart represents calls as sibling [receiver, selector(.m), selector((args))]
            if t == "selector":
                has_args = any(c.type == "argument_part" for c in node.named_children)
                if has_args:
                    callee = self._callee_before(node, source)
                    if callee:
                        pf.calls.append(
                            RawCall(callee, node.start_point[0] + 1, parent)
                        )
                return parent
            return parent

        iter_tree(root, visit)
        return pf

    def _callee_before(self, arg_selector: Node, source: bytes) -> str | None:
        parts: list[str] = []
        cur = arg_selector.prev_named_sibling
        while cur is not None:
            if cur.type == "selector":
                txt = _text(cur, source).strip()
                if txt.startswith(".") and not txt.endswith(")"):
                    parts.append(txt.lstrip("."))
                    cur = cur.prev_named_sibling
                    continue
                break
            if cur.type in ("identifier", "this", "super"):
                parts.append(_text(cur, source).strip())
            break
        if not parts:
            return None
        parts.reverse()
        return ".".join(parts)

    def _span(self, node: Node):
        return (
            node.start_point[0] + 1,
            node.end_point[0] + 1,
            node.start_point[1],
            node.end_point[1],
        )

    def _header(self, node: Node, source: bytes, body_field: str = "body") -> str:
        body = node.child_by_field_name(body_field)
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{").strip()

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile) -> None:
        raw = _text(node, source)
        m = _URI_RE.search(raw)
        if m:
            out.imports.append(
                RawImport(module=m.group(1), names=[], line=node.start_point[0] + 1)
            )

    def _emit_class(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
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
                self._header(node, source, "body"),
                _dartdoc(node, source),
            )
        )
        super_node = node.child_by_field_name("superclass")
        if super_node is not None:
            for c in super_node.named_children:
                if c.type in ("type_identifier", "type_not_void"):
                    b = _strip_type(_text(c, source))
                    if b:
                        out.inherits.append(RawInherit(name, [b], "extends", ls))
                elif c.type == "mixins":
                    mixins = [
                        _strip_type(_text(m, source))
                        for m in c.named_children
                        if m.type in ("type_identifier", "type_not_void")
                    ]
                    if mixins:
                        out.inherits.append(RawInherit(name, mixins, "implements", ls))
        iface_node = node.child_by_field_name("interfaces")
        if iface_node is not None:
            ifaces = [
                _strip_type(_text(i, source))
                for i in iface_node.named_children
                if i.type in ("type_identifier", "type_not_void")
            ]
            if ifaces:
                out.inherits.append(RawInherit(name, ifaces, "implements", ls))
        return name

    def _emit_mixin(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        ident = next((c for c in node.named_children if c.type == "identifier"), None)
        if ident is None:
            return parent
        name = _text(ident, source).strip()
        ls, le, cs, ce = self._span(node)
        raw_head = _text(node, source).split("{", 1)[0]
        sig = " ".join(raw_head.split()).strip()
        out.symbols.append(
            RawSymbol(name, "class", ls, le, cs, ce, parent, sig, _dartdoc(node, source))
        )
        return name

    def _emit_enum(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(
                name,
                "enum",
                ls,
                le,
                cs,
                ce,
                parent,
                self._header(node, source, "body"),
                _dartdoc(node, source),
            )
        )
        return name

    def _emit_extension(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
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
                self._header(node, source, "body"),
                _dartdoc(node, source),
            )
        )
        return name

    def _emit_type_alias(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        ident = next(
            (c for c in node.named_children if c.type in ("type_identifier", "identifier")),
            None,
        )
        if ident is None:
            return
        name = _text(ident, source).strip()
        ls, le, cs, ce = self._span(node)
        sig = " ".join(_text(node, source).split()).rstrip(";").strip()
        out.symbols.append(
            RawSymbol(name, "type", ls, le, cs, ce, parent, sig, _dartdoc(node, source))
        )

    def _emit_sig(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> str | None:
        # In Dart, top-level function_signature is a direct child of program; inside a
        # class/extension/mixin, it is wrapped inside method_signature.
        if node.type == "function_signature" and node.parent is not None and node.parent.type == "method_signature":
            return None
        name = _extract_method_name(node, source)
        if not name:
            return None
        kind = "method" if parent else "function"
        ls = node.start_point[0] + 1
        sib = node.next_named_sibling
        end_node = sib if sib is not None and sib.type == "function_body" else node
        le = end_node.end_point[0] + 1
        sig = " ".join(_text(node, source).split()).strip()
        out.symbols.append(
            RawSymbol(
                name,
                kind,
                ls,
                le,
                node.start_point[1],
                end_node.end_point[1],
                parent,
                sig,
                _dartdoc(node, source),
            )
        )
        return name
