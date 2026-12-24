"""F3: view / template indexer (.cshtml / .vue / .html + JSX in .tsx).

Verifies that markup views become first-class ui_element symbols, that action bindings
(form action, asp-action, @Url.Action, inline ajax) become HTTP client calls that link
into the cross-stack bridge, and that event handlers become call edges to their handler.
"""

from __future__ import annotations

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.parsers.registry import parser_for_path
from code_context.tools.registry import RepoRegistry


CSHTML = """
@model TradeViewModel
<div class="trade-panel">
  <form action="/api/order-processing/trade/PF" method="post" id="tradeForm">
    <input type="text" name="appId" />
    <button type="submit" id="submitTrade" onclick="submitTrade()">Trade</button>
  </form>
  <a href="@Url.Action(\"Status\", \"Trading\")" id="statusLink">Check status</a>
  <script>
    function submitTrade() {
      $.post('/api/order-processing/validate', { appId: 1 });
    }
  </script>
</div>
"""

VUE = """
<template>
  <div>
    <button @click="doTrade" id="tradeBtn">Trade</button>
    <form action="/api/orders" method="post"><input /></form>
  </div>
</template>
<script>
export default {
  methods: {
    doTrade() { this.$http.post('/api/orders', {}); }
  }
}
</script>
"""


def _conn(root):
    return db.connect(db.db_path_for_repo(root), read_only=True, bootstrap=False)


def test_view_extension_registered():
    assert parser_for_path("Index.cshtml") is not None
    assert parser_for_path("App.vue") is not None
    assert parser_for_path("page.html") is not None


def test_cshtml_parses_directly():
    parser = parser_for_path("Index.cshtml")
    pf = parser.parse_file("Index.cshtml", CSHTML.encode("utf-8"))
    kinds = [s.kind for s in pf.symbols]
    names = [s.name for s in pf.symbols]
    assert "ui_element" in kinds
    # form + button + anchor + submit input all captured
    assert any(n.startswith("form:") for n in names)
    assert any(n.startswith("button:") for n in names)
    assert any(n.startswith("a:") for n in names)

    # HTTP client calls: form action, @Url.Action, inline $.post
    paths = {(h.verb, h.raw_path) for h in pf.https}
    raw_paths = {h.raw_path for h in pf.https}
    assert ("POST", "/api/order-processing/trade/PF") in paths
    assert "/api/order-processing/validate" in raw_paths
    assert "/Trading/Status" in raw_paths

    # onclick handler -> call edge from the button element to submitTrade
    assert any(c.callee_text == "submitTrade" for c in pf.calls)


def test_vue_parses():
    parser = parser_for_path("App.vue")
    pf = parser.parse_file("App.vue", VUE.encode("utf-8"))
    assert any(s.kind == "ui_element" for s in pf.symbols)
    assert any(c.callee_text == "doTrade" for c in pf.calls)
    assert any(h.raw_path == "/api/orders" for h in pf.https)


@pytest.fixture()
def fullstack_with_view(tmp_path):
    # Java backend with the route
    be = tmp_path / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "TradingController.java").write_text(
        "package x;\n"
        "import org.springframework.web.bind.annotation.*;\n"
        "@RestController\n"
        "@RequestMapping(\"/api/order-processing\")\n"
        "public class TradingController {\n"
        "  @PostMapping(\"/trade/PF\")\n"
        "  public String tradePF() { return \"ok\"; }\n"
        "}\n"
    )
    # C# frontend with a Razor view calling that route
    fe = tmp_path / "frontend"
    (fe / "Views").mkdir(parents=True)
    (fe / "Views" / "Trade.cshtml").write_text(CSHTML)

    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    return be, fe


def test_ui_element_symbols_indexed(fullstack_with_view):
    _, fe = fullstack_with_view
    c = _conn(fe)
    try:
        rows = c.execute(
            "SELECT name FROM symbols WHERE kind='ui_element'").fetchall()
        names = {r["name"] for r in rows}
        assert any(n.startswith("form:") for n in names)
        assert any(n.startswith("button:") for n in names)
    finally:
        c.close()


def test_view_action_links_into_http_bridge(fullstack_with_view):
    be, fe = fullstack_with_view
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.trace_http_bridge(endpoint="trade/PF")
    # the .cshtml form action POST /api/order-processing/trade/PF links to Java tradePF
    backends = {l["backend"]["symbol"] for l in res["links"]}
    assert "tradePF" in backends
    # and the frontend side of at least one link comes from the view file
    assert any(l["frontend"]["file"].endswith(".cshtml") for l in res["links"])
