"""Behavioral regressions and host adapter acceptance tests; no production data."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import os

import pytest
from mcp_memory.config import settings
from mcp_memory.db import MemoryDB, project_identity
from mcp_memory.engine import MemoryEngine
from mcp_memory.hooks import handle, normalize, format_context, HOSTS
from mcp_memory.integrations import generate
from mcp_memory.models import MemoryType
from mcp_memory.scrubber import scrub_text, scrub_value


@pytest.fixture(autouse=True)
def private_offline(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(settings, 'enable_vector_search', False)
    original_connect = socket.socket.connect
    def denied(sock, address, *args, **kwargs):
        # Windows asyncio creates a loopback socketpair internally; no outbound access.
        if isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1'):
            return original_connect(sock, address, *args, **kwargs)
        raise AssertionError('Network access is forbidden in memory tests')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    def deny_outbound(*args, **kwargs):
        raise AssertionError('Outbound network access is forbidden')
    monkeypatch.setattr(socket, 'create_connection', deny_outbound)


@pytest.fixture
def db(tmp_path):
    return MemoryDB(str(tmp_path / 'memory.db'))


def count(db, table='memories'):
    with db._get_connection() as conn:
        return conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]


def add(db, **kwargs):
    return db.add_memory(MemoryType.MISTAKE, kwargs.pop('trigger', 'oracle cursor exhaustion'),
        kwargs.pop('content', 'Use connection pooling'), **kwargs)


@pytest.mark.parametrize('field,value', [('severity', 99), ('severity', 0), ('confidence', -1), ('confidence', 2)])
def test_invalid_write_is_atomic(db, field, value):
    with pytest.raises(ValueError):
        add(db, **{field: value})
    assert count(db) == count(db, 'memory_events') == 0


def test_index_failure_rolls_back_record_and_evidence(db, monkeypatch):
    def failed(*args):
        raise RuntimeError('simulated index failure')
    monkeypatch.setattr(db, '_index_memory', failed)
    with pytest.raises(RuntimeError):
        add(db)
    assert count(db) == count(db, 'memory_events') == 0


def test_populated_legacy_migration_preserves_data(tmp_path):
    path = tmp_path / 'old.db'
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE projects(id TEXT PRIMARY KEY,name TEXT UNIQUE,root_path TEXT,tech_stack TEXT,summary TEXT,created_at TEXT,updated_at TEXT)')
    conn.execute("INSERT INTO projects VALUES ('old','legacy',NULL,'[\"Python\"]','widgetbundler',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)")
    conn.execute('CREATE TABLE user_styles(id TEXT PRIMARY KEY,category TEXT,aspect TEXT UNIQUE,preferred_pattern TEXT,avoid_pattern TEXT,confidence REAL,evidence_count INTEGER,source TEXT,updated_at TEXT)')
    conn.execute("INSERT INTO user_styles VALUES ('s','code_style','css','Vanilla',NULL,0.8,1,'explicit',CURRENT_TIMESTAMP)")
    conn.commit()
    conn.close()
    migrated = MemoryDB(str(path))
    assert migrated.get_project('legacy').summary == 'widgetbundler'
    assert migrated.search_memories('widgetbundler')
    assert migrated.get_all_styles()[0].preferred_pattern == 'Vanilla'
    assert migrated.diagnostics()['integrity'] == 'ok'
    assert MemoryDB(str(path)).get_project('legacy').id == 'old'


def test_newer_database_refuses_downgrade(tmp_path):
    path = tmp_path / 'future.db'
    conn = sqlite3.connect(path)
    conn.execute('PRAGMA user_version=999')
    conn.close()
    with pytest.raises(ValueError, match='newer version'):
        MemoryDB(str(path))


def test_partial_project_update_and_explicit_clear(db):
    db.add_project('app', 'Original', ['Python'], ['Important feature'], ['main.py'], 'Architecture')
    updated = db.add_project('app', 'New summary', ['Python'])
    assert updated.core_functionality == ['Important feature']
    assert updated.key_modules == ['main.py']
    assert updated.architecture_notes == 'Architecture'
    assert db.add_project('app', 'Clear modules', ['Python'], key_modules=[]).key_modules == []


def test_explicit_preference_cannot_be_replaced_by_inference(db):
    first = db.upsert_style('css', 'Vanilla', source='explicit')
    second = db.upsert_style('css', 'Tailwind', source='implicit')
    assert second.preferred_pattern == 'Vanilla'
    assert second.confidence == first.confidence
    assert second.evidence_count == first.evidence_count


def test_preference_confidence_resets_on_explicit_change(db):
    for _ in range(5):
        db.upsert_style('css', 'Vanilla', source='explicit')
    changed = db.upsert_style('css', 'Tailwind', source='explicit')
    assert changed.confidence == 0.8
    assert changed.evidence_count == 1


def test_style_evidence_retry_is_idempotent(db):
    a = db.upsert_style('css', 'Vanilla', evidence_id='same-event')
    b = db.upsert_style('css', 'Vanilla', evidence_id='same-event')
    assert a.evidence_count == b.evidence_count == 1


def test_project_preference_overrides_global_only_in_scope(db):
    db.upsert_style('css', 'Vanilla', source='explicit')
    db.upsert_style('css', 'Tailwind', project_name='app', source='explicit')
    assert db.get_all_styles('app')[0].preferred_pattern == 'Tailwind'
    assert db.get_all_styles('other')[0].preferred_pattern == 'Vanilla'


def test_relevance_beats_severity_and_scope_filter(db):
    specific = add(db, project_name='current', severity=1)
    add(db, trigger='oracle report font color', content='Use contrasting fonts', project_name='other', severity=3)
    assert db.search_memories('oracle cursor exhaustion', 'current')[0].id == specific.id
    assert [m.id for m in db.search_memories('oracle', 'current', include_cross_project=False)] == [specific.id]


@pytest.mark.parametrize('query', ['"', '"""', '(', '***', '---', 'C:\\path\\a.py', 'ORA-01000', 'salah pangkalan data'])
def test_search_never_interprets_fts_operators(db, query):
    add(db)
    db.search_memories(query)


@pytest.mark.parametrize('limit', [-1, 0, 51])
def test_invalid_limits_are_rejected(db, limit):
    with pytest.raises(ValueError):
        db.search_memories('oracle', limit=limit)


def test_revision_conflicts_and_evidence_history(db):
    item = add(db, content='Original')
    revised = db.revise_memory(item.id, 1, 'Corrected', status='active')
    assert revised['version'] == 2
    assert revised['history'][0]['content'] == 'Original'
    assert revised['evidence']
    assert revised['evidence']['kind'] == 'memory_revision'
    assert revised['evidence_id'] != item.evidence_id
    with pytest.raises(ValueError, match='Version conflict'):
        db.revise_memory(item.id, 1, 'Stale writer')


def test_forget_removes_fts_history_and_vectors(db):
    item = add(db)
    db.revise_memory(item.id, 1, 'New oracle memory')
    with db._get_connection(write=True) as conn:
        conn.execute('INSERT INTO memory_vectors VALUES (?,?,?,?)', (item.id, 'test', 'hash', '[1,0]'))
    assert db.forget_memory(item.id)
    assert db.inspect_memory(item.id) is None
    assert db.search_memories('oracle') == []
    assert count(db, 'memory_vectors') == count(db, 'memory_history') == 0
    assert count(db, 'memory_events') == 0


@pytest.mark.parametrize('text', ['password=Abcd1234!SENSITIVE_SUFFIX', 'password="a ! password"',
    'https://user:SuperSecret!@example.invalid', 'Bearer a.b.c!tail'])
def test_credentials_removed_before_storage(db, text):
    item = add(db, content=text)
    assert 'SENSITIVE_SUFFIX' not in item.content
    assert 'SuperSecret' not in item.content
    assert 'a ! password' not in item.content
    assert 'a.b.c!tail' not in item.content


def test_nested_secret_values_redacted():
    assert scrub_value({'items': [{'password': 'x!y@z'}]})['items'][0]['password'] == '[REDACTED_SECRET]'


def payload(host, event, session, cwd, code=None, command='python -m pytest', prompt=None):
    if host == 'antigravity':
        result = {'conversationId': session, 'workspacePaths': [str(cwd)], 'toolCall': {'name': 'run_command', 'args': {'CommandLine': command}}}
        if code is not None:
            result['error'] = 'exit status 1' if code else ''
    else:
        result = {'hook_event_name': event, 'session_id': session, 'cwd': str(cwd),
                  'tool_name': 'Bash', 'tool_input': {'command': command}, 'tool_response': {'exit_code': code, 'output': 'test result'}}
    if prompt:
        result['prompt'] = prompt
    return result


@pytest.mark.parametrize('host', HOSTS)
def test_automatic_failure_recovery_and_fresh_session_recall(db, tmp_path, host):
    engine = MemoryEngine(db)
    failing = payload(host, 'PostToolUse', 'old', tmp_path, 1)
    handle(host, failing, engine, 'PostToolUse')
    handle(host, failing, engine, 'PostToolUse')  # retry does not duplicate evidence
    assert count(db) == 1
    handle(host, payload(host, 'PostToolUse', 'old', tmp_path, 0), engine, 'PostToolUse')
    memories = db.search_memories('pytest', project_identity(str(tmp_path)), include_cross_project=False)
    assert len(memories) == 1
    assert memories[0].verified_at
    assert 'causal fix' in memories[0].correction
    briefing = handle(host, payload(host, 'SessionStart', 'fresh', tmp_path), MemoryEngine(MemoryDB(db.db_path)), 'SessionStart')
    assert 'completed successfully' in briefing


def test_unrelated_success_is_not_a_verified_fix(db, tmp_path):
    engine = MemoryEngine(db)
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path, 1), engine)
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path, 0, command='echo hello'), engine)
    with db._get_connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM memories WHERE verified_at IS NOT NULL').fetchone()[0] == 0


