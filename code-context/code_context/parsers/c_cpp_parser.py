"""C and C++ tree-sitter parser.

Handles .c/.h with tree-sitter-c and .cpp/.cc/.cxx/.hpp/.hh/.hxx with
tree-sitter-cpp (mirroring JavaScriptParser). Extracts functions, prototypes,
C++ out-of-line Class::method definitions, structs, classes, enums, namespaces,
typedefs, function-like macros, #include imports, base-class inheritance, and calls.
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter_c as tsc
import tree_sitter_cpp as tscpp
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

_C_LANGUAGE = Language(tsc.language())
_CPP_LANGUAGE = Language(tscpp.language())
_CPP_EXTS = {".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"}


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _strip_type(raw: str) -> str:
    s = raw.strip().split("<", 1)[0].strip()
    if "::" in s:
        s = s.rsplit("::", 1)[-1]
    return s.strip()


def _doc_comment(node: Node, source: bytes) -> str | None:
    prev = node.prev_named_sibling
    if prev is not None and prev.type == "comment":
        txt = _text(prev, source).strip()
        if txt.startswith("/**") or txt.startswith("///"):
            return txt.strip("/*").strip("/").strip()
    return None


def _unwrap_func_declarator(decl: Node | None) -> Node | None:
    """Descend through pointer/reference/parenthesized declarators to function_declarator."""
    cur = decl
    while cur is not None:
        if cur.type == "function_declarator":
            return cur
        inner = cur.child_by_field_name("declarator")
        if inner is None:
            break
        cur = inner
    return None


def _extract_func_name(func_decl: Node, source: bytes) -> tuple[str | None, str | None]:
    """Return (owner_class_or_None, func_name) from a function_declarator."""
    name_node = func_decl.child_by_field_name("declarator")
    if name_node is None:
        return None, None
    raw = _text(name_node, source).strip()
    # Unwrap C++ qualified name like `Svc::run` or `app::Svc::run`
    if "::" in raw:
        owner_part, meth = raw.rsplit("::", 1)
        owner = _strip_type(owner_part)
        return (owner or None), (meth.strip() or None)
    return None, (raw or None)


class CCppParser(LanguageParser):
    extensions = (".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx")
    lang_name = "c"

    def _parser_for(self, path: str) -> Parser:
        if Path(path).suffix.lower() in _CPP_EXTS:
            return Parser(_CPP_LANGUAGE)
        return Parser(_C_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        parser = self._parser_for(path)
        tree = parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "preproc_include":
                self._emit_include(node, source, pf)
                return parent
            if t == "preproc_function_def":
                self._emit_macro(node, source, parent, pf)
                return parent
            if t == "namespace_definition":
                return self._emit_namespace(node, source, parent, pf)
            if t == "struct_specifier":
                return self._emit_type(node, source, parent, pf, "struct")
            if t == "class_specifier":
                return self._emit_type(node, source, parent, pf, "class")
            if t == "enum_specifier":
                return self._emit_type(node, source, parent, pf, "enum")
            if t == "type_definition":
                self._emit_typedef(node, source, parent, pf)
                return parent
            if t == "function_definition":
                return self._emit_func(node, source, parent, pf, is_proto=False)
            if t == "declaration":
                func_decl = _unwrap_func_declarator(node.child_by_field_name("declarator"))
                if func_decl is not None:
                    self._emit_func(node, source, parent, pf, is_proto=True)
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

    def _header(self, node: Node, source: bytes, body_field: str = "body") -> str:
        body = node.child_by_field_name(body_field)
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{;").strip()

    def _emit_include(self, node: Node, source: bytes, out: ParsedFile) -> None:
        path_node = node.child_by_field_name("path")
        if path_node is None:
            return
        raw = _text(path_node, source).strip().strip('"<>')
        if raw:
            out.imports.append(
                RawImport(module=raw, names=[], line=node.start_point[0] + 1)
            )

    def _emit_macro(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return
        name = _text(name_node, source).strip()
        ls, le, cs, ce = self._span(node)
        sig = " ".join(_text(node, source).splitlines()[0].split()).strip()
        out.symbols.append(
            RawSymbol(name, "macro", ls, le, cs, ce, parent, sig, _doc_comment(node, source))
        )

    def _emit_namespace(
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
                "module",
                ls,
                le,
                cs,
                ce,
                parent,
                self._header(node, source, "body"),
                _doc_comment(node, source),
            )
        )
        return name

    def _emit_type(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile, kind: str
    ):
        # Ignore forward references without a body (e.g. `struct User *p;`)
        body = node.child_by_field_name("body")
        name_node = node.child_by_field_name("name")
        if body is None or name_node is None:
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
                self._header(node, source, "body"),
                _doc_comment(node, source),
            )
        )
        # C++ base_class_clause
        for c in node.named_children:
            if c.type == "base_class_clause":
                bases: list[str] = []
                for child in c.named_children:
                    if child.type in ("type_identifier", "qualified_identifier", "template_type"):
                        b = _strip_type(_text(child, source))
                        if b and b not in bases:
                            bases.append(b)
                if bases:
                    out.inherits.append(
                        RawInherit(subtype=name, supertypes=bases, kind="extends", line=ls)
                    )
        return name

    def _emit_typedef(
        self, node: Node, source: bytes, parent: str | None, out: ParsedFile
    ) -> None:
        decl = node.child_by_field_name("declarator")
        if decl is None:
            return
        name = _text(decl, source).strip().lstrip("*")
        if not name or "(" in name:
            return
        ls, le, cs, ce = self._span(node)
        sig = " ".join(_text(node, source).split()).rstrip(";").strip()
        out.symbols.append(
            RawSymbol(name, "type", ls, le, cs, ce, parent, sig, _doc_comment(node, source))
        )

    def _emit_func(
        self,
        node: Node,
        source: bytes,
        parent: str | None,
        out: ParsedFile,
        is_proto: bool,
    ):
        func_decl = _unwrap_func_declarator(node.child_by_field_name("declarator"))
        if func_decl is None:
            return parent
        owner, name = _extract_func_name(func_decl, source)
        if not name:
            return parent
        sym_parent = owner or parent
        kind = "method" if owner else ("method" if parent and node.parent is not None and node.parent.type == "field_declaration_list" else "function")
        ls, le, cs, ce = self._span(node)
        sig = self._header(node, source, "body") if not is_proto else " ".join(_text(node, source).split()).rstrip(";").strip()
        out.symbols.append(
            RawSymbol(name, kind, ls, le, cs, ce, sym_parent, sig, _doc_comment(node, source))
        )
        return name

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
