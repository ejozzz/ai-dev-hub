"""F1: cross-stack HTTP bridge linker.

Crafted fixtures model the real stack: a Java Spring backend with @RestController +
@RequestMapping(class base) + @PostMapping(method path), and a C# frontend that calls
it via PostRequest("/api/..."), plus a JS frontend using axios. The bridge must link
the frontend call to the backend handler by normalized verb+path.
"""

from __future__ import annotations

import asyncio

import pytest

from code_context.config import Config
from code_context.indexing import sync
from code_context.indexing.http_routes import (
    join_paths,
    normalize_path,
    strip_api_prefix,
)
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server


# ---------------------------------------------------------------------------
# unit: path normalization
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("/api/order-processing/trade/PF", "/api/order-processing/trade/PF"),
    ("http://host:8080/api/x/y", "/api/x/y"),
    ("/api/x/{id}", "/api/x/*"),
    ("/api/x/:id", "/api/x/*"),
    ("/api/x/${userId}", "/api/x/*"),
    ("/api/x/y?a=1&b=2", "/api/x/y"),
    ("/api/x/y#frag", "/api/x/y"),
    ("//api//x///y/", "/api/x/y"),
    ("api/x/y", "/api/x/y"),
    ("/api/x/y/", "/api/x/y"),
])
def test_normalize_path(raw, expected):
    assert normalize_path(raw) == expected


def test_strip_api_prefix():
    assert strip_api_prefix("/api/x/y") == "/x/y"
    assert strip_api_prefix("/api/v1/x") == "/x"
    assert strip_api_prefix("/x/y") == "/x/y"


def test_join_paths():
    assert join_paths("/api/order-processing", "/trade/PF") == "/api/order-processing/trade/PF"
    assert join_paths("/api/x", "") == "/api/x"
    assert join_paths("", "/trade") == "/trade"


# ---------------------------------------------------------------------------
# fixture: java backend + c# frontend + js frontend
# ---------------------------------------------------------------------------

JAVA_CONTROLLER = """
package com.example.trading;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/order-processing")
public class OrderProcessingController {

    @PostMapping("/trade/PF/{applicationId}")
    public TradeResponse tradePF(@PathVariable String applicationId) {
        return service.tradePF(applicationId);
    }

    @GetMapping("/status")
    public StatusResponse status() {
        return service.status();
    }
}
"""

CSHARP_CLIENT = """
using System.Net.Http;

namespace Frontend.Integration
{
    public class ApplicationListingIntegration
    {
        private readonly ApiClient _client;

        public TradeResult SubmitTrade(string appId)
        {
            var resp = _client.PostRequest("/api/order-processing/trade/PF/" + appId, payload);
            return Parse(resp);
        }

        public StatusResult CheckStatus()
        {
            return _client.GetRequest("/api/order-processing/status");
        }
    }
}
"""

# Real-codebase pattern: fluent chain + generic method + interpolated URL through a
# HttpClientHelper wrapper (this is what the my-app frontend actually does).
CSHARP_CLIENT_REAL = """
using FormBuilderLibrary.Helpers.HttpClientHelper;

namespace Frontend.Integration
{
    public class OrderIntegration
    {
        private IHttpClientHelperFactory _client;
        public OrderIntegration(IHttpClientHelperFactory client) { _client = client; }

        public async Task<Result> TradePF(string tradeInstruction, string orderId, Dto dto)
        {
            return await _client.Set(txnId, user)
                .PostRequest<Dto, Result>($"/api/order-processing/trade/PF/{tradeInstruction}/{orderId}", dto);
        }

        public async Task<Result> GetStatus(string caseNo)
        {
            return await _client.Set(txnId, user).GetRequest<Result>($"/api/order-processing/PF/{caseNo}");
        }
    }
}
"""

JS_CLIENT = """
import axios from 'axios';

export async function submitTrade(appId, payload) {
  return axios.post(`/api/order-processing/trade/PF/${appId}`, payload);
}
"""


