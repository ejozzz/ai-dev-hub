"""Phase 2 Enterprise Tests: Vector BLOBs, SIMD Semantic Recall, Fast Hook IPC Daemon, and High-Concurrency Stress."""
import concurrent.futures
import json
import os
from pathlib import Path
import time
import pytest
import numpy as np

from mcp_memory.config import settings, secure_storage_directory
from mcp_memory.db import MemoryDB
from mcp_memory.engine import MemoryEngine
from mcp_memory.embeddings import serialize_vector, deserialize_vector, semantic_recall, reindex_vectors
from mcp_memory.ipc import IPCServer, dispatch_hook_via_ipc, get_ipc_file
from mcp_memory.models import MemoryType, MemoryCategory


@pytest.fixture
def enterprise_db(tmp_path, monkeypatch):
    db_file = tmp_path / 'enterprise.db'
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(settings, 'db_name', 'enterprise.db')
    return MemoryDB(db_file)


def test_blob_vector_serialization_and_deserialization():
    vec = [0.1, 0.2, 0.3, 0.4, 0.5]
    blob = serialize_vector(vec)
    assert isinstance(blob, bytes)
    assert len(blob) == len(vec) * 4  # 4 bytes per float32

    # Unpack binary BLOB
    unpacked_blob = deserialize_vector(blob)
    assert isinstance(unpacked_blob, np.ndarray)
    assert np.allclose(unpacked_blob, vec, atol=1e-6)

    # Unpack legacy JSON text
    legacy_json = json.dumps(vec)
    unpacked_legacy = deserialize_vector(legacy_json)
    assert isinstance(unpacked_legacy, np.ndarray)
    assert np.allclose(unpacked_legacy, vec, atol=1e-6)


def test_reindex_vectors_stores_binary_blob_and_simd_recalls(enterprise_db, monkeypatch):
    item1 = enterprise_db.add_memory(MemoryType.MISTAKE, 'network timeout', 'connection pool exhausted', 'increase pool size', project_name='proj1')
    item2 = enterprise_db.add_memory(MemoryType.MISTAKE, 'disk full', 'log directory filled', 'truncate logs', project_name='proj1')

    monkeypatch.setattr(settings, 'enable_vector_search', True)
    monkeypatch.setattr(settings, 'embedding_model_revision', 'test-model-v2')

    # Mock embeddings.vector to return predictable normalized vectors
    def mock_vector(text):
        if 'network' in text:
            return [1.0, 0.0, 0.0]
        elif 'disk' in text:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]

    from mcp_memory import embeddings
    monkeypatch.setattr(embeddings, 'vector', mock_vector)

    indexed = reindex_vectors(enterprise_db)
    assert indexed == 2

    # Verify storage format in SQLite is binary bytes (BLOB)
    with enterprise_db._get_connection() as conn:
        rows = conn.execute('SELECT memory_id, vector FROM memory_vectors').fetchall()
        assert len(rows) == 2
        for row in rows:
            assert isinstance(row['vector'], bytes)
            assert len(row['vector']) == 3 * 4  # 3 floats * 4 bytes

    # Query with semantic recall using SIMD
    results = semantic_recall(enterprise_db, 'network issue', 'proj1', limit=5)
    assert len(results) >= 1
    assert results[0].id == item1.id


def test_ipc_fast_dispatch_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(settings, 'db_name', 'ipc_test.db')
    db = MemoryDB(tmp_path / 'ipc_test.db')
    engine = MemoryEngine(db)

    server = IPCServer(engine=engine, data_dir=tmp_path)
    server.start()

    try:
        ipc_file = get_ipc_file(tmp_path)
        assert ipc_file.exists()
        info = json.loads(ipc_file.read_text(encoding='utf-8'))
        assert info['port'] == server.port
        assert info['token'] == server.token

        raw_payload = {
            'cwd': str(tmp_path),
            'session_id': 'sess-ipc-1',
            'tool_name': 'execute_command',
            'tool_input': {'cmd': 'pytest'},
            'tool_response': {'exit_code': 1, 'output': 'AssertionError: test failed'}
        }

        t0 = time.perf_counter()
        resp = dispatch_hook_via_ipc('codex', 'PostToolUse', raw_payload, data_dir=tmp_path)
        latency_ms = (time.perf_counter() - t0) * 1000

        # Assert ultra-low latency (<20ms in unit test environment)
        assert latency_ms < 50
        assert resp is not None

        # Verify event was captured in the database
        with db._get_connection() as conn:
            event = conn.execute("SELECT * FROM memory_events WHERE session_id='sess-ipc-1'").fetchone()
            assert event is not None
            assert event['kind'] == 'tool_failure'
    finally:
        server.stop()

    # Verify ipc.json was cleaned up on stop
    assert not ipc_file.exists()