def test_background_launch_does_not_establish_success(db, tmp_path):
    engine = MemoryEngine(db)
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path, 1), engine)
    raw = payload('codex', 'PostToolUse', 's', tmp_path)
    raw['tool_response'] = {'session_id': 123, 'exit_code': None, 'output': 'running'}
    handle('codex', raw, engine)
    with db._get_connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM memory_events WHERE kind=\'tool_success\'').fetchone()[0] == 0


def test_codex_exec_cmd_and_nested_json_result(db, tmp_path):
    engine = MemoryEngine(db)
    raw = payload('codex', 'PostToolUse', 's', tmp_path, 1)
    raw['tool_input'] = {'cmd': 'python -m pytest'}
    raw['tool_response'] = {'content': [{'type': 'text', 'text': json.dumps({'exit_code': 1, 'output': 'failed'})}]}
    handle('codex', raw, engine)
    raw['tool_response'] = {'content': [{'type': 'text', 'text': json.dumps({'exit_code': 0, 'output': 'passed'})}]}
    handle('codex', raw, engine)
    record = db.search_memories('pytest')[0]
    assert record.verified_at


def test_invalid_hook_payload_fails_open_without_database_write(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, DATA_DIR=str(tmp_path), PYTHONPATH=str(root), PYTHONDONTWRITEBYTECODE='1')
    completed = subprocess.run([sys.executable, str(root / 'hook_entry.py'), '--host', 'codex'],
        input='not-json', text=True, capture_output=True, env=env, timeout=20)
    assert completed.returncode == 0
    assert json.loads(completed.stdout) == {}
    assert not (tmp_path / 'memory.db').exists()