@pytest.fixture()
def stack(tmp_path):
    be = tmp_path / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "OrderProcessingController.java").write_text(JAVA_CONTROLLER)

    fe = tmp_path / "frontend"
    (fe / "src").mkdir(parents=True)
    (fe / "src" / "ApplicationListingIntegration.cs").write_text(CSHARP_CLIENT)

    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (web / "src" / "trade.js").write_text(JS_CLIENT)

    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    sync.full_index(cfg, web)
    return be, fe, web


# ---------------------------------------------------------------------------
# harvest: routes + calls land in the DB
# ---------------------------------------------------------------------------

def _http_rows(repo_root):
    from code_context.db import connection as db
    c = db.connect(db.db_path_for_repo(repo_root), read_only=True, bootstrap=False)
    try:
        return c.execute(
            "SELECT role, verb, raw_path, norm_path FROM http_endpoints ORDER BY id"
        ).fetchall()
    finally:
        c.close()


def test_java_routes_harvested(stack):
    be, _, _ = stack
    rows = _http_rows(be)
    got = {(r["role"], r["verb"], r["norm_path"]) for r in rows}
    assert ("server", "POST", "/api/order-processing/trade/PF/*") in got
    assert ("server", "GET", "/api/order-processing/status") in got


def test_csharp_calls_harvested(stack):
    _, fe, _ = stack
    rows = _http_rows(fe)
    got = {(r["role"], r["verb"], r["norm_path"]) for r in rows}
    # C# builds the URL by string concat ("/trade/PF/" + appId), so the harvested
    # literal loses the runtime param -> "/api/order-processing/trade/PF". The bridge
    # still links this to the "/trade/PF/*" route via trailing-wildcard tolerance.
    assert ("client", "POST", "/api/order-processing/trade/PF") in got
    assert ("client", "GET", "/api/order-processing/status") in got


def test_js_calls_harvested(stack):
    _, _, web = stack
    rows = _http_rows(web)
    got = {(r["role"], r["verb"], r["norm_path"]) for r in rows}
    assert ("client", "POST", "/api/order-processing/trade/PF/*") in got


# ---------------------------------------------------------------------------
# bridge: FE calls link to BE routes across repos
# ---------------------------------------------------------------------------

def test_bridge_links_frontend_to_backend(stack):
    be, fe, web = stack
    reg = RepoRegistry.create(repos=[be, fe, web])
    res = reg.trace_http_bridge()

    # every POST /trade/PF client (C# + JS) links to the Java tradePF handler
    tradepf_links = [l for l in res["links"]
                     if l["backend"]["symbol"] == "tradePF"]
    backends = {l["backend"]["symbol"] for l in res["links"]}
    frontends = {l["frontend"]["symbol"] for l in res["links"]}

    assert "tradePF" in backends
    assert "status" in backends
    assert "SubmitTrade" in frontends
    assert "submitTrade" in frontends  # JS
    assert "CheckStatus" in frontends
    # POST tradePF should be matched from both the C# and JS clients
    assert len(tradepf_links) >= 2
    for l in tradepf_links:
        assert l["verb"] == "POST"
        assert l["backend"]["repo"] == "backend"


def test_bridge_endpoint_filter(stack):
    be, fe, web = stack
    reg = RepoRegistry.create(repos=[be, fe, web])
    res = reg.trace_http_bridge(endpoint="status")
    # only the /status links survive the filter
    assert all("status" in l["path"].lower()
               or (l["backend"]["symbol"] or "").lower() == "status"
               for l in res["links"])
    assert any(l["backend"]["symbol"] == "status" for l in res["links"])
    assert not any(l["backend"]["symbol"] == "tradePF" for l in res["links"])


