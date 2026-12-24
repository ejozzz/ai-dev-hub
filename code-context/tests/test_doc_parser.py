"""Doc ingestion: .md/.txt parse into section symbols; .docx -> markdown extractor."""

from __future__ import annotations

import zipfile

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.parsers.registry import lang_for_path, parser_for_path


def test_doc_extensions_registered():
    assert lang_for_path("UR.md") == "doc"
    assert lang_for_path("notes.txt") == "doc"
    assert lang_for_path("x.markdown") == "doc"


def test_markdown_headings_become_sections():
    p = parser_for_path("PF.md")
    md = (
        "# Order Processing Workflow\n"
        "## Application Initiation\n"
        "text\n"
        "## Order Processing\n"
        "Click Add then Trade.\n"
        "### Trade PF\n"
        "detail\n"
        "## Disbursement Checklist\n"
        "end\n"
    )
    pf = p.parse_file("PF.md", md.encode("utf-8"))
    by_name = {s.name: s for s in pf.symbols}
    assert "Order Processing" in by_name
    assert all(s.kind == "section" for s in pf.symbols)
    # nesting: Trade PF is under Order Processing
    assert by_name["Trade PF"].parent == "Order Processing"
    # top-level subsections parent to the workflow heading
    assert by_name["Application Initiation"].parent == "Order Processing Workflow"


def test_plaintext_no_headings_single_section():
    p = parser_for_path("notes.txt")
    pf = p.parse_file("notes.txt", b"just some plain text\nno headings here\n")
    assert len(pf.symbols) == 1
    assert pf.symbols[0].kind == "section"


def test_indexed_doc_is_searchable(tmp_path):
    """A doc indexed as its own repo has its sections searchable."""
    root = tmp_path / "app-docs"
    (root / "UR").mkdir(parents=True)
    (root / "UR" / "PF.md").write_text(
        "# Order Processing Workflow\n"
        "## List of Workflow Process\n"
        "1. Application Initiation\n"
        "2. CCRIS Data Entry\n"
        "3. Order Processing\n"
        "4. Disbursement Checklist\n"
    )
    sync.full_index(Config(), root)
    c = db.connect(db.db_path_for_repo(root), read_only=True, bootstrap=False)
    try:
        sections = {r["name"] for r in c.execute(
            "SELECT name FROM symbols WHERE kind='section'")}
        assert "List of Workflow Process" in sections
        # the workflow-order text is chunked + searchable via FTS
        n = c.execute(
            "SELECT COUNT(*) FROM chunks WHERE text LIKE '%Order Processing%'").fetchone()[0]
        assert n >= 1
    finally:
        c.close()


# --- .docx -> markdown extractor ---

def _make_docx(path, body_xml: str) -> None:
    """Write a minimal valid .docx with the given <w:body> inner XML."""
    doc = (
        '<?xml version="1.0"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{body_xml}</w:body></w:document>'
    )
    ct = ('<?xml version="1.0"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("word/document.xml", doc)


def test_docx_to_markdown_headings_and_table(tmp_path):
    from code_context.docs_ingest.docx_to_md import docx_to_markdown

    body = (
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Workflow</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>Order Processing</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Click Add then Trade.</w:t></w:r></w:p>'
        '<w:tbl>'
        '<w:tr><w:tc><w:p><w:r><w:t>Step</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:t>Action</w:t></w:r></w:p></w:tc></w:tr>'
        '<w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:t>Add</w:t></w:r></w:p></w:tc></w:tr>'
        '</w:tbl>'
    )
    f = tmp_path / "sample.docx"
    _make_docx(f, body)
    md = docx_to_markdown(str(f))
    assert "# Workflow" in md
    assert "## Order Processing" in md
    assert "Click Add then Trade." in md
    assert "| Step | Action |" in md
    assert "| 1 | Add |" in md
