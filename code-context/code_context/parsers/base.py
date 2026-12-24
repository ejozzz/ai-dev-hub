"""Parser base contract (spec §5.1)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class RawSymbol:
    name: str
    kind: str
    line_start: int
    line_end: int
    col_start: int
    col_end: int
    parent: str | None          # name of enclosing symbol
    signature: str              # text of header line(s)
    docstring: str | None


@dataclass
class RawImport:
    module: str
    names: list[str]
    line: int


@dataclass
class RawCall:
    callee_text: str            # e.g. "self.helper", "utils.parse"
    line: int
    enclosing_symbol: str | None


@dataclass
class RawInherit:
    """An inheritance/implementation relation for the DI/interface resolver (F2).

    subtype:    simple name of the class/interface declaring the relation.
    supertypes: simple names it extends/implements (generics stripped).
    kind:       'implements' (class -> interface) | 'extends' (class -> class,
                interface -> interface).
    """
    subtype: str
    supertypes: list[str]
    kind: str
    line: int


@dataclass
class RawHttp:
    """An HTTP route (server) or HTTP client call harvested for the cross-stack bridge (F1).

    role='server': a route definition (e.g. Java @PostMapping("/x")).
    role='client': an outbound HTTP call (e.g. C# PostRequest("/x"), JS axios.post).
    enclosing_symbol is the handler/caller method name so it can be linked to a symbol
    row after symbols are written.
    """
    role: str                   # 'server' | 'client'
    verb: str                   # GET|POST|PUT|DELETE|PATCH|ANY (uppercased)
    raw_path: str               # path exactly as written in source
    line: int
    enclosing_symbol: str | None


@dataclass
class ParsedFile:
    symbols: list[RawSymbol] = field(default_factory=list)
    imports: list[RawImport] = field(default_factory=list)
    calls: list[RawCall] = field(default_factory=list)
    https: list[RawHttp] = field(default_factory=list)   # F1: HTTP routes + client calls
    inherits: list[RawInherit] = field(default_factory=list)  # F2: implements/extends
    error_ratio: float = 0.0    # ERROR nodes / top-level nodes (A.6)


class LanguageParser(ABC):
    extensions: tuple[str, ...] = ()
    lang_name: str = ""

    @abstractmethod
    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        ...


def iter_tree(root, visit) -> None:
    """Iterative pre-order traversal of a tree-sitter tree (no Python recursion).

    Deeply nested ASTs (generated code, minified JS, huge expression chains) would
    exhaust Python's recursion limit with a recursive walk. This explicit-stack
    traversal has no such limit regardless of nesting depth.

    `visit(node, parent)` is called for every node and returns the `parent` value to
    pass to that node's children (so parsers can propagate an enclosing-symbol name),
    or the sentinel SKIP_CHILDREN to not descend into that node's subtree.
    """
    # stack holds (node, parent_for_this_node)
    stack = [(root, None)]
    while stack:
        node, parent = stack.pop()
        child_parent = visit(node, parent)
        if child_parent is SKIP_CHILDREN:
            continue
        # push children in reverse so they pop in source order (pre-order)
        children = node.named_children
        for i in range(len(children) - 1, -1, -1):
            stack.append((children[i], child_parent))


class _SkipChildren:
    __slots__ = ()


SKIP_CHILDREN = _SkipChildren()