def test_fluent_generic_interpolated_client_harvested():
    """Real my-app pattern: _client.Set(...).PostRequest<T,R>($\"/api/x/{id}/{id2}\", dto)
    must be harvested as a client call with the interpolated params normalized to '*'."""
    from code_context.parsers.registry import parser_for_path

    parser = parser_for_path("OrderIntegration.cs")
    pf = parser.parse_file("OrderIntegration.cs", CSHARP_CLIENT_REAL.encode("utf-8"))
    calls = {(h.verb, normalize_path(h.raw_path)) for h in pf.https if h.role == "client"}
    assert ("POST", "/api/order-processing/trade/PF/*/*") in calls
    assert ("GET", "/api/order-processing/PF/*") in calls


def test_bridge_links_fluent_generic_client_to_backend(tmp_path):
    """End-to-end: the fluent/generic/interpolated FE calls link to Java routes."""
    be = tmp_path / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "OrderProcessingResource.java").write_text(
        "package x;\n"
        "import org.springframework.web.bind.annotation.*;\n"
        "@RestController\n"
        "@RequestMapping(\"/api/order-processing\")\n"
        "public class OrderProcessingResource {\n"
        "  @PostMapping(\"/trade/PF/{tradeInstruction}/{orderId}\")\n"
        "  public R submitExpressOrder() { return null; }\n"
        "  @GetMapping(\"/PF/{caseNo}\")\n"
        "  public R getOrAddOrder() { return null; }\n"
        "}\n"
    )
    fe = tmp_path / "frontend"
    (fe / "Integrations").mkdir(parents=True)
    (fe / "Integrations" / "OrderIntegration.cs").write_text(CSHARP_CLIENT_REAL)

    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.trace_http_bridge(endpoint="order-processing")
    backends = {l["backend"]["symbol"] for l in res["links"]}
    assert "submitExpressOrder" in backends
    assert "getOrAddOrder" in backends


def test_bridge_literal_matches_midpath_wildcard(tmp_path):
    """Client hardcodes a literal where the backend declares a path variable:
    client /enquiry/PF/{id} <-> server /enquiry/{financingType}/{id}. Must link."""
    be = tmp_path / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "OrderProcessingResource.java").write_text(
        "package x;\n"
        "import org.springframework.web.bind.annotation.*;\n"
        "@RestController\n"
        "@RequestMapping(\"/api/order-processing\")\n"
        "public class OrderProcessingResource {\n"
        "  @PostMapping(\"/enquiry/{financingType}/{orderId}\")\n"
        "  public R enquiryOrder() { return null; }\n"
        "  @GetMapping(\"/{financingType}/{caseNo}\")\n"
        "  public R getOrder() { return null; }\n"
        "}\n"
    )
    fe = tmp_path / "frontend"
    (fe / "Integrations").mkdir(parents=True)
    (fe / "Integrations" / "Listing.cs").write_text(
        "namespace A { public class Listing {\n"
        "  IHttpClientHelperFactory _client;\n"
        "  public async Task<R> InquiryPF(string orderId) {\n"
        "    return await _client.Set(t,u).PostRequest<D,R>($\"/api/order-processing/enquiry/PF/{orderId}\", dto);\n"
        "  }\n"
        "  public async Task<R> GetByType(string caseNo) {\n"
        "    return await _client.Set(t,u).GetRequest<R>($\"/api/order-processing/PF/{caseNo}\");\n"
        "  }\n"
        "} }"
    )
    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.trace_http_bridge(endpoint="order-processing")
    backends = {l["backend"]["symbol"] for l in res["links"]}
    # the literal PF now matches the {financingType} wildcard slot
    assert "enquiryOrder" in backends
    assert "getOrder" in backends


