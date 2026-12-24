"""F2: DI / interface resolver.

The core gap: a caller invokes an interface method (e.g. an @Autowired Spring service
or an injected C# interface). Static name resolution links the call to the INTERFACE
method, so callers_of(concreteImplMethod) returns 0. F2 emits implements/extends edges
and fans call edges out to concrete implementations so callers_of(impl) finds the caller.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.graph import queries as gq
from code_context.indexing import sync


# ---------------------------------------------------------------------------
# Java: interface + impl + @Autowired caller
# ---------------------------------------------------------------------------

JAVA_INTERFACE = """
package com.example.trading;

public interface OrderProcessingService {
    TradeResponse tradePF(String applicationId);
}
"""

JAVA_IMPL = """
package com.example.trading;

import org.springframework.stereotype.Service;

@Service
public class OrderProcessingServiceImpl implements OrderProcessingService {
    public TradeResponse tradePF(String applicationId) {
        return new TradeResponse(applicationId);
    }
}
"""

JAVA_CALLER = """
package com.example.trading;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

@RestController
public class TradingController {

    @Autowired
    private OrderProcessingService orderProcessingService;

    @PostMapping("/trade")
    public TradeResponse doTrade(String appId) {
        return orderProcessingService.tradePF(appId);
    }
}
"""


@pytest.fixture()
def java_di_repo(tmp_path):
    root = tmp_path / "be"
    (root / "src").mkdir(parents=True)
    (root / "src" / "OrderProcessingService.java").write_text(JAVA_INTERFACE)
    (root / "src" / "OrderProcessingServiceImpl.java").write_text(JAVA_IMPL)
    (root / "src" / "TradingController.java").write_text(JAVA_CALLER)
    sync.full_index(Config(), root)
    return root


def _conn(root):
    return db.connect(db.db_path_for_repo(root), read_only=True, bootstrap=False)


def test_implements_edge_emitted(java_di_repo):
    c = _conn(java_di_repo)
    try:
        rows = c.execute(
            "SELECT s1.name AS sub, s2.name AS sup, e.kind "
            "FROM edges e "
            "JOIN symbols s1 ON s1.id=e.src_symbol_id "
            "JOIN symbols s2 ON s2.id=e.dst_symbol_id "
            "WHERE e.kind IN ('implements','extends')"
        ).fetchall()
        pairs = {(r["sub"], r["sup"], r["kind"]) for r in rows}
        assert ("OrderProcessingServiceImpl", "OrderProcessingService", "implements") in pairs
    finally:
        c.close()


def test_callers_of_impl_method_found_via_di(java_di_repo):
    """callers_of(impl.tradePF) must find doTrade even though it calls the interface."""
    c = _conn(java_di_repo)
    try:
        callers = gq.callers_of(c, java_di_repo, "tradePF")
        caller_names = {x["name"] for x in callers}
        # doTrade calls orderProcessingService.tradePF() (the interface) -> fanned out
        # to the impl's tradePF, so it shows up as a caller of the impl method too.
        assert "doTrade" in caller_names
    finally:
        c.close()


def test_callees_of_caller_reaches_impl(java_di_repo):
    c = _conn(java_di_repo)
    try:
        callees = gq.callees_of(c, java_di_repo, "doTrade")
        # doTrade should reach tradePF (interface and/or impl)
        assert any(x["name"] == "tradePF" for x in callees)
    finally:
        c.close()


# ---------------------------------------------------------------------------
# C#: interface + impl + injected-interface caller
# ---------------------------------------------------------------------------

CSHARP_INTERFACE = """
namespace App.Integration
{
    public interface IApplicationListingIntegration
    {
        TradeResult SubmitOrder(string appId);
    }
}
"""

CSHARP_IMPL = """
namespace App.Integration
{
    public class ApplicationListingIntegration : IApplicationListingIntegration
    {
        public TradeResult SubmitOrder(string appId)
        {
            return new TradeResult(appId);
        }
    }
}
"""

CSHARP_CALLER = """
namespace App.Services
{
    public class TradingService
    {
        private readonly IApplicationListingIntegration _integration;

        public TradingService(IApplicationListingIntegration integration)
        {
            _integration = integration;
        }

        public TradeResult Run(string appId)
        {
            return _integration.SubmitOrder(appId);
        }
    }
}
"""


@pytest.fixture()
def csharp_di_repo(tmp_path):
    root = tmp_path / "fe"
    (root / "src").mkdir(parents=True)
    (root / "src" / "IApplicationListingIntegration.cs").write_text(CSHARP_INTERFACE)
    (root / "src" / "ApplicationListingIntegration.cs").write_text(CSHARP_IMPL)
    (root / "src" / "TradingService.cs").write_text(CSHARP_CALLER)
    sync.full_index(Config(), root)
    return root


def test_csharp_implements_edge(csharp_di_repo):
    c = _conn(csharp_di_repo)
    try:
        rows = c.execute(
            "SELECT s1.name AS sub, s2.name AS sup FROM edges e "
            "JOIN symbols s1 ON s1.id=e.src_symbol_id "
            "JOIN symbols s2 ON s2.id=e.dst_symbol_id "
            "WHERE e.kind='implements'"
        ).fetchall()
        pairs = {(r["sub"], r["sup"]) for r in rows}
        assert ("ApplicationListingIntegration", "IApplicationListingIntegration") in pairs
    finally:
        c.close()


def test_csharp_callers_of_impl_via_di(csharp_di_repo):
    c = _conn(csharp_di_repo)
    try:
        callers = gq.callers_of(c, csharp_di_repo, "SubmitOrder")
        caller_names = {x["name"] for x in callers}
        assert "Run" in caller_names
    finally:
        c.close()
