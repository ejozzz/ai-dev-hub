"""View / template indexer (F3): .cshtml / .razor / .vue / .html / .htm.

These files are markup, not a language with a maintained tree-sitter grammar we ship,
so we extract the few things that matter for flow tracing with a focused regex pass —
deliberately lightweight to avoid adding grammar dependencies (which would bloat the
frozen installer):

  * Interactive UI elements -> `ui_element` symbols (button, a, form, submit input,
    Razor/Blazor components). Named by tag + a label (text / value / id) so they are
    first-class, searchable symbols in SQLite.
  * Action bindings -> HTTP client calls (RawHttp role='client') so a form/ajax URL in
    a view links into the cross-stack HTTP bridge (F1):
       - <form action="/api/x">                 -> client call to /api/x
       - asp-controller/asp-action (Razor tag helpers) -> /Controller/Action
       - @Url.Action("Act","Ctrl"), @Html.Action -> /Ctrl/Act
       - $.post('/api/x') / axios.post('/api/x') / fetch('/api/x') inside <script>
  * Event handlers -> RawCall (onclick="doThing()", @onclick="DoThing", v-on:click)
    so a UI element links to the JS/C# handler symbol via the normal call graph.

Everything is best-effort; a view that doesn't match yields no symbols rather than
erroring. error_ratio is always 0 (regex can't "fail to parse").
"""

from __future__ import annotations

import re

from .base import LanguageParser, ParsedFile, RawCall, RawHttp, RawSymbol

# <script>...</script> body capture (non-greedy; ignores <script src=...> externals
# since those have no inline body). Used to parse inline JS with the real JS parser.
_SCRIPT_RE = re.compile(
    r"<script\b[^>]*>(?P<body>.*?)</script>", re.IGNORECASE | re.DOTALL)

# --- element + attribute patterns ---
_TAG_RE = re.compile(
    r"<(?P<tag>button|a|form|input|select|textarea)\b(?P<attrs>[^>]*)>",
    re.IGNORECASE,
)
# Razor/Blazor component or element with an @onclick etc.
_ATTR_RE = re.compile(r"""(?P<name>[:@\w][-\w:.]*)\s*=\s*(?P<q>["'])(?P<val>.*?)(?P=q)""",
                      re.DOTALL)

_HANDLER_ATTRS = {
    "onclick", "onsubmit", "onchange",
    "@onclick", "@onsubmit", "@onchange",   # Blazor
    "v-on:click", "@click",                  # Vue
    "(click)", "(submit)",                   # Angular
    "ng-click",
}
_ACTION_ATTRS = {"action", "href", "formaction", "data-url", "data-action", "hx-post",
                 "hx-get"}

# @Url.Action("Action","Controller") / @Html.Action("Action","Controller")
_URL_ACTION_RE = re.compile(
    r"""(?:Url|Html)\.Action\(\s*["'](?P<action>[^"']+)["']\s*(?:,\s*["'](?P<controller>[^"']+)["'])?""",
    re.IGNORECASE,
)
# jQuery/axios/fetch calls with a literal URL inside <script> blocks
_JS_HTTP_RE = re.compile(
    r"""(?P<fn>\$\.(?:get|post|ajax)|axios\.(?:get|post|put|delete|patch)|fetch)\s*\(\s*[`'"](?P<url>[^`'"]+)[`'"]""",
    re.IGNORECASE,
)
_JS_VERB = {
    "$.get": "GET", "$.post": "POST", "$.ajax": "ANY",
    "axios.get": "GET", "axios.post": "POST", "axios.put": "PUT",
    "axios.delete": "DELETE", "axios.patch": "PATCH", "fetch": "ANY",
}


