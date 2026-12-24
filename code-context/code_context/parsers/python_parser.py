"""Python tree-sitter parser (spec §5).

Uses direct tree traversal (stable across grammar versions) to extract symbols,
imports, and calls. Produces a ParsedFile.
"""

from __future__ import annotations

import tree_sitter_python as tspython
from tree_sitter import Language, Node, Parser

from .base import LanguageParser, ParsedFile, RawCall, RawImport, RawSymbol, iter_tree

_PY_LANGUAGE = Language(tspython.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _first_line(text: str) -> str:
    return text.splitlines()[0].strip() if text else ""


def _docstring(body: Node | None, source: bytes) -> str | None:
    if body is None:
        return None
    for child in body.named_children:
        if child.type == "expression_statement":
            inner = child.named_children[0] if child.named_children else None
            if inner is not None and inner.type == "string":
                raw = _text(inner, source)
                return raw.strip("\"'")
        break  # only the first statement can be a docstring
    return None


class PythonParser(LanguageParser):
    extensions = (".py", ".pyi")
    lang_name = "python"

    def __init__(self) -> None:
        self._parser = Parser(_PY_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()

        # Error ratio over top-level statements (A.6).
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR" or c.has_error and c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "function_definition":
                return self._emit_function(node, source, parent, pf)  # returns new parent
            if t == "class_definition":
                return self._emit_class(node, source, parent, pf)
            if t == "import_statement":
                self._emit_import(node, source, pf, from_import=False)
                return parent
            if t == "import_from_statement":
                self._emit_import(node, source, pf, from_import=True)
                return parent
            if t == "call":
                self._emit_call(node, source, parent, pf)
                return parent
            return parent

        iter_tree(root, visit)
        return pf

    def _name_of(self, node: Node) -> str | None:
        n = node.child_by_field_name("name")
        return n.text.decode("utf-8") if n is not None else None

    def _emit_function(self, node: Node, source: bytes, parent: str | None, out: ParsedFile):
        """Emit a function/method symbol; return its name as the parent for children."""
        name = self._name_of(node)
        if name is None:
            return parent
        kind = "method" if parent else "function"
        body = node.child_by_field_name("body")
        out.symbols.append(
            RawSymbol(
                name=name,
                kind=kind,
                line_start=node.start_point[0] + 1,
                line_end=node.end_point[0] + 1,
                col_start=node.start_point[1],
                col_end=node.end_point[1],
                parent=parent,
                signature=self._signature(node, source),
                docstring=_docstring(body, source),
            )
        )
        # children of this node are walked by iter_tree with `name` as their parent
        return name

    def _emit_class(self, node: Node, source: bytes, parent: str | None, out: ParsedFile):
        name = self._name_of(node)
        if name is None:
            return parent
        body = node.child_by_field_name("body")
        out.symbols.append(
            RawSymbol(
                name=name,
                kind="class",
                line_start=node.start_point[0] + 1,
                line_end=node.end_point[0] + 1,
                col_start=node.start_point[1],
                col_end=node.end_point[1],
                parent=parent,
                signature=self._signature(node, source),
                docstring=_docstring(body, source),
            )
        )
        return name

    def _signature(self, node: Node, source: bytes) -> str:
        body = node.child_by_field_name("body")
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte : end].decode("utf-8", errors="replace")
        # collapse to a single logical line
        return " ".join(header.split()).rstrip(":")

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile, *, from_import: bool) -> None:
        line = node.start_point[0] + 1
        if from_import:
            mod_node = node.child_by_field_name("module_name")
            module = _text(mod_node, source) if mod_node is not None else ""
            mod_start = mod_node.start_byte if mod_node is not None else -1
            names: list[str] = []
            for c in node.named_children:
                # compare by byte offset: child_by_field_name returns fresh Node
                # wrappers so identity (`is`) comparison is unreliable.
                if c.start_byte == mod_start:
                    continue
                if c.type in ("dotted_name", "aliased_import"):
                    names.append(_text(c, source).split(" as ")[0].strip())
                elif c.type == "wildcard_import":
                    names.append("*")
            out.imports.append(RawImport(module=module, names=names, line=line))
        else:
            for c in node.named_children:
                if c.type in ("dotted_name", "aliased_import"):
                    mod = _text(c, source).split(" as ")[0].strip()
                    out.imports.append(RawImport(module=mod, names=[], line=line))

    def _emit_call(self, node: Node, source: bytes, parent: str | None, out: ParsedFile) -> None:
        fn = node.child_by_field_name("function")
        if fn is None:
            return
        callee = _text(fn, source).strip()
        out.calls.append(
            RawCall(callee_text=callee, line=node.start_point[0] + 1, enclosing_symbol=parent)
        )