def test_segments_match_unit():
    from code_context.graph.http_bridge import _segments_match
    # server param slot absorbs a client literal (the case we want) — shares 'enquiry'
    assert _segments_match("/enquiry/PF/*", "/enquiry/*/*")
    assert _segments_match("/enquiry/PF/x", "/enquiry/*/x")
    assert _segments_match("/a/b/c", "/a/b/c")
    # different segment counts don't match
    assert not _segments_match("/enquiry/PF", "/enquiry/*/*")
    # a differing literal in a non-wildcard slot doesn't match
    assert not _segments_match("/enquiry/PF/x", "/order/*/x")

    # --- anti-over-match guardrails (regression for the real-repo false positives) ---
    # a CLIENT wildcard must NOT absorb a SERVER literal ('/*/*/get' vs a concrete route)
    assert not _segments_match("/*/*/get", "/order-processing/PF/*")
    # a mostly-wildcard client must NOT match a concrete backend with no shared literal
    assert not _segments_match("/*/*", "/PF/*")
    # client /tt/*/* must NOT collapse onto concrete /tt/PF/* (client wildcard vs server literal)
    assert not _segments_match("/tt/*/*", "/tt/PF/*")
    # but it DOES match the genuinely-wildcard server route /tt/*/* (shares 'tt')
    assert _segments_match("/tt/*/*", "/tt/*/*")
    # LITERAL ANCHOR: two all-wildcard paths with no shared literal don't match
    assert not _segments_match("/*/*", "/*/*")


def test_bridge_no_overmatch_from_wildcards(tmp_path):
    """Regression: an unrelated /*/*/get client and a generic /{type}/{id} client must
    NOT falsely link to concrete order routes, while enquiry/PF still links."""
    be = tmp_path / "backend"
    (be / "src").mkdir(parents=True)
    (be / "src" / "OrderProcessingResource.java").write_text(
        "package x;\n"
        "import org.springframework.web.bind.annotation.*;\n"
        "@RestController\n"
        "@RequestMapping(\"/api/order-processing\")\n"
        "public class OrderProcessingResource {\n"
        "  @GetMapping(\"/PF/{caseNo}\")\n"
        "  public R getOrAdd() { return null; }\n"
        "  @PostMapping(\"/enquiry/{financingType}/{orderId}\")\n"
        "  public R enquiry() { return null; }\n"
        "}\n"
    )
    fe = tmp_path / "frontend"
    (fe / "Integrations").mkdir(parents=True)
    (fe / "Integrations" / "Listing.cs").write_text(
        "namespace A { public class Listing {\n"
        "  IHttpClientHelperFactory _client;\n"
        "  public async Task<R> Enq(string id) {\n"
        "    return await _client.Set(t,u).PostRequest<D,R>($\"/api/order-processing/enquiry/PF/{id}\", dto);\n"
        "  }\n"
        "} }"
    )
    (fe / "tools").mkdir(parents=True)
    # an unrelated build-tool JS call with a pure-wildcard path (like icon-font.js)
    (fe / "tools" / "icon-font.js").write_text(
        "function fontSave(fontServer, token) {\n"
        "  return fetch(`${fontServer}/${token}/get`);\n"
        "}\n"
    )
    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.trace_http_bridge(endpoint="order-processing")

    # enquiry/PF correctly links to the {financingType} route
    assert any(l["backend"]["symbol"] == "enquiry" for l in res["links"])
    # the unrelated fontSave (/*/*/get) must NOT link to any order route
    assert not any(l["frontend"]["symbol"] == "fontSave" for l in res["links"])


def test_bridge_via_server_tool(stack):
    from fastmcp import Client

    be, fe, web = stack
    reg = RepoRegistry.create(repos=[be, fe, web])
    mcp = build_server(reg)

    def _data(result):
        return getattr(result, "data", None)

    async def go():
        async with Client(mcp) as c:
            r = _data(await c.call_tool("trace_http_bridge", {}))
            assert "links" in r
            assert r["counts"]["links"] >= 3
            backends = {l["backend"]["symbol"] for l in r["links"]}
            assert "tradePF" in backends

            r2 = _data(await c.call_tool(
                "trace_http_bridge", {"endpoint": "order-processing"}))
            assert r2["counts"]["links"] >= 1

    asyncio.run(go())
