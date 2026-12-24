"""F4: trace_full_flow — end-to-end cross-stack trace + Mermaid.

Full-stack fixture: a C# frontend (Razor view + client call) and a Java backend
(controller -> @Autowired service interface -> impl -> repository). One trace_full_flow
call must stitch UI -> FE -> HTTP -> BE controller -> service impl (via DI) -> repo, and
emit a Mermaid sequence diagram.
"""

from __future__ import annotations

import asyncio

import pytest

from code_context.config import Config
from code_context.indexing import sync
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server


# --- backend: controller -> service (interface + impl) -> repository ---

JAVA_CONTROLLER = """
package com.example.trading;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/order-processing")
public class OrderProcessingController {
    @Autowired
    private OrderProcessingService orderProcessingService;

    @PostMapping("/trade/PF")
    public TradeResponse tradePF(@RequestBody TradeRequest request) {
        return orderProcessingService.executeTrade(request);
    }
}
"""

JAVA_SERVICE_IF = """
package com.example.trading;
public interface OrderProcessingService {
    TradeResponse executeTrade(TradeRequest request);
}
"""

JAVA_SERVICE_IMPL = """
package com.example.trading;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Autowired;

@Service
public class OrderProcessingServiceImpl implements OrderProcessingService {
    @Autowired
    private TradeRepository tradeRepository;

    public TradeResponse executeTrade(TradeRequest request) {
        return tradeRepository.saveTrade(request);
    }
}
"""

JAVA_REPO = """
package com.example.trading;
import org.springframework.stereotype.Repository;

@Repository
public class TradeRepository {
    public TradeResponse saveTrade(TradeRequest request) {
        return new TradeResponse();
    }
}
"""

# --- frontend: Razor view (form) + a C# client integration calling the route ---

CSHTML_VIEW = """
@model TradeViewModel
<form action="/api/order-processing/trade/PF" method="post" id="tradeForm">
  <button type="submit" id="submitTradeBtn" onclick="SubmitTrade()">Trade PF</button>
</form>
"""

CSHARP_CLIENT = """
namespace App.Integration
{
    public class TradingIntegration
    {
        private readonly ApiClient _client;
        public TradeResult SubmitTrade(TradeRequest req)
        {
            return _client.PostRequest("/api/order-processing/trade/PF", req);
        }
    }
}
"""


@pytest.fixture(scope="module")
def fullstack(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("flow")
    be = tmp / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "OrderProcessingController.java").write_text(JAVA_CONTROLLER)
    (be / "src" / "OrderProcessingService.java").write_text(JAVA_SERVICE_IF)
    (be / "src" / "OrderProcessingServiceImpl.java").write_text(JAVA_SERVICE_IMPL)
    (be / "src" / "TradeRepository.java").write_text(JAVA_REPO)

    fe = tmp / "frontend"
    (fe / "Views").mkdir(parents=True)
    (fe / "Views" / "Trade.cshtml").write_text(CSHTML_VIEW)
    (fe / "src").mkdir(parents=True)
    (fe / "src" / "TradingIntegration.cs").write_text(CSHARP_CLIENT)

    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    return be, fe


def test_full_flow_stitches_stack(fullstack):
    be, fe = fullstack
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.trace_full_flow("order-processing")

    assert res["flow_count"] >= 1
    flow = res["flows"][0]

    # HTTP hop: FE client -> BE controller tradePF
    assert flow["backend"]["symbol"] == "tradePF"
    assert flow["frontend"]["symbol"] == "SubmitTrade"
    assert flow["endpoint"]["verb"] == "POST"

    # backend downstream chain reaches the service impl (via DI) and the repository
    chain_names = {c["name"] for c in flow["backend_chain"]}
    assert "executeTrade" in chain_names
    assert "saveTrade" in chain_names

    # UI trigger discovered from the Razor view
    ui_names = {t["symbol"] for t in flow["ui_triggers"]}
    assert any(n.startswith("form:") or n.startswith("button:") for n in ui_names)

    # Mermaid diagram present + well-formed
    assert flow["mermaid"].startswith("sequenceDiagram")
    assert "BE_tradePF" in flow["mermaid"]

    # DTOs collected (handler signature)
    assert any(d["symbol"] == "tradePF" for d in res["dtos"])


def test_full_flow_via_server_tool(fullstack):
    be, fe = fullstack
    reg = RepoRegistry.create(repos=[be, fe])
    mcp = build_server(reg)

    def _data(result):
        return getattr(result, "data", None)

    async def go():
        async with Client(mcp) as c:
            r = _data(await c.call_tool("trace_full_flow",
                                        {"endpoint": "order-processing"}))
            assert r["flow_count"] >= 1
            assert "mermaid" in r["flows"][0]
            assert any(d["symbol"] == "tradePF" for d in r["dtos"])

    from fastmcp import Client
    asyncio.run(go())


def test_full_flow_no_match_is_graceful(fullstack):
    be, fe = fullstack
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.trace_full_flow("nonexistent-endpoint-xyz")
    assert res["flow_count"] == 0
    assert res["flows"] == []
    # partial signals present (may be empty lists, but keys exist)
    assert "unmatched_servers" in res
    assert "unmatched_clients" in res