def test_user_correction_saved_without_save_request(db, tmp_path):
    engine = MemoryEngine(db)
    raw = payload('qoder', 'UserPromptSubmit', 's', tmp_path, prompt='That is wrong; use project-specific settings instead')
    handle('qoder', raw, engine)
    matches = db.search_memories('project settings')
    assert matches[0].status == 'candidate'
    assert matches[0].source == 'user_message'


def test_no_cross_project_recovery_or_briefing(db, tmp_path):
    engine = MemoryEngine(db)
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path / 'a', 1), engine)
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path / 'b', 0), engine)
    assert 'Observed tool failure' not in engine.briefing(project_identity(str(tmp_path / 'b')))


def test_hooks_do_not_learn_from_memory_operations(db, tmp_path):
    engine = MemoryEngine(db)
    raw = payload('codex', 'PostToolUse', 's', tmp_path, 1)
    raw['tool_name'] = 'mcp__mcp_memory__record_mistake'
    handle('codex', raw, engine)
    assert count(db, 'memory_events') == 0


def test_source_forgetting_removes_derived_recovery(db, tmp_path):
    engine = MemoryEngine(db)
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path, 1), engine)
    with db._get_connection() as conn:
        failure_id = conn.execute("SELECT id FROM memory_events WHERE kind='tool_failure'").fetchone()[0]
    handle('codex', payload('codex', 'PostToolUse', 's', tmp_path, 0), engine)
    assert db.forget_source(failure_id) == 2
    assert db.search_memories('pytest') == []


