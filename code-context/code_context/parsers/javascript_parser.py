"""JavaScript/TypeScript tree-sitter parser (spec §5).

One parser class covers .js/.jsx/.mjs/.cjs (javascript grammar) and .ts/.tsx
(typescript / tsx grammars). Uses direct traversal for stability.
"""

from __future__ import annotations

import tree_sitter_javascript as tsjs
import tree_sitter_typescript as tsts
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

_JS_LANGUAGE = Language(tsjs.language())
_TS_LANGUAGE = Language(tsts.language_typescript())
_TSX_LANGUAGE = Language(tsts.language_tsx())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _heritage_names(clause: Node, source: bytes) -> list[str]:
    """Simple type names in an extends_clause / implements_clause (generics stripped)."""
    names: list[str] = []
    seen: set[str] = set()
    for c in clause.named_children:
        if c.type in ("identifier", "type_identifier", "generic_type",
                      "member_expression", "nested_type_identifier"):
            raw = _text(c, source).split("<")[0].strip()
            simple = raw.split(".")[-1]
            if simple and simple not in seen:
                seen.add(simple)
                names.append(simple)
    return names


class JavaScriptParser(LanguageParser):
    extensions = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
    lang_name = "javascript"  # 'typescript' set per-file in registry mapping

    def _parser_for(self, path: str) -> tuple[Parser, str]:
        lower = path.lower()
        if lower.endswith((".ts", ".mts", ".cts")):
            return Parser(_TS_LANGUAGE), "typescript"
        if lower.endswith(".tsx"):
            return Parser(_TSX_LANGUAGE), "typescript"
        return Parser(_JS_LANGUAGE), "javascript"

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        parser, _ = self._parser_for(path)
        tree = parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t == "function_declaration":
                return self._emit_func(node, source, parent, pf, "function")
            if t == "class_declaration":
                return self._emit_class(node, source, parent, pf)
            if t == "interface_declaration":
                self._emit_named(node, source, parent, pf, "interface")
                return parent
            if t == "method_definition":
                return self._emit_method(node, source, parent, pf)
            if t == "variable_declarator":
                return self._emit_declarator(node, source, parent, pf)
            if t == "import_statement":
                self._emit_import(node, source, pf)
                return parent
            if t == "call_expression":
                self._emit_call(node, source, parent, pf)
                return parent
            return parent

        iter_tree(root, visit)

        # F1: harvest JS/TS HTTP client calls (axios.get/post, fetch, $.ajax, api.post)
        try:
            from ..indexing.http_routes import harvest_js_calls
            pf.https.extend(harvest_js_calls(root, source))
        except Exception:  # noqa: BLE001 — harvesting must never break parsing
            pass

        return pf

    def _name_field(self, node: Node) -> str | None:
        n = node.child_by_field_name("name")
        return n.text.decode("utf-8") if n is not None else None

    def _span(self, node: Node) -> tuple[int, int, int, int]:
        return (
            node.start_point[0] + 1,
            node.end_point[0] + 1,
            node.start_point[1],
            node.end_point[1],
        )

    def _signature(self, node: Node, source: bytes) -> str:
        body = node.child_by_field_name("body")
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte : end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{").strip()

    def _emit_func(self, node: Node, source: bytes, parent: str | None, out: ParsedFile, kind: str) -> None:
        name = self._name_field(node)
        if name is None:
            return
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(name, kind, ls, le, cs, ce, parent, self._signature(node, source), None)
        )
        return name  # children walked by iter_tree with this as parent

    def _emit_named(self, node: Node, source: bytes, parent: str | None, out: ParsedFile, kind: str) -> None:
        name = self._name_field(node)
        if name is None:
            return
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(name, kind, ls, le, cs, ce, parent, self._signature(node, source), None)
        )

    def _emit_class(self, node: Node, source: bytes, parent: str | None, out: ParsedFile):
        name = self._name_field(node)
        if name is None:
            return parent
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(name, "class", ls, le, cs, ce, parent, self._signature(node, source), None)
        )
        self._emit_inherits(node, source, name, out)
        return name

    def _emit_inherits(self, node: Node, source: bytes, name: str, out: ParsedFile) -> None:
        """F2: harvest `extends`/`implements` for a TS/JS class.

        class B extends Base implements IFoo, IBar ->
          extends: B->Base ; implements: B->IFoo, B->IBar
        The heritage sits in a class_heritage node (extends_clause / implements_clause).
        """
        line = node.start_point[0] + 1
        heritage = None
        for c in node.named_children:
            if c.type == "class_heritage":
                heritage = c
                break
        if heritage is None:
            return
        for clause in heritage.named_children:
            if clause.type == "extends_clause":
                for t in _heritage_names(clause, source):
                    out.inherits.append(RawInherit(subtype=name, supertypes=[t],
                                                   kind="extends", line=line))
            elif clause.type == "implements_clause":
                names = _heritage_names(clause, source)
                if names:
                    out.inherits.append(RawInherit(subtype=name, supertypes=names,
                                                   kind="implements", line=line))

    def _emit_method(self, node: Node, source: bytes, parent: str | None, out: ParsedFile):
        name = self._name_field(node)
        if name is None:
            return parent
        ls, le, cs, ce = self._span(node)
        out.symbols.append(
            RawSymbol(name, "method", ls, le, cs, ce, parent, self._signature(node, source), None)
        )
        return name

    def _emit_declarator(self, decl: Node, source: bytes, parent: str | None, out: ParsedFile):
        """A `const foo = () => {...}` declarator becomes a function symbol; its body
        (a descendant) is walked by iter_tree with `foo` as parent."""
        name_node = decl.child_by_field_name("name")
        value = decl.child_by_field_name("value")
        if name_node is None:
            return parent
        name = name_node.text.decode("utf-8")
        if value is not None and value.type in ("arrow_function", "function_expression", "function"):
            ls, le, cs, ce = self._span(decl)
            out.symbols.append(
                RawSymbol(name, "function", ls, le, cs, ce, parent,
                          self._signature(decl, source), None)
            )
            return name
        return parent

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile) -> None:
        src = node.child_by_field_name("source")
        module = _text(src, source).strip("\"'`") if src is not None else ""
        names: list[str] = []
        for c in node.named_children:
            if c.type == "import_clause":
                for spec in c.named_children:
                    if spec.type == "identifier":
                        names.append(spec.text.decode("utf-8"))
                    elif spec.type in ("named_imports",):
                        for imp in spec.named_children:
                            nn = imp.child_by_field_name("name")
                            if nn is not None:
                                names.append(nn.text.decode("utf-8"))
        out.imports.append(RawImport(module=module, names=names, line=node.start_point[0] + 1))

    def _emit_call(self, node: Node, source: bytes, parent: str | None, out: ParsedFile) -> None:
        fn = node.child_by_field_name("function")
        if fn is None:
            return
        callee = _text(fn, source).strip()
        out.calls.append(
            RawCall(callee_text=callee, line=node.start_point[0] + 1, enclosing_symbol=parent)
        )
