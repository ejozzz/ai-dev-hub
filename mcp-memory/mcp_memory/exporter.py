"""Cross-IDE Agent Persona & Rule Exporter.

Translates agent personas stored in mcp-memory into native configuration and rules
for various AI coding assistants (Cursor, Claude Code, Antigravity, GitHub Copilot, Windsurf).
"""
import os
from pathlib import Path
from typing import List
from mcp_memory.models import AgentPersonaItem


def _format_markdown_roster(personas: List[AgentPersonaItem]) -> str:
    lines = [
        "# AI Engineering Team Roster",
        "",
        "> Ground truth managed persistently by `mcp-memory`. To retrieve individual agent prompts,",
        "> call `mcp-memory:get_agent_persona(name=...)`.",
        "",
        "## Active Agents",
        ""
    ]
    for p in personas:
        if not p.is_active:
            continue
        tools_str = ", ".join(p.tools_required) if p.tools_required else "Standard tools"
        lines.extend([
            f"### `{p.name}` — {p.role}",
            f"- **Role:** {p.role}",
            f"- **Description:** {p.description}",
            f"- **Tools Required:** `{tools_str}`",
            "",
            "**System Persona:**",
            "```text",
            p.system_prompt.strip(),
            "```",
            ""
        ])
    return "\n".join(lines)


def _format_cursor_rule(personas: List[AgentPersonaItem]) -> str:
    lines = [
        "---",
        "description: Multi-Agent AI Engineering Team & Archie Onboarding System",
        "globs: *",
        "alwaysApply: true",
        "---",
        "# Multi-Agent Engineering Team Roster (Powered by mcp-memory)",
        "",
        "This repository uses a coordinated multi-agent team backed by persistent memory in `mcp-memory`.",
        "When the user mentions an agent by name or when a task matches their specialization, adopt that persona:",
        ""
    ]
    for p in personas:
        if not p.is_active:
            continue
        lines.append(f"- **{p.name.title()} ({p.role}):** {p.description}")
    lines.extend([
        "",
        "## Core Workflows",
        "- **Repository Onboarding:** Say `hi archie` or ask Archie to conduct 360° discovery, interview user, and generate `.context/ARCHITECTURE.md`.",
        "- **Ground-Truth Retrieval:** Query `mcp-memory` tools `get_agent_persona(name=...)`, `get_task_briefing()`, and `query_project_context()` before major changes.",
        "- **Lesson Synchronization:** Always call `record_project_fact()` on new architecture decisions, and `record_mistake()` when resolving bugs."
    ])
    return "\n".join(lines)


def _format_claude_rule(personas: List[AgentPersonaItem]) -> str:
    lines = [
        "# Claude Code Agent Team Instructions (Powered by mcp-memory)",
        "",
        "This project coordinates with a specialized agent team managed in `mcp-memory`.",
        "Whenever user instructions refer to an agent or their role, adopt the persona instructions:",
        ""
    ]
    for p in personas:
        if not p.is_active:
            continue
        lines.append(f"### {p.name.title()} — {p.role}\n{p.description}\n")
    lines.extend([
        "## Memory Operations",
        "- To fetch the full system prompt for any agent: `call mcp-memory get_agent_persona(name=\"<agent_name>\")`.",
        "- Call `get_task_briefing` at session start.",
        "- Checkpoint state via `checkpoint_task` before finishing."
    ])
    return "\n".join(lines)


def _format_copilot_instructions(personas: List[AgentPersonaItem]) -> str:
    lines = [
        "# GitHub Copilot Team Personas",
        "",
        "This workspace defines specialized agent roles managed via `mcp-memory`:",
        ""
    ]
    for p in personas:
        if not p.is_active:
            continue
        lines.append(f"- **@{p.name} ({p.role}):** {p.description}")
    return "\n".join(lines)


def _format_windsurf_rules(personas: List[AgentPersonaItem]) -> str:
    lines = [
        "# Windsurf / Cascade Multi-Agent Rules (mcp-memory)",
        "",
        "When responding, specialize behavior according to the requested agent persona:",
        ""
    ]
    for p in personas:
        if not p.is_active:
            continue
        lines.append(f"- **{p.name.title()} ({p.role}):** {p.description}")
    return "\n".join(lines)


def export_agent_roster_for_ide(personas: List[AgentPersonaItem], ide: str = "all", target_dir: str = ".") -> dict:
    """Exports agent persona rules to disk for the specified IDE or all supported IDEs."""
    target_path = Path(target_dir).expanduser().resolve()
    target_path.mkdir(parents=True, exist_ok=True)
    
    ide_normalized = ide.strip().lower()
    written_files = []

    def write_file(rel_path: str, content: str):
        full_path = target_path / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content.strip() + "\n", encoding="utf-8")
        written_files.append(str(full_path))

    if ide_normalized in ("cursor", "all"):
        write_file(".cursor/rules/agent_roster.mdc", _format_cursor_rule(personas))

    if ide_normalized in ("claude", "claude-code", "all"):
        write_file(".claude/rules/agent_roster.md", _format_claude_rule(personas))
        claude_md = target_path / "CLAUDE.md"
        claude_reference = (
            "\n\n## Multi-Agent Team (mcp-memory)\n"
            "This workspace uses persistent agent personas (Archie, Rex, Bill, Sam, Mike, Mark, Jay, Pete).\n"
            "See `.claude/rules/agent_roster.md` or query `mcp-memory:get_agent_persona` for details.\n"
        )
        if claude_md.exists():
            existing = claude_md.read_text(encoding="utf-8")
            if "Multi-Agent Team (mcp-memory)" not in existing:
                claude_md.write_text(existing + claude_reference, encoding="utf-8")
                written_files.append(str(claude_md))
        else:
            claude_md.write_text("# Project Guidelines\n" + claude_reference, encoding="utf-8")
            written_files.append(str(claude_md))

    if ide_normalized in ("antigravity", "all"):
        write_file(".agents/rules/agent_roster.md", _format_markdown_roster(personas))

    if ide_normalized in ("copilot", "github-copilot", "all"):
        write_file(".github/copilot-instructions.md", _format_copilot_instructions(personas))

    if ide_normalized in ("windsurf", "all"):
        write_file(".windsurfrules", _format_windsurf_rules(personas))

    if ide_normalized in ("markdown", "all"):
        write_file("AGENT_ROSTER.md", _format_markdown_roster(personas))

    return {
        "status": "success",
        "ide": ide_normalized,
        "target_dir": str(target_path),
        "exported_files": written_files,
        "agents_count": len(personas)
    }