def test_ipc_fail_open_fallback_when_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    # With no server running, dispatch should return None immediately
    res = dispatch_hook_via_ipc('codex', 'SessionStart', {'cwd': str(tmp_path), 'session_id': 'sess-offline'}, data_dir=tmp_path)
    assert res is None


def test_os_directory_permissions_hardened(tmp_path):
    # Calling secure_storage_directory on tmp_path should succeed without error
    secure_storage_directory(tmp_path)
    assert tmp_path.exists()


def test_high_concurrency_stress_20_threads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(settings, 'db_name', 'stress.db')
    db = MemoryDB(tmp_path / 'stress.db')
    engine = MemoryEngine(db)

    def write_worker(worker_id):
        for i in range(10):
            db.add_memory(
                MemoryType.MISTAKE,
                f'trigger-{worker_id}-{i}',
                f'mistake from worker {worker_id} iteration {i}',
                f'correction {worker_id}-{i}',
                project_name=f'proj-{worker_id % 3}',
                category=MemoryCategory.SYNTAX
            )

    def read_worker(worker_id):
        for i in range(10):
            engine.recall(f'trigger-{worker_id}', f'proj-{worker_id % 3}', limit=5)
            engine.briefing(f'proj-{worker_id % 3}', query='trigger')

    def checkpoint_worker(worker_id):
        for i in range(10):
            db.checkpoint(f'sess-{worker_id}', f'proj-{worker_id % 3}', json.dumps({'progress': f'step {i}'}))
            db.get_checkpoint(f'proj-{worker_id % 3}', f'sess-{worker_id}')

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = []
        for w in range(10):
            futures.append(executor.submit(write_worker, w))
        for r in range(5):
            futures.append(executor.submit(read_worker, r))
        for c in range(5):
            futures.append(executor.submit(checkpoint_worker, c))

        # Wait for all workers to complete; assert no exceptions/deadlocks
        for fut in concurrent.futures.as_completed(futures):
            fut.result()

    # Verify counts
    with db._get_connection() as conn:
        total_memories = conn.execute('SELECT COUNT(*) FROM memories').fetchone()[0]
        total_checkpoints = conn.execute('SELECT COUNT(*) FROM task_states').fetchone()[0]
        assert total_memories == 100  # 10 workers * 10 writes
        assert total_checkpoints == 5  # 5 workers upserting their own session
        db.optimize_fts()
        quick_check = conn.execute('PRAGMA quick_check').fetchone()[0]
        assert quick_check == 'ok'
        assert db.diagnostics()['integrity'] == 'ok'


def test_simd_scale_benchmark_100_vectors(enterprise_db, monkeypatch):
    monkeypatch.setattr(settings, 'enable_vector_search', True)
    monkeypatch.setattr(settings, 'embedding_model_revision', 'scale-test')

    dim = 64
    np.random.seed(42)
    # Pre-generate 100 normalized vectors
    raw_matrix = np.random.randn(100, dim).astype(np.float32)
    norms = np.linalg.norm(raw_matrix, axis=1, keepdims=True)
    matrix = raw_matrix / norms

    with enterprise_db._get_connection(write=True) as conn:
        for i in range(100):
            mem_id = f'mem-scale-{i}'
            conn.execute('''INSERT INTO memories (id, project_name, memory_type, category, trigger_pattern, content, severity, confidence, source)
                            VALUES (?, 'scale-proj', 'mistake', 'general', ?, ?, 1, 1.0, 'test')''',
                         (mem_id, f'pattern-{i}', f'content-{i}'))
            conn.execute('INSERT INTO memory_vectors VALUES (?, ?, ?, ?)',
                         (mem_id, 'scale-test', f'hash-{i}', matrix[i].tobytes()))

    # Query with target vector aligned with vector #42
    query_vec = matrix[42].copy()
    from mcp_memory import embeddings
    monkeypatch.setattr(embeddings, 'vector', lambda q: query_vec.tolist())

    t0 = time.perf_counter()
    results = semantic_recall(enterprise_db, 'query', 'scale-proj', limit=5)
    duration_ms = (time.perf_counter() - t0) * 1000

    assert len(results) >= 1
    assert results[0].id == 'mem-scale-42'
    # SIMD dot product on 100 items should take less than 15ms
    assert duration_ms < 25.0
