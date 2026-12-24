"""Local MCP tools. Host hooks supply automatic observations separately."""
from functools import lru_cache
import json
from pathlib import Path
from fastmcp import FastMCP
from mcp_memory.db import project_identity
from mcp_memory.engine import MemoryEngine
from mcp_memory.models import MemoryType, MemoryCategory, StyleCategory
from mcp_memory.scanner import detect_tech_stack, extract_readme_summary

mcp = FastMCP('mcp-memory')
READ = {'readOnlyHint': True, 'destructiveHint': False}
WRITE = {'readOnlyHint': False, 'destructiveHint': False}


@lru_cache(maxsize=1)
def engine():
    return MemoryEngine()


@mcp.tool(annotations=READ)
def recall_memories(query: str, project_name: str | None = None, limit: int = 5, include_cross_project: bool = True) -> dict:
    """Recall evidence. Legacy cross-project behavior is explicit; task briefings use strict checkout scope."""
    records = engine().recall(query, project_name, limit, include_cross_project)
    return {'items': [item.model_dump(mode='json') for item in records], 'cross_project': include_cross_project,
            'notice': 'Candidates are unverified. Confidence is heuristic, not a calibrated probability.'}


@mcp.tool(annotations=WRITE)
def record_mistake(trigger_pattern: str, mistake_description: str, corrected_approach: str,
                   project_name: str | None = None, category: str = 'general', severity: int = 2) -> dict:
    """Record a reported mistake and proposed correction as a candidate lesson."""
    item = engine().db.add_memory(MemoryType.MISTAKE, trigger_pattern, mistake_description,
        corrected_approach, project_name, MemoryCategory(category), severity, source='agent_report', status='candidate')
    return item.model_dump(mode='json')


@mcp.tool(annotations=WRITE)
def learn_style(aspect: str, preferred_pattern: str, avoid_pattern: str | None = None,
                category: str = 'code_style', source: str = 'explicit',
                project_name: str | None = None, evidence_id: str | None = None) -> dict:
    """Record a preference. Explicit means directly user-stated; implicit cannot replace explicit."""
    item = engine().db.upsert_style(aspect, preferred_pattern, avoid_pattern, StyleCategory(category), source, project_name, evidence_id)
    return {'style': item.model_dump(mode='json'), 'confidence_meaning': 'heuristic strength'}


@mcp.tool(annotations=READ)
def get_user_style_profile(project_name: str | None = None) -> dict:
    """Get global preferences plus optional project overrides."""
    return {'styles': [item.model_dump(mode='json') for item in engine().db.get_all_styles(project_name)]}


@mcp.tool(annotations=WRITE)
def record_project_fact(project_name: str, summary: str, tech_stack: list[str],
                        core_functionality: list[str] | None = None, key_modules: list[str] | None = None,
                        architecture_notes: str | None = None, root_path: str | None = None) -> dict:
    """Update project facts. Omitted optional fields preserve previous knowledge."""
    return engine().db.add_project(project_name, summary, tech_stack, core_functionality,
        key_modules, architecture_notes, root_path).model_dump(mode='json')


@mcp.tool(annotations=READ)
def query_project_context(project_name: str) -> dict:
    """Read a bounded project dossier and recent lessons."""
    return engine().db.get_project_dossier(project_name) or {'found': False}


@mcp.tool(annotations=READ)
def list_known_projects(sort_by_recency: bool = True) -> dict:
    """List the private project catalog."""
    return {'projects': [item.model_dump(mode='json') for item in engine().db.list_projects(sort_by_recency)]}


@mcp.tool(annotations=WRITE)
def auto_index_workspace(workspace_dir: str) -> dict:
    """Register immediate child projects from manifests/README; preserve curated projects."""
    path = Path(workspace_dir).expanduser().resolve()
    if not path.is_dir():
        raise ValueError('Workspace does not exist')
    indexed = []
    for child in sorted(path.iterdir()):
        if child.is_dir() and not child.is_symlink() and not child.name.startswith(('.', '__')):
            if engine().db.get_project(child.name):
                continue
            summary, features = extract_readme_summary(child)
            engine().db.add_project(child.name, summary, detect_tech_stack(child), features, root_path=str(child))
            indexed.append(child.name)
    return {'indexed': indexed}


@mcp.tool(annotations=READ)
def get_task_briefing(project_dir: str, query: str = '', session_id: str | None = None, max_chars: int = 6000) -> str:
    """Read bounded context strictly scoped to a canonical checkout plus global preferences."""
    return engine().briefing(project_identity(project_dir), query, session_id, max_chars)


@mcp.tool(annotations=WRITE)
def record_observation(project_dir: str, session_id: str, kind: str, payload: dict,
                       tool_name: str = '', event_id: str | None = None) -> dict:
    """Save reported corrections/state. Verified tool outcomes must come through host hooks."""
    if kind not in ('user_correction', 'task_summary'):
        raise ValueError('Use record_mistake for reports; tool evidence requires a host adapter')
    return engine().observe('mcp_report', session_id, project_identity(project_dir), kind, payload, tool_name, event_id)


