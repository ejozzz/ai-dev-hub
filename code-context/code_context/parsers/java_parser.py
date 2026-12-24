"""Java tree-sitter parser (spec §5). Direct traversal for stability.

Extracts classes, interfaces, enums, methods, constructors, imports, and calls.
"""

from __future__ import annotations

import tree_sitter_java as tsjava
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

_JAVA_LANGUAGE = Language(tsjava.language())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _type_names(node: Node, source: bytes) -> list[str]:
    """Collect simple type names under an inheritance clause node (generics stripped).

    Walks the subtree for type_identifier / scoped_type_identifier / generic_type,
    taking the base name (last dotted segment, before any '<'). Deduped, order kept.
    """
    names: list[str] = []
    seen: set[str] = set()
    stack = [node]
    while stack:
        n = stack.pop()
        if n.type in ("type_identifier", "scoped_type_identifier"):
            raw = _text(n, source).split("<")[0].strip()
            simple = raw.split(".")[-1]
            if simple and simple not in seen:
                seen.add(simple)
                names.append(simple)
            # don't descend into a resolved type name
            continue
        if n.type == "generic_type":
            # base type is the first child; args are nested types we ignore
            base = n.child_by_field_name("name") or (n.named_children[0] if n.named_children else None)
            if base is not None:
                raw = _text(base, source).split("<")[0].strip()
                simple = raw.split(".")[-1]
                if simple and simple not in seen:
                    seen.add(simple)
                    names.append(simple)
            continue
        for c in reversed(n.named_children):
            stack.append(c)
    return names


