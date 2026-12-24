"""Tests for persistent Agent Personas and cross-IDE configuration export."""
import json
from pathlib import Path
import pytest
from mcp_memory.db import MemoryDB, project_identity
from mcp_memory.engine import MemoryEngine
from mcp_memory.exporter import export_agent_roster_for_ide
from mcp_memory.models import AgentPersonaItem


@pytest.fixture
def memory_db(tmp_path):
    return MemoryDB(db_path=tmp_path / "test_personas.db")


def test_default_roster_seeded_on_init(memory_db):
    personas = memory_db.list_agent_personas()
    assert len(personas) >= 17
    names = {p.name for p in personas}
    expected = {
        "archie", "rex", "bill", "sam", "mike", "mark", "jay", "pete",
        "alex", "brian", "dana", "gabe", "grek", "missy", "reno", "thor", "flutter_a11y_agent"
    }
    assert expected.issubset(names)

    archie = memory_db.get_agent_persona("archie")
    assert archie is not None
    assert archie.role == "Lead Onboarding Architect"
    assert "360° Repository Discovery" in archie.system_prompt
    assert "code-context" in archie.tools_required
    assert "mcp-memory" in archie.tools_required

    alex = memory_db.get_agent_persona("alex")
    assert alex is not None
    assert alex.role == "Expert API Design Agent"


def test_upsert_and_get_agent_persona(memory_db):
    custom = memory_db.upsert_agent_persona(
        name="custom-worker",
        role="Custom Specialist",
        description="Handles custom domain tasks",
        system_prompt="You are a custom specialist agent.",
        tools_required=["read_file", "search_web"]
    )
    assert custom.name == "custom-worker"
    assert custom.role == "Custom Specialist"

    fetched = memory_db.get_agent_persona("custom-worker")
    assert fetched is not None
    assert fetched.description == "Handles custom domain tasks"
    assert fetched.tools_required == ["read_file", "search_web"]

    # Update persona
    updated = memory_db.upsert_agent_persona(
        name="custom-worker",
        role="Senior Custom Specialist",
        description="Updated description",
        system_prompt="Updated prompt",
        tools_required=["read_file"]
    )
    assert updated.role == "Senior Custom Specialist"
    refetched = memory_db.get_agent_persona("custom-worker")
    assert refetched.role == "Senior Custom Specialist"


def test_project_scoped_persona_override(memory_db):
    memory_db.upsert_agent_persona(
        name="tester",
        role="Global QA",
        description="Global test agent",
        system_prompt="Test globally",
        project_name=None
    )
    memory_db.upsert_agent_persona(
        name="tester",
        role="Project QA Specialist",
        description="Scoped to project alpha",
        system_prompt="Test specifically for Alpha",
        project_name="project-alpha"
    )

    global_tester = memory_db.get_agent_persona("tester")
    assert global_tester.role == "Global QA"

    scoped_tester = memory_db.get_agent_persona("tester", project_name="project-alpha")
    assert scoped_tester.role == "Project QA Specialist"

    roster_alpha = memory_db.list_agent_personas(project_name="project-alpha")
    tester_in_alpha = next(p for p in roster_alpha if p.name == "tester")
    assert tester_in_alpha.role == "Project QA Specialist"


def test_delete_agent_persona(memory_db):
    memory_db.upsert_agent_persona(
        name="temp-agent",
        role="Temporary Worker",
        description="To be deleted",
        system_prompt="Short lived"
    )
    assert memory_db.get_agent_persona("temp-agent") is not None

    deleted = memory_db.delete_agent_persona("temp-agent")
    assert deleted is True
    assert memory_db.get_agent_persona("temp-agent") is None


def test_dossier_and_briefing_include_roster(memory_db, tmp_path):
    memory_db.add_project("alpha", "Alpha Summary", ["python"])
    dossier = memory_db.get_project_dossier("alpha")
    assert "agent_roster" in dossier
    assert any(p["name"] == "archie" for p in dossier["agent_roster"])

    engine = MemoryEngine(memory_db)
    briefing = engine.briefing("alpha", max_chars=4000)
    assert "Available Team Roster" in briefing
    assert "Archie" in briefing


def test_export_agent_roster_for_ide(memory_db, tmp_path):
    personas = memory_db.list_agent_personas()
    target_dir = tmp_path / "workspace"

    # Export all IDE formats
    result = export_agent_roster_for_ide(personas, ide="all", target_dir=str(target_dir))
    assert result["status"] == "success"
    assert result["agents_count"] >= 8

    cursor_rule = target_dir / ".cursor" / "rules" / "agent_roster.mdc"
    claude_rule = target_dir / ".claude" / "rules" / "agent_roster.md"
    claude_md = target_dir / "CLAUDE.md"
    antigravity_rule = target_dir / ".agents" / "rules" / "agent_roster.md"
    copilot_rule = target_dir / ".github" / "copilot-instructions.md"
    windsurf_rule = target_dir / ".windsurfrules"
    roster_md = target_dir / "AGENT_ROSTER.md"

    assert cursor_rule.exists()
    assert "alwaysApply: true" in cursor_rule.read_text(encoding="utf-8")
    assert "Archie" in cursor_rule.read_text(encoding="utf-8")

    assert claude_rule.exists()
    assert "Archie" in claude_rule.read_text(encoding="utf-8")
    assert claude_md.exists()
    assert "Multi-Agent Team" in claude_md.read_text(encoding="utf-8")

    assert antigravity_rule.exists()
    assert "Archie" in antigravity_rule.read_text(encoding="utf-8")

    assert copilot_rule.exists()
    assert "@archie" in copilot_rule.read_text(encoding="utf-8")

    assert windsurf_rule.exists()
    assert "Archie" in windsurf_rule.read_text(encoding="utf-8")

    assert roster_md.exists()
    assert "Lead Onboarding Architect" in roster_md.read_text(encoding="utf-8")