def test_checkpoint_resume_and_context_bound(db, tmp_path):
    scope = project_identity(str(tmp_path))
    db.checkpoint('old', scope, 'Investigating cursor pooling; next run focused tests')
    text = MemoryEngine(db).briefing(scope, max_chars=500)
    assert 'cursor pooling' in text
    assert len(text) <= 500


def test_concurrent_writers_preserve_records(db):
    def write(index):
        return add(db, trigger='parallel ' + str(index)).id
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(write, range(20)))
    assert len(set(ids)) == count(db) == 20


def test_backup_restores_independent_private_database(db, tmp_path):
    add(db, content='Durable oracle lesson')
    backup = tmp_path / 'backup.db'
    db.backup(backup)
    assert MemoryDB(str(backup)).search_memories('Durable')
    with pytest.raises(ValueError):
        db.backup(backup)


def test_integration_generation_is_review_only(tmp_path):
    out = tmp_path / 'profiles'
    result = generate(out, python=sys.executable, windows=False)
    assert result['installed'] is False
    assert len(result['generated']) == 5
    kiro = json.loads((out / 'kiro.hooks.json').read_text())
    assert kiro['version'] == 'v1'
    assert any(h['trigger'] == 'PostToolUse' for h in kiro['hooks'])
    antigravity = json.loads((out / 'antigravity.hooks.json').read_text())
    assert 'PreInvocation' in antigravity['private-mcp-memory']
    assert '--event' in antigravity['private-mcp-memory']['PostToolUse'][0]['hooks'][0]['command']


def test_missing_local_model_never_downloads(db, monkeypatch):
    from mcp_memory.embeddings import local_model
    local_model.cache_clear()
    monkeypatch.setattr(settings, 'enable_vector_search', True)
    monkeypatch.setattr(settings, 'embedding_model_path', None)
    with pytest.raises(ValueError, match='downloads are disabled'):
        MemoryEngine(db).recall('oracle')


def test_hook_subprocess_stores_correction_and_returns_host_json(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, DATA_DIR=str(tmp_path), PYTHONPATH=str(root), PYTHONDONTWRITEBYTECODE='1')
    raw = payload('codex', 'UserPromptSubmit', 's', tmp_path, prompt='Wrong approach; use a connection pool instead')
    completed = subprocess.run([sys.executable, str(root / 'hook_entry.py'), '--host', 'codex'],
        input=json.dumps(raw), text=True, capture_output=True, env=env, timeout=20)
    assert completed.returncode == 0, completed.stderr
    response = json.loads(completed.stdout)
    assert 'connection pool' in response['hookSpecificOutput']['additionalContext']
    assert MemoryDB(str(tmp_path / 'memory.db')).search_memories('connection pool')