class JavaParser(LanguageParser):
    extensions = (".java",)
    lang_name = "java"

    def __init__(self) -> None:
        self._parser = Parser(_JAVA_LANGUAGE)

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        tree = self._parser.parse(source)
        root = tree.root_node
        pf = ParsedFile()
        top = root.named_children
        err = sum(1 for c in top if c.type == "ERROR")
        pf.error_ratio = (err / len(top)) if top else 0.0

        def visit(node: Node, parent: str | None):
            t = node.type
            if t in ("class_declaration", "record_declaration"):
                return self._emit_type(node, source, parent, pf, "class")
            if t == "interface_declaration":
                return self._emit_type(node, source, parent, pf, "interface")
            if t == "enum_declaration":
                return self._emit_type(node, source, parent, pf, "enum")
            if t == "annotation_type_declaration":
                return self._emit_type(node, source, parent, pf, "interface")
            if t in ("method_declaration", "constructor_declaration"):
                return self._emit_method(node, source, parent, pf, "method")
            if t == "import_declaration":
                self._emit_import(node, source, pf)
                return parent
            if t == "method_invocation":
                self._emit_call(node, source, parent, pf)
                return parent
            if t == "object_creation_expression":
                self._emit_new(node, source, parent, pf)
                return parent
            return parent

        iter_tree(root, visit)

        # F1: harvest Spring MVC HTTP routes (@GetMapping/@PostMapping/@RequestMapping)
        try:
            from ..indexing.http_routes import harvest_java_routes
            pf.https.extend(harvest_java_routes(root, source, {}))
        except Exception:  # noqa: BLE001 — harvesting must never break parsing
            pass

        return pf

    def _name(self, node: Node) -> str | None:
        n = node.child_by_field_name("name")
        return n.text.decode("utf-8") if n is not None else None

    def _span(self, node: Node):
        return (node.start_point[0] + 1, node.end_point[0] + 1,
                node.start_point[1], node.end_point[1])

    def _signature(self, node: Node, source: bytes, body_field: str) -> str:
        body = node.child_by_field_name(body_field)
        end = body.start_byte if body is not None else node.end_byte
        header = source[node.start_byte:end].decode("utf-8", errors="replace")
        return " ".join(header.split()).rstrip("{").strip()

    def _javadoc(self, node: Node, source: bytes) -> str | None:
        # a block comment immediately preceding the declaration
        prev = node.prev_named_sibling
        if prev is not None and prev.type in ("block_comment", "comment"):
            txt = _text(prev, source)
            if txt.startswith("/**"):
                return txt.strip("/*").strip()
        return None

    def _emit_type(self, node: Node, source: bytes, parent: str | None,
                   out: ParsedFile, kind: str):
        name = self._name(node)
        if name is None:
            return parent
        ls, le, cs, ce = self._span(node)
        out.symbols.append(RawSymbol(
            name, kind, ls, le, cs, ce, parent,
            self._signature(node, source, "body"), self._javadoc(node, source)))
        self._emit_inherits(node, source, name, out)
        return name  # body is a descendant; iter_tree walks it with this parent

    def _emit_inherits(self, node: Node, source: bytes, name: str, out: ParsedFile) -> None:
        """F2: harvest `extends`/`implements` for a Java type.

        class Foo extends Bar implements A, B  ->
          extends: Foo->Bar ; implements: Foo->A, Foo->B
        interface I extends J -> extends: I->J
        """
        line = node.start_point[0] + 1
        # superclass: field 'superclass' -> node whose type child is the parent type
        superc = node.child_by_field_name("superclass")
        if superc is not None:
            for t in _type_names(superc, source):
                out.inherits.append(RawInherit(subtype=name, supertypes=[t],
                                               kind="extends", line=line))
        # interfaces: field 'interfaces' (super_interfaces -> type_list)
        interf = node.child_by_field_name("interfaces")
        if interf is not None:
            names = _type_names(interf, source)
            if names:
                out.inherits.append(RawInherit(subtype=name, supertypes=names,
                                               kind="implements", line=line))
        # interface extends interface: 'interface_declaration' uses field
        # 'extends_interfaces' in some grammars; fall back to scanning extends_interfaces.
        ext_if = node.child_by_field_name("extends_interfaces")
        if ext_if is not None:
            names = _type_names(ext_if, source)
            if names:
                out.inherits.append(RawInherit(subtype=name, supertypes=names,
                                               kind="extends", line=line))

    def _emit_method(self, node: Node, source: bytes, parent: str | None,
                     out: ParsedFile, kind: str):
        name = self._name(node)
        if name is None:
            return parent
        ls, le, cs, ce = self._span(node)
        out.symbols.append(RawSymbol(
            name, kind if parent else "function", ls, le, cs, ce, parent,
            self._signature(node, source, "body"), self._javadoc(node, source)))
        return name

    def _emit_import(self, node: Node, source: bytes, out: ParsedFile) -> None:
        # import a.b.C;  or  import a.b.*;  or  import static a.b.C.m;
        ident = None
        for c in node.named_children:
            if c.type in ("scoped_identifier", "identifier"):
                ident = c
        if ident is None:
            return
        full = _text(ident, source)
        parts = full.rsplit(".", 1)
        module = parts[0] if len(parts) == 2 else full
        name = parts[1] if len(parts) == 2 else ""
        out.imports.append(RawImport(module=module, names=[name] if name and name != "*" else [],
                                     line=node.start_point[0] + 1))

    def _emit_call(self, node: Node, source: bytes, parent: str | None, out: ParsedFile) -> None:
        # method_invocation has optional object + name field
        name_node = node.child_by_field_name("name")
        obj = node.child_by_field_name("object")
        if name_node is None:
            return
        callee = name_node.text.decode("utf-8")
        if obj is not None:
            callee = f"{_text(obj, source)}.{callee}"
        out.calls.append(RawCall(callee_text=callee, line=node.start_point[0] + 1,
                                 enclosing_symbol=parent))

    def _emit_new(self, node: Node, source: bytes, parent: str | None, out: ParsedFile) -> None:
        # object_creation_expression: new Type(...)
        type_node = node.child_by_field_name("type")
        if type_node is None:
            return
        callee = _text(type_node, source).split("<")[0].strip()
        out.calls.append(RawCall(callee_text=callee, line=node.start_point[0] + 1,
                                 enclosing_symbol=parent))
