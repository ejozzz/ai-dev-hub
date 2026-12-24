"""Tests for cross-domain Knowledge Graph (entity_graph tool)."""

from __future__ import annotations

import asyncio
import pytest

from code_context.config import Config
from code_context.indexing import sync
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server

DOC_MARKDOWN = """# Loan Approval Specification

## Overview
This document specifies the business logic for customer loan approvals.

### Loan Approval Rules
All loan applications must be evaluated through the LoanApprovalService.

### Credit Check Requirements
Credit score must exceed 650.
"""

JAVA_BACKEND = """package com.bank.loan;

import org.springframework.stereotype.Service;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/loans")
public class LoanController {
    private LoanApprovalService loanApprovalService;

    @PostMapping("/approve")
    public String approveLoan(@RequestBody String req) {
        return loanApprovalService.processLoan(req);
    }
}

@Service
class LoanApprovalService {
    private LoanRepository loanRepository;

    public String processLoan(String req) {
        return loanRepository.saveLoan(req);
    }
}

class LoanRepository {
    public String saveLoan(String req) {
        // SELECT * FROM LOANS
        return "saved";
    }
}
"""

SQL_SCHEMA = """-- Database Schema
CREATE TABLE LOANS (
    ID INT PRIMARY KEY,
    CUSTOMER_ID INT,
    AMOUNT DECIMAL,
    STATUS VARCHAR(20)
);
"""


@pytest.fixture(scope="module")
def tri_domain_workspace(tmp_path_factory):
    root = tmp_path_factory.mktemp("tri_domain")

    # 1. Document repo
    docs_dir = root / "docs"
    docs_dir.mkdir(parents=True)
    (docs_dir / "loan_spec.md").write_text(DOC_MARKDOWN, encoding="utf-8")

    # 2. Code repo
    code_dir = root / "backend"
    (code_dir / "src").mkdir(parents=True)
    (code_dir / "src" / "LoanService.java").write_text(JAVA_BACKEND, encoding="utf-8")

    # 3. DB repo (or db folder)
    db_dir = root / "database"
    db_dir.mkdir(parents=True)
    (db_dir / "schema.sql").write_text(SQL_SCHEMA, encoding="utf-8")

    cfg = Config()
    sync.full_index(cfg, docs_dir)
    sync.full_index(cfg, code_dir)
    sync.full_index(cfg, db_dir)

    return docs_dir, code_dir, db_dir


def test_entity_graph_cross_domain(tri_domain_workspace):
    docs_dir, code_dir, db_dir = tri_domain_workspace
    reg = RepoRegistry.create(repos=[docs_dir, code_dir, db_dir])

    res = reg.entity_graph("loan")

    assert res["entity"] == "loan"
    counts = res["counts"]
    # Should find document sections, code symbols, and database entities
    assert counts["doc"] >= 1
    assert counts["code"] >= 1
    assert counts["edges"] >= 1

    # Verify Mermaid markup was generated
    mermaid = res["mermaid"]
    assert "flowchart LR" in mermaid
    assert "Documentation" in mermaid
    assert "Backend Implementation" in mermaid

    # Check node categories
    categories = {n["category"] for n in res["nodes"]}
    assert "doc" in categories
    assert "code" in categories


def test_entity_graph_empty_query(tri_domain_workspace):
    docs_dir, code_dir, db_dir = tri_domain_workspace
    reg = RepoRegistry.create(repos=[docs_dir, code_dir, db_dir])

    res = reg.entity_graph("")
    assert res["counts"]["edges"] == 0
    assert "cannot be empty" in res["mermaid"]


def test_mcp_entity_graph_tool(tri_domain_workspace):
    docs_dir, code_dir, db_dir = tri_domain_workspace
    reg = RepoRegistry.create(repos=[docs_dir, code_dir, db_dir])
    server = build_server(reg)

    async def go():
        from fastmcp import Client
        async with Client(server) as client:
            res = await client.call_tool("entity_graph", {"entity": "loan"})
            data = res.data if hasattr(res, "data") else res
            assert data["entity"] == "loan"
            assert data["counts"]["doc"] >= 1
            assert "usage_hint" in data

    asyncio.run(go())
