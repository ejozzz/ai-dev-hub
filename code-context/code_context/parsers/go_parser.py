"""Go tree-sitter parser.

Extracts functions, methods (with receiver base type as parent), structs,
interfaces, type aliases, embedded-type inheritance, imports, and calls.
"""

from __future__ import annotations

import tree_sitter_go as tsgo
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

_GO_LANGUAGE = Language(tsgo.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _strip_type_name(raw: str) -> str:
    """Strip pointer stars, generic type args, and package prefix."""
    s = raw.strip().lstrip("*")
    s = s.split("[", 1)[0].strip()
    if "." in s:
        s = s.rsplit(".", 1)[-1]
    return s.strip()


def _doc_comment(node: Node, source: bytes) -> str | None:
    lines: list[str] = []
    cur = node.prev_named_sibling
    while cur is not None and cur.type == "comment":
        txt = _text(cur, source).strip()
        if txt.startswith("//"):
            lines.append(txt[2:].strip())
        elif txt.startswith("/*"):
            lines.append(txt.strip("/*").strip())
            break
        cur = cur.prev_named_sibling
    if not lines:
        return None
    lines.reverse()
    return "\n".join(lines).strip() or None


class GoParser(LanguageParser):
    extensions = (".go",)
    lang_name = "go"

    def __init__(self) -> None:
        self._parser = Parser(_GO_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "type_spec":
                return self._emit_type_spec(node, source, parent, pf)
            if t == "function_declaration":
                return self._emit_func(node, source, parent, pf, is_method=False)
            if t == "method_declaration":
                return self._emit_func(node, source, parent, pf, is_method=True)
            if t == "import_spec":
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

    def _signature(self, node: Node, source: bytes, body_field: str) -> str:
        body = node.child_by_field_name(body_field)
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{").strip()

    def _emit_type_spec(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ):
        name_node = node.child_by_field_name("name")
        type_node = node.child_by_field_name("type")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        if type_node is not None and type_node.type == "struct_type":
            kind = "struct"
        elif type_node is not None and type_node.type == "interface_type":
            kind = "interface"
        else:
            kind = "type"

        decl = node.parent if node.parent is not None and node.parent.type == "type_declaration" else node
        ls, le, cs, ce = self._span(node)
        sig = " ".join(_text(decl, source).splitlines()[0].split()).rstrip("{").strip()
        if not sig.startswith("type "):
            sig = f"type {name} {kind}"
        out.symbols.append(
            RawSymbol(name, kind, ls, le, cs, ce, parent, sig, _doc_comment(decl, source))
        )

        # Embedded struct fields & embedded interfaces
        if type_node is not None:
            embedded: list[str] = []
            if type_node.type == "struct_type":
                for fl in type_node.named_children:
                    if fl.type == "field_declaration_list":
                        for fd in fl.named_children:
                            if fd.type == "field_declaration" and fd.child_by_field_name("name") is None:
                                ft = fd.child_by_field_name("type")
                                if ft is not None:
                                    emb = _strip_type_name(_text(ft, source))
                                    if emb:
                                        embedded.append(emb)
            elif type_node.type == "interface_type":
                for child in type_node.named_children:
                    if child.type == "type_elem":
                        emb = _strip_type_name(_text(child, source))
                        if emb:
                            embedded.append(emb)
                    elif child.type in ("type_identifier", "qualified_type", "generic_type"):
                        emb = _strip_type_name(_text(child, source))
                        if emb:
                            embedded.append(emb)
            if embedded:
                out.inherits.append(
                    RawInherit(subtype=name, supertypes=embedded, kind="extends", line=ls)
                )
        return name

    def _receiver_type(self, node: Node, source: bytes) -> str | None:
        recv = node.child_by_field_name("receiver")
        if recv is None:
            return None
        for child in recv.named_children:
            if child.type == "parameter_declaration":
                t_node = child.child_by_field_name("type")
                if t_node is not None:
                    base = _strip_type_name(_text(t_node, source))
                    return base or None
        return None

    def _emit_func(
        self,
        node: Node,
        source: bytes,
        parent: str | None,
        out: ParsedFile,
        is_method: bool,
    ):
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return parent
        name = _text(name_node, source).strip()
        sym_parent = self._receiver_type(node, source) if is_method else parent
        kind = "method" if (is_method and sym_parent) else "function"
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(
                name,
                kind,
                ls,
                le,
                cs,
                ce,
                sym_parent,
                self._signature(node, source, "body"),
                _doc_comment(node, source),
            )
        )
        return name

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile) -> None:
        path_node = node.child_by_field_name("path")
        if path_node is None:
            return
        mod = _text(path_node, source).strip().strip('"`')
        if not mod:
            return
        alias_node = node.child_by_field_name("name")
        if alias_node is not None:
            alias = _text(alias_node, source).strip()
            names = [alias] if alias not in ("_", ".") else []
        else:
            names = [mod.rsplit("/", 1)[-1]]
        out.imports.append(
            RawImport(module=mod, names=names, line=node.start_point[0] + 1)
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
