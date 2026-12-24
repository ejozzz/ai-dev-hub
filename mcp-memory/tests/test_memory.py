"""Tests for MCP-Memory core functionality."""

import tempfile
import pytest
from pathlib import Path
from mcp_memory.db import MemoryDB
from mcp_memory.models import MemoryType, MemoryCategory, StyleCategory
from mcp_memory.scrubber import scrub_text


@pytest.fixture
def temp_db():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "test_memory.db"
        yield MemoryDB(str(db_path))


def test_scrubber_redaction():
    text = "Here is my secret token: ghp_1234567890abcdef1234567890abcdef1234 and password='SuperSecretPassword123'"
    scrubbed = scrub_text(text)
    assert "ghp_" not in scrubbed
    assert "[REDACTED_GITHUB_TOKEN]" in scrubbed
    assert "[REDACTED_SECRET]" in scrubbed


def test_add_and_search_mistake(temp_db):
    mem = temp_db.add_memory(
        memory_type=MemoryType.MISTAKE,
        trigger_pattern="running oracle queries with multiple threads",
        content="Shared cursor across threads caused ORA-01000 maximum open cursors exceeded",
        correction="Use dedicated connection pooling with session per worker",
        category=MemoryCategory.DATABASE,
        severity=3,
    )
    assert mem.id is not None

    # Search by keyword
    results = temp_db.search_memories("oracle cursor threads")
    assert len(results) == 1
    assert results[0].severity == 3
    assert "session per worker" in results[0].correction


def test_style_learning_confidence(temp_db):
    # First observation (implicit)
    style1 = temp_db.upsert_style(
        aspect="css_framework",
        preferred_pattern="Vanilla CSS with BEM naming",
        avoid_pattern="Tailwind CSS",
        source="implicit",
    )
    assert style1.confidence == 0.5
    assert style1.evidence_count == 1

    # Second observation reinforces confidence
    style2 = temp_db.upsert_style(
        aspect="css_framework",
        preferred_pattern="Vanilla CSS with BEM naming",
        avoid_pattern="Tailwind CSS",
        source="implicit",
    )
    assert style2.confidence == 0.65
    assert style2.evidence_count == 2


def test_project_cataloging_and_core_functionality(temp_db):
    proj = temp_db.add_project(
        name="RHEL-MCP",
        summary="Remote RHEL command execution and system monitoring via SSH",
        tech_stack=["Python", "FastMCP", "Paramiko"],
        core_functionality=[
            "Execute arbitrary bash commands on RHEL hosts securely",
            "Monitor CPU, RAM, and disk utilization metrics",
            "Tail system logs via SSH streams",
        ],
        key_modules=["server.py", "ssh_client.py", "metrics.py"],
        architecture_notes="Uses Paramiko SSH connection pooling with keepalive packets to prevent timeout drops.",
        root_path="/d/GitLab/context-system/RHEL-MCP",
    )
    assert proj.name == "RHEL-MCP"
    assert len(proj.core_functionality) == 3
    assert "ssh_client.py" in proj.key_modules

    # Attach a mistake memory to this project
    temp_db.add_memory(
        memory_type=MemoryType.MISTAKE,
        trigger_pattern="SSH channel timeout during long command",
        content="Paramiko socket hung without keepalive",
        correction="Enable transport.set_keepalive(30)",
        project_name="RHEL-MCP",
        severity=2,
    )

    # Fetch full dossier
    dossier = temp_db.get_project_dossier("RHEL-MCP")
    assert dossier is not None
    assert dossier["project"]["name"] == "RHEL-MCP"
    assert len(dossier["project"]["core_functionality"]) == 3
    assert len(dossier["memories"]) == 1
    assert "set_keepalive" in dossier["memories"][0]["correction"]


def test_scanner_auto_discovery():
    from mcp_memory.scanner import detect_tech_stack, extract_readme_summary
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        p = Path(tmpdir)
        (p / "pyproject.toml").write_text('[project]\ndependencies = ["fastmcp", "sqlite-vec"]', encoding="utf-8")
        (p / "README.md").write_text("# TestApp\n\nAI test application.\n\n## Key Features\n- Realtime streaming\n- Offline caching", encoding="utf-8")

        stack = detect_tech_stack(p)
        assert "FastMCP" in stack
        assert "SQLite" in stack

        summary, features = extract_readme_summary(p)
        assert "AI test application" in summary
        assert len(features) == 2
        assert "Realtime streaming" in features


def test_cross_project_mistake_recall(temp_db):
    # A mistake was made in Project Alpha
    temp_db.add_memory(
        memory_type=MemoryType.MISTAKE,
        trigger_pattern="calling subprocess run without timeout parameter",
        content="Subprocess command hung indefinitely blocking the worker thread",
        correction="Always pass timeout=30 to subprocess.run",
        project_name="project-alpha",
        severity=3,
    )

    # Developer is now working in Project Beta (different project entirely)
    # Search for subprocess execution in Project Beta
    results = temp_db.search_memories(query="subprocess run hang timeout", project_name="project-beta")
    
    # The mistake from Project Alpha MUST be recalled in Project Beta!
    assert len(results) >= 1
    assert results[0].project_name == "project-alpha"
    assert "timeout=30" in results[0].correction