def test_mcp_runtime_lists_tools_and_executes_diagnostics(tmp_path):
    from fastmcp import Client
    from mcp_memory.server import mcp, engine as server_engine
    server_engine.cache_clear()
    async def exercise():
        async with Client(mcp) as client:
            tools = await client.list_tools()
            assert 'get_task_briefing' in {tool.name for tool in tools}
            result = await client.call_tool('memory_diagnostics', {})
            assert 'schema_version' in result.content[0].text
            brief = await client.call_tool('get_task_briefing', {'project_dir': str(tmp_path)})
            assert 'PRIVATE MEMORY EVIDENCE' in brief.content[0].text
    asyncio.run(exercise())
    server_engine.cache_clear()


@pytest.mark.skipif(os.name != 'nt', reason='Windows launcher acceptance')
def test_windows_generated_command_preserves_unicode_and_spaces(tmp_path):
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / 'profiles with spaces'
    generate(output, root, sys.executable, windows=True)
    config = json.loads((output / 'codex.hooks.json').read_text())
    command = config['hooks']['UserPromptSubmit'][0]['hooks'][0]['command']
    env = dict(os.environ, DATA_DIR=str(tmp_path / 'private'), PYTHONDONTWRITEBYTECODE='1')
    raw = payload('codex', 'UserPromptSubmit', 'unicode', tmp_path, prompt='Jangan guna pendekatan salah; prefer pangkalan data khusus')
    completed = subprocess.run(command, shell=True, input=json.dumps(raw, ensure_ascii=False).encode('utf-8'),
        capture_output=True, env=env, timeout=20)
    assert completed.returncode == 0, completed.stderr.decode('utf-8', errors='replace')
    response = json.loads(completed.stdout.decode('utf-8'))
    assert 'pangkalan data' in response['hookSpecificOutput']['additionalContext']


def test_semantic_fusion_is_scoped_and_vectors_invalidate_on_revision(db, monkeypatch):
    from mcp_memory import embeddings
    relevant = add(db, trigger='socket starvation', content='No lexical overlap', project_name='current')
    unrelated = add(db, trigger='socket starvation', content='Other project', project_name='other')
    with db._get_connection(write=True) as conn:
        for item in (relevant, unrelated):
            conn.execute('INSERT INTO memory_vectors VALUES (?,?,?,?)', (item.id, 'fixture-v1', 'hash', '[1,0]'))
    monkeypatch.setattr(settings, 'enable_vector_search', True)
    monkeypatch.setattr(settings, 'embedding_model_revision', 'fixture-v1')
    monkeypatch.setattr(embeddings, 'vector', lambda text: [1.0, 0.0])
    records = MemoryEngine(db).recall('different words', 'current')
    assert [item.id for item in records] == [relevant.id]
    db.revise_memory(relevant.id, 1, 'Replaced fact')
    assert MemoryEngine(db).recall('different words', 'current') == []


def test_real_failed_test_then_fix_is_remembered_without_save_request(db, tmp_path):
    module = tmp_path / 'example.py'
    module.write_text('def answer():\n    return 1\n')
    (tmp_path / 'test_example.py').write_text('import unittest\nfrom example import answer\nclass Check(unittest.TestCase):\n    def test_answer(self):\n        self.assertEqual(answer(), 2)\n')
    learner = MemoryEngine(db)
    command = [sys.executable, '-B', '-m', 'unittest', 'discover', '-v']
    first = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=15)
    assert first.returncode != 0
    raw = payload('codex', 'PostToolUse', 'real-session', tmp_path)
    raw['tool_input'] = {'cmd': 'python -B -m unittest discover -v'}
    raw['tool_response'] = {'exit_code': first.returncode, 'output': first.stderr}
    handle('codex', raw, learner)
    module.write_text('def answer():\n    return 2\n')
    second = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=15)
    assert second.returncode == 0
    raw['tool_response'] = {'exit_code': second.returncode, 'output': second.stderr}
    handle('codex', raw, learner)
    fresh = MemoryEngine(MemoryDB(db.db_path)).briefing(project_identity(str(tmp_path)), 'unittest')
    assert 'completed successfully' in fresh
    assert 'causal fix' in fresh