def _url_action_http(m, line: int, enclosing: str | None) -> RawHttp:
    """Build a client RawHttp from an @Url.Action / @Html.Action regex match.

    Two-arg  @Url.Action("Act","Ctrl") -> /Ctrl/Act (a normal path).
    One-arg  @Url.Action("Act")        -> /Act (controller implicit = the current view's
      controller, unknown statically). The bridge matches a single-segment action path
      to any MVC server route whose LAST segment equals that action (e.g. /Case/Act).
    """
    action = m.group("action")
    controller = m.group("controller")
    route = f"/{controller}/{action}" if controller else f"/{action}"
    return RawHttp(role="client", verb="ANY", raw_path=route, line=line,
                   enclosing_symbol=enclosing)


def _line_of(source_text: str, index: int) -> int:
    return source_text.count("\n", 0, index) + 1


def _clean_handler(expr: str) -> str | None:
    """Extract a handler symbol name from an event-attr value.

    onclick="doThing()"     -> doThing
    @onclick="DoThing"       -> DoThing
    @click="submit"          -> submit
    onclick="a.b(); c()"     -> a  (first callable's leaf name)
    """
    expr = expr.strip()
    if not expr:
        return None
    # take the first statement / call
    first = re.split(r"[;\n]", expr, 1)[0].strip()
    m = re.search(r"([A-Za-z_$][\w$]*)\s*\(", first)
    if m:
        return m.group(1)
    # bare identifier (Blazor/Vue method reference)
    m = re.match(r"^[A-Za-z_$][\w$.]*$", first)
    if m:
        return first.split(".")[-1]
    return None


