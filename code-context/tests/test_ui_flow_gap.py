"""F3-gap: close the UI -> frontend chain so trace_full_flow starts at the UI element.

Mirrors the real my-app structure:
  button onclick="submitOrder(id)"           (ui_element in .cshtml)
    -> JS function submitOrder() in <script>  (now indexed as a JS symbol)
       -> $.post("/Case/SubmitOrder", ...)           (ajax to MVC controller route)
          -> [HttpPost] CaseController.SubmitOrder    (MVC action, harvested as route)
             -> _integration.SubmitOrderAsync(...)    (call edge)
                -> PostRequest("/api/trade")            (HTTP to backend)
                   -> @PostMapping Java handler
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.parsers.registry import parser_for_path


CSHTML = """
@model TradeVM
<div>
  <button id="btnTrade" onclick="submitOrder(orderId)">Trade</button>
</div>
<script>
    function submitOrder(orderId) {
        // real my-app pattern: @Url.Action inside a JS template literal, implicit controller
        $.ajax({
            type: 'POST',
            url: `@Url.Action("SubmitOrder")?orderId=${orderId}&tradeInstruction=01`,
            success: function (r) { console.log(r); }
        });
    }
</script>
"""

CONTROLLER = """
namespace App.Controllers
{
    public partial class CaseController
    {
        private IApplicationListingIntegration _integration;

        [HttpPost]
        public async Task<IActionResult> SubmitOrder(string tradeInstruction, string orderId)
        {
            var result = await _integration.SubmitOrderAsync(user, txn, orderId, tradeInstruction);
            return Ok(result);
        }
    }
}
"""

INTEGRATION = """
namespace App.Integrations
{
    public class ApplicationListingIntegration
    {
        private IHttpClientHelperFactory _client;
        public async Task<R> SubmitOrderAsync(UserSession user, string txn, string orderId, string tradeInstruction)
        {
            return await _client.Set(txn, user).PostRequest<D, R>($"/api/order-processing/trade/PF/{tradeInstruction}/{orderId}", dto);
        }
    }
}
"""

JAVA = """
package x;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/api/order-processing")
public class OrderProcessingResource {
    @PostMapping("/trade/PF/{tradeInstruction}/{orderId}")
    public R submitExpressOrder() { return null; }
}
"""


def _conn(root):
    return db.connect(db.db_path_for_repo(root), read_only=True, bootstrap=False)


def test_script_js_function_indexed():
    """The JS function inside a <script> block is now a first-class symbol."""
    parser = parser_for_path("OrderProcessing.cshtml")
    pf = parser.parse_file("OrderProcessing.cshtml", CSHTML.encode("utf-8"))
    names = {s.name for s in pf.symbols}
    assert "submitOrder" in names, f"JS fn not indexed; got {names}"
    # the button ui_element is still there
    assert any(s.kind == "ui_element" and "btnTrade" in s.name for s in pf.symbols)
    # the @Url.Action("SubmitOrder") in the ajax is harvested as an implicit-controller
    # action route (/SubmitOrder) anchored to the enclosing JS function.
    ajax = [h for h in pf.https if h.raw_path == "/SubmitOrder"]
    assert ajax, f"@Url.Action not harvested; got {[h.raw_path for h in pf.https]}"
    assert ajax[0].enclosing_symbol == "submitOrder"


def test_csharp_mvc_action_is_server_route():
    parser = parser_for_path("CaseController.cs")
    pf = parser.parse_file("CaseController.cs", CONTROLLER.encode("utf-8"))
    servers = {(h.verb, h.raw_path) for h in pf.https if h.role == "server"}
    assert ("POST", "/Case/SubmitOrder") in servers, f"MVC action route missing; got {servers}"


@pytest.fixture()
def fe_full(tmp_path):
    fe = tmp_path / "frontend"
    (fe / "Views").mkdir(parents=True)
    (fe / "Views" / "OrderProcessing.cshtml").write_text(CSHTML)
    (fe / "Controllers").mkdir(parents=True)
    (fe / "Controllers" / "CaseController.cs").write_text(CONTROLLER)
    (fe / "Integrations").mkdir(parents=True)
    (fe / "Integrations" / "ApplicationListingIntegration.cs").write_text(INTEGRATION)
    be = tmp_path / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "OrderProcessingResource.java").write_text(JAVA)
    cfg = Config()
    sync.full_index(cfg, fe)
    sync.full_index(cfg, be)
    return fe, be


def test_full_ui_to_backend_flow(fe_full):
    """trace_full_flow now starts at the UI element and reaches the Java handler."""
    from code_context.tools.registry import RepoRegistry

    fe, be = fe_full
    reg = RepoRegistry.create(repos=[fe, be])

    # internal FE bridge: the ajax /Case/SubmitOrder links to the MVC action
    bridge = reg.trace_http_bridge()
    be_syms = {l["backend"]["symbol"] for l in bridge["links"]}
    assert "SubmitOrder" in be_syms, "ajax did not link to MVC controller action"
    assert "submitExpressOrder" in be_syms, "integration call did not link to Java route"

    # full flow for the backend endpoint should now surface a UI trigger
    flow = reg.trace_full_flow("order-processing/trade/PF")
    assert flow["flow_count"] >= 1
    # at least one flow has a ui trigger referencing the trade button / js fn
    all_triggers = []
    for f in flow["flows"]:
        all_triggers += [t["symbol"] for t in f.get("ui_triggers", [])]
    # the JS function or the button should appear as an entry trigger somewhere
    assert any("btnTrade" in t or "submitOrder" in t for t in all_triggers), \
        f"no UI trigger surfaced; triggers={all_triggers}"