@mcp.tool(annotations=WRITE)
def checkpoint_task(project_dir: str, session_id: str, progress: str,
                    unresolved: list[str] | None = None, next_steps: list[str] | None = None) -> dict:
    """Save resumable working state, labeled agent-authored and unverified."""
    content = json.dumps({'progress': progress, 'unresolved': unresolved or [], 'next_steps': next_steps or []}, ensure_ascii=False)
    engine().db.checkpoint(session_id, project_identity(project_dir), content)
    return {'saved': True}


@mcp.tool(annotations=WRITE)
def finalize_task(project_dir: str, session_id: str, summary: str, lessons: list[str] | None = None) -> dict:
    """Save a task summary and candidate lessons, without asserting causal verification."""
    scope = project_identity(project_dir)
    result = engine().observe('mcp_report', session_id, scope, 'task_summary', {'summary': summary})
    saved = [engine().observe('mcp_report', session_id, scope, 'user_correction', {'prompt': lesson}) for lesson in (lessons or [])[:20]]
    return {'summary': result, 'candidate_lessons': saved}


@mcp.tool(annotations=READ)
def inspect_memory(memory_id: str) -> dict:
    """Inspect a record, its evidence and revision history."""
    return engine().db.inspect_memory(memory_id) or {'found': False}


@mcp.tool(annotations=WRITE)
def register_agent_persona(name: str, role: str, description: str, system_prompt: str,
                           tools_required: list[str] | None = None, project_name: str | None = None) -> dict:
    """Register or update an agent persona in persistent memory."""
    persona = engine().db.upsert_agent_persona(name, role, description, system_prompt, tools_required, project_name)
    return persona.model_dump(mode='json')


@mcp.tool(annotations=READ)
def get_agent_persona(name: str, project_name: str | None = None) -> dict:
    """Retrieve an agent persona by name (e.g. 'archie', 'rex', 'sam', 'bill', 'mike', 'mark', 'jay', 'pete')."""
    persona = engine().db.get_agent_persona(name, project_name)
    return persona.model_dump(mode='json') if persona else {'found': False, 'name': name}


@mcp.tool(annotations=READ)
def list_agent_personas(project_name: str | None = None) -> dict:
    """List all registered agent personas available across workspaces or for a specific project."""
    personas = engine().db.list_agent_personas(project_name)
    return {'personas': [p.model_dump(mode='json') for p in personas]}


@mcp.tool(annotations=WRITE)
def export_agent_roster_for_ide(ide: str = 'all', target_dir: str = '.', project_name: str | None = None) -> dict:
    """Export persistent agent personas from memory into native configuration/rule files for Cursor, Claude Code, Antigravity, Copilot, or Windsurf."""
    from mcp_memory.exporter import export_agent_roster_for_ide as do_export
    personas = engine().db.list_agent_personas(project_name)
    return do_export(personas, ide, target_dir)


@mcp.tool(annotations=WRITE)
def revise_memory(memory_id: str, expected_version: int, content: str, correction: str | None = None, status: str = 'candidate') -> dict:
    """Revise with optimistic concurrency and preserve previous versions."""
    return engine().db.revise_memory(memory_id, expected_version, content, correction, status)


@mcp.tool(annotations={'readOnlyHint': False, 'destructiveHint': True})
def forget_memory(memory_id: str | None = None, source_event_id: str | None = None) -> dict:
    """Delete a memory or a source and derived records. Existing backup files are separate."""
    if bool(memory_id) == bool(source_event_id):
        raise ValueError('Provide exactly one memory_id or source_event_id')
    return {'deleted': engine().db.forget_memory(memory_id) if memory_id else engine().db.forget_source(source_event_id)}


_ipc_server = None


def get_ipc_server():
    global _ipc_server
    return _ipc_server


def start_ipc_server(engine_inst=None):
    global _ipc_server
    if _ipc_server is None:
        try:
            from mcp_memory.ipc import IPCServer
            _ipc_server = IPCServer(engine=engine_inst or engine())
            _ipc_server.start()
        except Exception:
            pass
    return _ipc_server


def stop_ipc_server():
    global _ipc_server
    if _ipc_server is not None:
        try:
            _ipc_server.stop()
        except Exception:
            pass
        _ipc_server = None


@mcp.tool(annotations=READ)
def memory_diagnostics(reason: str | None = None) -> dict:
    """Report storage health/capabilities without disclosing memory text."""
    diag = engine().db.diagnostics()
    ipc = get_ipc_server()
    diag['ipc_active'] = bool(ipc and ipc.running)
    if ipc and ipc.running:
        diag['ipc_port'] = ipc.port
    diag['vector_engine'] = 'blob_simd'
    return diag


@mcp.resource('memory://user-style')
def resource_user_style() -> str:
    return json.dumps([item.model_dump(mode='json') for item in engine().db.get_all_styles()])


@mcp.resource('memory://projects')
def resource_projects() -> str:
    return json.dumps([item.model_dump(mode='json') for item in engine().db.list_projects()])


@mcp.resource('memory://agent-roster')
def resource_agent_roster() -> str:
    return json.dumps([item.model_dump(mode='json') for item in engine().db.list_agent_personas()])


def main():
    start_ipc_server(engine())
    try:
        mcp.run()
    finally:
        stop_ipc_server()


if __name__ == '__main__':
    main()