def _parse_attrs(attrs_text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in _ATTR_RE.finditer(attrs_text):
        out.append((m.group("name").lower(), m.group("val")))
    return out


def _asp_route(attr_map: dict[str, str]) -> str | None:
    """Build a route from Razor tag-helper attrs asp-controller/asp-action."""
    ctrl = attr_map.get("asp-controller")
    act = attr_map.get("asp-action")
    if act:
        if ctrl:
            return f"/{ctrl}/{act}"
        return f"/{act}"
    return None


class ViewParser(LanguageParser):
    extensions = (".cshtml", ".razor", ".vue", ".html", ".htm")
    lang_name = "view"

    def parse_file(self, path: str, source: bytes) -> ParsedFile:
        text = source.decode("utf-8", errors="replace")
        pf = ParsedFile()
        pf.error_ratio = 0.0
        seen_names: dict[str, int] = {}

        def _unique(name: str) -> str:
            n = seen_names.get(name, 0)
            seen_names[name] = n + 1
            return name if n == 0 else f"{name}#{n + 1}"

        for m in _TAG_RE.finditer(text):
            tag = m.group("tag").lower()
            attrs_text = m.group("attrs") or ""
            line = _line_of(text, m.start())
            attrs = _parse_attrs(attrs_text)
            attr_map = {k: v for k, v in attrs}

            # input elements: only submit/button-type are interactive
            if tag == "input":
                itype = (attr_map.get("type") or "").lower()
                if itype not in ("submit", "button", "image"):
                    continue

            # label for the symbol name
            label = (attr_map.get("id") or attr_map.get("name")
                     or attr_map.get("value") or attr_map.get("asp-action") or tag)
            label = re.sub(r"\s+", "_", label.strip())[:60] or tag
            sym_name = _unique(f"{tag}:{label}")

            pf.symbols.append(RawSymbol(
                name=sym_name, kind="ui_element", line_start=line, line_end=line,
                col_start=0, col_end=0, parent=None,
                signature=m.group(0)[:200], docstring=None,
            ))

            # event handlers -> call edges from this UI element to the handler symbol
            for k, v in attrs:
                if k in _HANDLER_ATTRS:
                    handler = _clean_handler(v)
                    if handler:
                        pf.calls.append(RawCall(callee_text=handler, line=line,
                                                enclosing_symbol=sym_name))

            # action bindings -> HTTP client calls anchored to this element
            verb = "POST" if tag == "form" else "ANY"
            method_attr = (attr_map.get("method") or "").upper()
            if method_attr in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                verb = method_attr
            route = None
            for k, v in attrs:
                if k in _ACTION_ATTRS and v and ("/" in v or v.startswith("~")):
                    route = v
                    if k == "hx-get":
                        verb = "GET"
                    elif k == "hx-post":
                        verb = "POST"
                    break
            if route is None:
                route = _asp_route(attr_map)
            if route:
                pf.https.append(RawHttp(role="client", verb=verb,
                                        raw_path=route.lstrip("~"), line=line,
                                        enclosing_symbol=sym_name))

        # @Url.Action / @Html.Action anywhere in the file -> client call
        # @Url.Action / @Html.Action OUTSIDE <script> (e.g. in an href/attr). Inside
        # <script> they are handled by _extract_scripts so they anchor to the JS fn.
        script_spans = [(sm.start(), sm.end()) for sm in _SCRIPT_RE.finditer(text)]

        def _in_script(pos: int) -> bool:
            return any(a <= pos < b for a, b in script_spans)

        for m in _URL_ACTION_RE.finditer(text):
            if _in_script(m.start()):
                continue  # handled with JS-function anchoring in _extract_scripts
            pf.https.append(_url_action_http(m, _line_of(text, m.start()), None))

        # inline <script> blocks: parse the JS with the real JS parser so functions
        # like `submitOrder` become first-class symbols, onclick handlers
        # resolve to them, and their ajax/fetch calls are harvested WITH the enclosing
        # JS function as anchor (closes the UI -> JS-fn -> ajax -> controller chain).
        self._extract_scripts(text, path, pf)

        return pf

    def _extract_scripts(self, text: str, path: str, pf: ParsedFile) -> None:
        """Parse each <script>...</script> body with the JS parser and merge results,
        offsetting line numbers back to the view file's coordinates."""
        for sm in _SCRIPT_RE.finditer(text):
            body = sm.group("body")
            if not body or not body.strip():
                continue
            # line where the script body starts (1-based) -> offset for merged symbols
            base_line = _line_of(text, sm.start("body")) - 1
            try:
                from .javascript_parser import JavaScriptParser
                js = JavaScriptParser()
                # give it a .js path so it uses the plain JS grammar
                sub = js.parse_file(path + ".inline.js", body.encode("utf-8"))
            except Exception:  # noqa: BLE001 — never let script parsing break the view
                continue
            for s in sub.symbols:
                pf.symbols.append(RawSymbol(
                    name=s.name, kind=s.kind,
                    line_start=s.line_start + base_line, line_end=s.line_end + base_line,
                    col_start=s.col_start, col_end=s.col_end, parent=s.parent,
                    signature=s.signature, docstring=s.docstring))
            for c in sub.calls:
                pf.calls.append(RawCall(callee_text=c.callee_text,
                                        line=c.line + base_line,
                                        enclosing_symbol=c.enclosing_symbol))
            for h in sub.https:
                pf.https.append(RawHttp(role=h.role, verb=h.verb, raw_path=h.raw_path,
                                        line=h.line + base_line,
                                        enclosing_symbol=h.enclosing_symbol))

            # Razor @Url.Action(...) inside this <script> (common in $.ajax url:
            # `@Url.Action("SubmitOrder")?...`). The JS parser can't see the Razor
            # helper, so scan for it here and ANCHOR it to the enclosing JS function
            # (found by line range) so the UI -> js-fn -> controller chain connects.
            fn_ranges = [(s.name, s.line_start, s.line_end) for s in sub.symbols
                         if s.kind in ("function", "method")]
            for um in _URL_ACTION_RE.finditer(body):
                body_line = _line_of(body, um.start())          # 1-based within body
                view_line = body_line + base_line
                enclosing = None
                for fname, fs, fe in fn_ranges:
                    if fs <= body_line <= fe:
                        enclosing = fname
                        break
                pf.https.append(_url_action_http(um, view_line, enclosing))
