"""HTTP route harvesting + path normalization for the cross-stack bridge (F1).

Two concerns live here:

1. `normalize_path(raw)` — canonicalize a URL/route string so a frontend client
   call and a backend route definition compare equal despite cosmetic differences:
     - strip scheme + host (http://host:8080/api/x -> /api/x)
     - strip query string and fragment (/x?a=1#f -> /x)
     - collapse duplicate slashes, ensure a single leading slash, drop trailing slash
     - turn path params into a single wildcard token '*':
         Java/Spring   {id}          -> *
         Express/Nest  :id           -> *
         C#/JS interp  {0} ${x} #{x} -> *
     - optionally strip a leading /api segment (matched leniently at compare time)

2. Harvesters that pull routes/calls out of a tree-sitter tree:
     - `harvest_java_routes`  — @GetMapping/@PostMapping/... + class-level @RequestMapping
     - `harvest_csharp_calls` — PostRequest/GetRequest/... with a string-literal URL
     - `harvest_js_calls`     — axios.get/post/..., fetch(...), $.ajax/$.get/$.post

The harvesters are intentionally forgiving: HTTP wiring is written many ways, so we
prefer catching the common 90% (string-literal paths) over brittle full resolution.
Interpolated/base-url-composed paths degrade to a wildcard rather than being dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..parsers.base import RawHttp

# ---------------------------------------------------------------------------
# Path normalization
# ---------------------------------------------------------------------------

_SCHEME_HOST_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]+")
_PARAM_BRACE_RE = re.compile(r"\{[^}/]*\}")      # {id}, {0}, {x}
_PARAM_COLON_RE = re.compile(r":[A-Za-z_][A-Za-z0-9_]*")  # :id
_PARAM_INTERP_RE = re.compile(r"\$\{[^}]*\}|#\{[^}]*\}|%[sdv]")  # ${x} #{x} %s %d
_MULTISLASH_RE = re.compile(r"/{2,}")


def normalize_path(raw: str) -> str:
    """Canonicalize a route/URL string for cross-side matching. Returns e.g. '/x/*/y'."""
    if raw is None:
        return ""
    s = raw.strip().strip("'\"` ")
    if not s:
        return ""
    # strip scheme+host
    s = _SCHEME_HOST_RE.sub("", s)
    # strip query/fragment
    s = s.split("?", 1)[0].split("#", 1)[0]
    # normalize path params to '*'
    s = _PARAM_INTERP_RE.sub("*", s)
    s = _PARAM_BRACE_RE.sub("*", s)
    s = _PARAM_COLON_RE.sub("*", s)
    # collapse slashes, ensure leading slash, drop trailing slash
    s = _MULTISLASH_RE.sub("/", s)
    if not s.startswith("/"):
        s = "/" + s
    if len(s) > 1:
        s = s.rstrip("/")
    return s or "/"


def strip_api_prefix(norm: str) -> str:
    """Drop a leading '/api' (or '/api/vN') segment for lenient matching."""
    m = re.match(r"^/api(?:/v\d+)?(/.*)?$", norm)
    if m:
        rest = m.group(1) or "/"
        return rest
    return norm


def match_keys(norm: str) -> set[str]:
    """Set of keys a normalized path can match on: itself + api-stripped variant."""
    keys = {norm}
    stripped = strip_api_prefix(norm)
    if stripped:
        keys.add(stripped)
    return keys


def join_paths(base: str, sub: str) -> str:
    """Concatenate a class-level base path and a method-level path (either may be empty)."""
    base = (base or "").strip().strip("'\"` ")
    sub = (sub or "").strip().strip("'\"` ")
    if not base and not sub:
        return ""
    if not base:
        return sub
    if not sub:
        return base
    return base.rstrip("/") + "/" + sub.lstrip("/")


# ---------------------------------------------------------------------------
# Tree-sitter harvesters
# ---------------------------------------------------------------------------

_JAVA_VERB_ANNOS = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH",
}
# @RequestMapping(method = RequestMethod.POST) -> verb from method attr; else ANY.
_JAVA_REQMETHOD_RE = re.compile(r"RequestMethod\.(GET|POST|PUT|DELETE|PATCH)", re.I)


def _txt(node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


_STRING_NODE_TYPES = (
    "string_literal", "string", "interpolated_string_expression",
    "verbatim_string_literal", "raw_string_literal", "template_string",
    "interpolated_verbatim_string_text", "string_content",
)


def _first_string_literal(node, source: bytes) -> str | None:
    """Find the URL string under a node.

    Collects every string literal (incl. C# interpolated $"..." and verbatim @"..."),
    then prefers the FIRST (leftmost, by byte offset) one that looks like a URL/path;
    if none looks like a path, falls back to the first string. This makes
    PostRequest($"/api/x/{id}", dto) reliably pick the URL, not the DTO — regardless of
    tree-walk order.
    """
    found: list = []
    stack = [node]
    while stack:
        n = stack.pop()
        if n.type in _STRING_NODE_TYPES:
            found.append((n.start_byte, _unquote(_txt(n, source))))
            continue  # don't descend into the string's own parts
        stack.extend(n.named_children)
    if not found:
        return None
    found.sort(key=lambda t: t[0])
    for _, s in found:
        if _looks_like_path(s):
            return s
    return found[0][1]


def _unquote(s: str) -> str:
    s = s.strip()
    for q in ('"""', "'''"):
        if s.startswith(q) and s.endswith(q) and len(s) >= 2 * len(q):
            return s[len(q):-len(q)]
    if len(s) >= 2 and s[0] in "\"'`@$":
        # handle C# interpolated $"...", verbatim @"...", interpolated-verbatim $@"..."
        # / @$"...", template `...`, plain "..."/'...'
        core = s
        # strip leading $ and @ prefixes in any order ($@ or @$)
        while core and core[0] in "@$":
            core = core[1:]
        if len(core) >= 2 and core[0] in "\"'`" and core[-1] == core[0]:
            return core[1:-1]
    return s


def _anno_name(node, source: bytes) -> str | None:
    """Simple name of an annotation node (marker_annotation / annotation)."""
    n = node.child_by_field_name("name")
    if n is not None:
        return _txt(n, source).split(".")[-1]
    # fallback: first identifier child
    for c in node.named_children:
        if c.type in ("identifier", "scoped_identifier", "type_identifier"):
            return _txt(c, source).split(".")[-1]
    return None


def _anno_args_text(node, source: bytes) -> str:
    args = node.child_by_field_name("arguments")
    return _txt(args, source) if args is not None else ""


def _anno_path(node, source: bytes) -> str | None:
    """Extract the path literal from a mapping annotation's arguments.

    Handles @PostMapping("/x"), @PostMapping(value="/x"), @PostMapping(path="/x").
    """
    return _first_string_literal(node, source)


@dataclass
class _JavaClassCtx:
    base_path: str
    is_controller: bool


def harvest_java_routes(root, source: bytes, method_parent_of: dict) -> list[RawHttp]:
    """Harvest Spring MVC routes from a Java tree.

    method_parent_of: maps a method node's id() -> enclosing method/class name string
    (the parser already tracks enclosing symbol via iter_tree; we recompute here by
    walking, since annotations sit as siblings/modifiers of the method declaration).

    Strategy: find class_declarations, read their class-level @RequestMapping base
    path, then for each method_declaration inside, read verb annotations and join the
    class base + method path. Method name = the handler symbol to anchor to.
    """
    out: list[RawHttp] = []

    def class_base_and_flag(class_node) -> _JavaClassCtx:
        base = ""
        is_ctrl = False
        modifiers = _find_child(class_node, "modifiers")
        if modifiers is not None:
            for anno in _iter_annotations(modifiers):
                nm = _anno_name(anno, source)
                if nm in ("RestController", "Controller"):
                    is_ctrl = True
                if nm == "RequestMapping":
                    p = _anno_path(anno, source)
                    if p:
                        base = p
        return _JavaClassCtx(base_path=base, is_controller=is_ctrl)

    def handle_method(method_node, class_ctx: _JavaClassCtx) -> None:
        name_node = method_node.child_by_field_name("name")
        method_name = _txt(name_node, source) if name_node is not None else None
        modifiers = _find_child(method_node, "modifiers")
        if modifiers is None:
            return
        for anno in _iter_annotations(modifiers):
            nm = _anno_name(anno, source)
            if nm in _JAVA_VERB_ANNOS:
                verb = _JAVA_VERB_ANNOS[nm]
                sub = _anno_path(anno, source) or ""
                full = join_paths(class_ctx.base_path, sub)
                out.append(RawHttp(role="server", verb=verb, raw_path=full or "/",
                                   line=method_node.start_point[0] + 1,
                                   enclosing_symbol=method_name))
            elif nm == "RequestMapping":
                args = _anno_args_text(anno, source)
                m = _JAVA_REQMETHOD_RE.search(args)
                verb = m.group(1).upper() if m else "ANY"
                sub = _anno_path(anno, source) or ""
                full = join_paths(class_ctx.base_path, sub)
                out.append(RawHttp(role="server", verb=verb, raw_path=full or "/",
                                   line=method_node.start_point[0] + 1,
                                   enclosing_symbol=method_name))

    # walk classes
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type in ("class_declaration", "record_declaration"):
            ctx = class_base_and_flag(n)
            body = n.child_by_field_name("body")
            if body is not None:
                for member in body.named_children:
                    if member.type in ("method_declaration",):
                        handle_method(member, ctx)
        stack.extend(n.named_children)
    return out


def _find_child(node, type_name: str):
    for c in node.children:
        if c.type == type_name:
            return c
    return None


def _iter_annotations(modifiers_node):
    for c in modifiers_node.children:
        if c.type in ("annotation", "marker_annotation"):
            yield c


# --- C# client calls ---

_CSHARP_CALL_VERBS = {
    "getrequest": "GET", "postrequest": "POST", "putrequest": "PUT",
    "deleterequest": "DELETE", "patchrequest": "PATCH",
    "getasync": "GET", "postasync": "POST", "putasync": "PUT",
    "deleteasync": "DELETE", "patchasync": "PATCH",
    "getstringasync": "GET", "getfromjsonasync": "GET",
    "postasjsonasync": "POST", "putasjsonasync": "PUT",
}


def harvest_csharp_calls(root, source: bytes, enclosing_of) -> list[RawHttp]:
    """Harvest C# HTTP client calls: <x>.PostRequest("/url", ...), HttpClient.GetAsync(...).

    enclosing_of(node) -> enclosing method name string or None.
    """
    out: list[RawHttp] = []
    stack = [(root, None)]
    # We walk with a manual enclosing-name stack mirroring the parser's notion.
    walk_stack = [root]
    # Build a simple map: for each invocation, find the nearest ancestor method name.
    # Easier: do a recursive-ish pass tracking current method via iter with parent.
    _walk_with_method(root, source, None, out, _CSHARP_CALL_VERBS, csharp=True)
    # ALSO harvest ASP.NET MVC controller actions as SERVER routes (F3-gap fix). This
    # lets a frontend AJAX call to /{Controller}/{Action} link to the controller action
    # via the same HTTP bridge, capturing the internal FE tier (JS -> MVC controller).
    out.extend(harvest_csharp_mvc_actions(root, source))
    return out


# C# MVC / Web API HTTP verb attributes on controller actions.
_CSHARP_HTTP_ATTRS = {
    "httpget": "GET", "httppost": "POST", "httpput": "PUT",
    "httpdelete": "DELETE", "httppatch": "PATCH",
}


def harvest_csharp_mvc_actions(root, source: bytes) -> list[RawHttp]:
    """Harvest ASP.NET MVC/Web API controller actions as server routes.

    A class named `<Name>Controller` (or `[ApiController]`/`: Controller`) exposes its
    public methods as actions. The conventional route is /{Name}/{ActionName} (Name =
    controller class name minus the 'Controller' suffix). The verb comes from an
    [HttpGet]/[HttpPost]/... attribute if present, else ANY (MVC allows both by default).
    An explicit [Route("...")] on the action overrides the action-name segment.

    Emits role='server' so the existing bridge links frontend AJAX calls to these.
    Note: partial classes (partial class CaseController) are common in this codebase —
    each partial still ends in 'Controller', so detection works per-file.
    """
    out: list[RawHttp] = []
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type in ("class_declaration",):
            name_node = n.child_by_field_name("name")
            cls_name = _txt(name_node, source) if name_node is not None else ""
            if cls_name.endswith("Controller") and len(cls_name) > len("Controller"):
                controller_seg = cls_name[: -len("Controller")]
                body = n.child_by_field_name("body")
                if body is not None:
                    for member in body.named_children:
                        if member.type == "method_declaration":
                            _emit_mvc_action(member, source, controller_seg, out)
        stack.extend(n.named_children)
    return out


def _emit_mvc_action(method_node, source: bytes, controller_seg: str,
                     out: list[RawHttp]) -> None:
    mname_node = method_node.child_by_field_name("name")
    action = _txt(mname_node, source) if mname_node is not None else None
    if not action:
        return
    # only public methods are actions; skip if an explicit non-public modifier present
    modifiers_text = ""
    for c in method_node.children:
        if c.type == "modifier":
            modifiers_text += _txt(c, source) + " "
    if "private" in modifiers_text or "protected" in modifiers_text or "internal" in modifiers_text:
        return

    verb = "ANY"
    route_override = None
    for attr_name, attr_args in _iter_csharp_attributes(method_node, source):
        low = attr_name.lower()
        if low in _CSHARP_HTTP_ATTRS:
            verb = _CSHARP_HTTP_ATTRS[low]
            # [HttpPost("custom")] can carry a route too
            lit = _first_literal_in_text(attr_args)
            if lit:
                route_override = lit
        elif low == "route":
            lit = _first_literal_in_text(attr_args)
            if lit:
                route_override = lit
        elif low in ("nonaction",):
            return  # explicitly not an action

    if route_override:
        raw = route_override if route_override.startswith("/") else f"/{controller_seg}/{route_override}"
    else:
        raw = f"/{controller_seg}/{action}"
    out.append(RawHttp(role="server", verb=verb, raw_path=raw,
                       line=method_node.start_point[0] + 1,
                       enclosing_symbol=action))


def _iter_csharp_attributes(method_node, source: bytes):
    """Yield (attr_name, attr_args_text) for each C# attribute on a method.

    C# attributes sit in `attribute_list` nodes that precede the method (as children of
    the method_declaration in tree-sitter-c-sharp).
    """
    for c in method_node.children:
        if c.type == "attribute_list":
            for attr in c.named_children:
                if attr.type == "attribute":
                    nm_node = attr.child_by_field_name("name")
                    nm = _txt(nm_node, source) if nm_node is not None else ""
                    nm = nm.split(".")[-1]
                    args = attr.child_by_field_name("arguments")
                    args_text = _txt(args, source) if args is not None else ""
                    yield nm, args_text


def _first_literal_in_text(text: str) -> str | None:
    """Pull the first quoted string literal out of raw attribute-arg text."""
    if not text:
        return None
    m = re.search(r'"([^"]*)"', text)
    return m.group(1) if m else None


# --- JS/TS client calls ---

_JS_MEMBER_VERBS = {
    "get": "GET", "post": "POST", "put": "PUT", "delete": "DELETE", "patch": "PATCH",
}


def harvest_js_calls(root, source: bytes) -> list[RawHttp]:
    """Harvest JS/TS HTTP client calls: axios.get(...), fetch(...), $.post(...), api.post(...)."""
    out: list[RawHttp] = []
    _walk_with_method(root, source, None, out, _JS_MEMBER_VERBS, csharp=False)
    return out


def _method_name_of(node, source: bytes, csharp: bool) -> str | None:
    if csharp:
        if node.type in ("method_declaration", "constructor_declaration",
                         "local_function_statement"):
            n = node.child_by_field_name("name")
            return _txt(n, source) if n is not None else None
    else:
        if node.type in ("function_declaration", "method_definition",
                         "generator_function_declaration"):
            n = node.child_by_field_name("name")
            return _txt(n, source) if n is not None else None
        if node.type in ("variable_declarator",):
            # const foo = () => {...}
            n = node.child_by_field_name("name")
            val = node.child_by_field_name("value")
            if n is not None and val is not None and val.type in (
                    "arrow_function", "function_expression", "function"):
                return _txt(n, source)
    return None


def _walk_with_method(root, source: bytes, enclosing: str | None,
                      out: list[RawHttp], verb_map: dict, *, csharp: bool) -> None:
    """Iterative pre-order walk tracking the nearest enclosing method name."""
    stack = [(root, enclosing)]
    while stack:
        node, encl = stack.pop()
        mname = _method_name_of(node, source, csharp)
        cur = mname or encl
        if node.type in ("invocation_expression", "call_expression"):
            hit = _extract_http_call(node, source, cur, verb_map, csharp=csharp)
            if hit is not None:
                out.append(hit)
        for i in range(len(node.named_children) - 1, -1, -1):
            stack.append((node.named_children[i], cur))


def _member_name(fn_text: str) -> str:
    """Extract the invoked member's simple name from an invocation target's text.

    Handles fluent chains and C# generic method calls:
      _client.Set(a,b).PostRequest<Attachment, ChecklistItem>  -> PostRequest
      axios.post                                                -> post
      $.post                                                    -> post
      fetch                                                     -> fetch
    Strips a trailing balanced <...> generic arg list, then takes the last dotted
    segment (ignoring any parens inside earlier segments of the chain).
    """
    s = (fn_text or "").strip()
    # remove a trailing generic type-argument list: PostRequest<A, B> -> PostRequest
    if s.endswith(">"):
        depth = 0
        cut = None
        for i in range(len(s) - 1, -1, -1):
            c = s[i]
            if c == ">":
                depth += 1
            elif c == "<":
                depth -= 1
                if depth == 0:
                    cut = i
                    break
        if cut is not None:
            s = s[:cut]
    # last dotted segment; guard against parens from an earlier chain link
    # (e.g. ".Set(a,b).PostRequest" -> take text after the final '.').
    last = s.split(".")[-1]
    last = last.split("(")[0].strip()
    return last


def _extract_http_call(node, source: bytes, enclosing: str | None,
                       verb_map: dict, *, csharp: bool) -> RawHttp | None:
    """If an invocation looks like an HTTP client call with a literal URL, return RawHttp."""
    if csharp:
        fn = node.child_by_field_name("function")
    else:
        fn = node.child_by_field_name("function")
    if fn is None:
        return None
    fn_text = _txt(fn, source)
    # last member of the invocation target. Strip generic type args so a C# call like
    #   _client.Set(...).PostRequest<Attachment, ChecklistItem>(...)
    # yields member 'PostRequest' (the <...> suffix and any parens are removed).
    member = _member_name(fn_text)
    member_l = member.lower()

    verb: str | None = None
    # fetch(url, {method:'POST'}) special case (JS)
    if not csharp and member_l == "fetch":
        verb = "ANY"
    elif member_l in verb_map:
        verb = verb_map[member_l]
    elif member_l in ("ajax", "request", "send", "sendrequest", "callapi", "call"):
        verb = "ANY"
    if verb is None:
        return None

    # find the URL: first path-looking string argument (handles $"...{id}..." too)
    args = node.child_by_field_name("arguments")
    if args is None:
        return None
    url = _first_string_literal(args, source)
    if not url:
        # no string arg at all -> can't determine a path; skip (avoid false positives)
        return None
    if not _looks_like_path(url):
        return None
    return RawHttp(role="client", verb=verb, raw_path=url,
                   line=node.start_point[0] + 1, enclosing_symbol=enclosing)


def _looks_like_path(s: str) -> bool:
    """Heuristic: a URL/path literal (starts with / or http, or contains /api or a slash)."""
    if not s:
        return False
    s = s.strip()
    if s == "*":
        return True
    if s.startswith(("/", "http://", "https://")):
        return True
    # relative path with a slash and no spaces
    if "/" in s and " " not in s and "." not in s.split("/")[0]:
        return True
    return False
