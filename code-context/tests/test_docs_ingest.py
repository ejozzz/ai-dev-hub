"""Tests for document ingestion (docs_ingest: convert + ingest + ingest_docs tool)."""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
import zipfile
import pytest

from code_context.docs_ingest.convert import convert_folder
from code_context.docs_ingest.docx_to_md import docx_to_markdown
from code_context.docs_ingest.ingest import default_out_dir, run_docs_ingest
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server


def test_default_out_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("CODE_CONTEXT_DOCS_OUT", raising=False)
    p = default_out_dir("test-repo")
    assert p == Path(os.path.expanduser("~")) / ".code-context" / "docs" / "test-repo"

    override = tmp_path / "custom_docs"
    monkeypatch.setenv("CODE_CONTEXT_DOCS_OUT", str(override))
    p2 = default_out_dir("test-repo")
    assert p2 == override / "test-repo"


def test_convert_folder_md_and_txt_passthrough(tmp_path):
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    (src / "guide.md").write_text("# Guide\n\nStep 1", encoding="utf-8")
    (src / "notes.txt").write_text("Plain text notes", encoding="utf-8")
    sub = src / "sub"
    sub.mkdir()
    (sub / "nested.md").write_text("## Subsection", encoding="utf-8")

    res = convert_folder(str(src), str(out))
    assert res["md"] == 2
    assert res["txt"] == 1
    assert (out / "guide.md").is_file()
    assert (out / "notes.txt").is_file()
    assert (out / "sub" / "nested.md").is_file()
    assert len(res["written"]) == 3
    assert len(res["errors"]) == 0


def test_run_docs_ingest(tmp_path):
    src = tmp_path / "app_specs"
    src.mkdir()
    (src / "spec.md").write_text("# App Specification", encoding="utf-8")

    # 1. Invalid dir
    with pytest.raises(ValueError, match="not a directory"):
        run_docs_ingest(str(tmp_path / "nonexistent"))

    # 2. Valid dir, auto repo_name derived
    res = run_docs_ingest(str(src), out_dir=str(tmp_path / "out_specs"))
    assert res["repo_name"] == "app_specs-docs"
    assert res["total_written"] == 1
    assert res["stats"]["md"] == 1
    assert Path(res["target_dir"]).is_dir()
    assert (Path(res["target_dir"]) / "spec.md").exists()


def _make_dummy_docx(path: Path, title: str, text: str):
    """Create a minimal valid .docx zip with document.xml."""
    doc_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr>
        <w:pStyle w:val="Heading1"/>
      </w:pPr>
      <w:r><w:t>{title}</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>{text}</w:t></w:r>
    </w:p>
  </w:body>
</w:document>
"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


def test_docx_to_md_conversion(tmp_path):
    docx_file = tmp_path / "sample.docx"
    _make_dummy_docx(docx_file, "Disbursement Flow", "Step 1: Check account balance.")
    md = docx_to_markdown(str(docx_file))
    assert "# Disbursement Flow" in md
    assert "Step 1: Check account balance." in md


def _data(result):
    return getattr(result, "data", None)


def _run(coro):
    return asyncio.run(coro)


def test_mcp_ingest_docs_tool(tmp_path):
    from fastmcp import Client

    async def go():
        # Setup source doc directory
        src = tmp_path / "business_docs"
        src.mkdir()
        _make_dummy_docx(src / "trading.docx", "Order Processing", "Workflow for commodity trade.")
        (src / "rules.md").write_text("## Eligibility Rules\n\nMin salary: 3000", encoding="utf-8")

        target = tmp_path / "out_indexed_docs"

        reg = RepoRegistry.create(repos=[])
        mcp = build_server(reg)

        async with Client(mcp) as c:
            tools = {t.name for t in await c.list_tools()}
            assert "ingest_docs" in tools

            # Execute ingest_docs synchronously
            res = _data(await c.call_tool(
                "ingest_docs",
                {
                    "source_path": str(src),
                    "repo_name": "test-docs",
                    "target_dir": str(target),
                    "background": False,
                },
            ))

            assert res["repo"] == "test-docs"
            assert res["docs"]["total_written"] == 2
            assert res["docs"]["stats"]["docx"] == 1
            assert res["docs"]["stats"]["md"] == 1
            assert res["index_job"]["status"] == "done"

            # Verify repository was registered live in the registry
            assert "test-docs" in reg.names()

            # Query the newly indexed documents
            search_res = _data(await c.call_tool(
                "search_code",
                {"query": "Order Processing", "repo": "test-docs"},
            ))
            assert search_res["count"] >= 1
            assert any("trading" in r.get("path", "").lower() for r in search_res["results"])

    _run(go())


def test_is_docs_only_dir(tmp_path):
    from code_context.docs_ingest.ingest import is_docs_only_dir

    doc_dir = tmp_path / "only_docs"
    doc_dir.mkdir()
    (doc_dir / "test.docx").write_bytes(b"dummy")
    assert is_docs_only_dir(doc_dir) is True

    code_dir = tmp_path / "mixed"
    code_dir.mkdir()
    (code_dir / "test.docx").write_bytes(b"dummy")
    (code_dir / "test.py").write_text("print('hello')", encoding="utf-8")
    assert is_docs_only_dir(code_dir) is False

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert is_docs_only_dir(empty_dir) is False


def test_index_repo_auto_detects_docs(tmp_path):
    from fastmcp import Client

    async def go():
        doc_src = tmp_path / "user_manuals"
        doc_src.mkdir()
        _make_dummy_docx(doc_src / "manual.docx", "User Manual", "Step 1: Login to portal.")

        reg = RepoRegistry.create(repos=[])
        mcp = build_server(reg)

        async with Client(mcp) as c:
            # Calling standard index_repo on doc-only directory should auto-detect and ingest!
            res = _data(await c.call_tool(
                "index_repo",
                {"path": str(doc_src), "background": False},
            ))

            assert res.get("docs_ingested") is True
            assert "user_manuals" in reg.names()

    _run(go())
