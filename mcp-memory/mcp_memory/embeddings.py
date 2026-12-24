"""Optional local-file-only embeddings; lexical core has no model dependency.

Enterprise Edition: Vector embeddings stored as compact float32 binary BLOBs
with SIMD-accelerated matrix similarity search and backward compatibility.
"""
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
try:
    import numpy as np
except ImportError:
    np = None

from mcp_memory.config import settings
from mcp_memory.models import MemoryItem


@lru_cache(maxsize=1)
def local_model():
    path = settings.embedding_model_path
    if not path or not Path(path).is_dir() or not settings.embedding_model_revision:
        raise ValueError('Semantic search requires an existing local model directory and EMBEDDING_MODEL_REVISION; downloads are disabled')
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(str(Path(path).resolve()), local_files_only=True, trust_remote_code=False, device='cpu')


def vector(text):
    return [float(value) for value in local_model().encode(text, normalize_embeddings=True)]


def serialize_vector(vec) -> bytes:
    """Pack vector to compact binary float32 bytes."""
    if np is not None:
        return np.asarray(vec, dtype=np.float32).tobytes()
    import struct
    return struct.pack(f'{len(vec)}f', *vec)


def deserialize_vector(raw: bytes | str | memoryview):
    """Unpack binary float32 BLOB or legacy JSON text into a vector array."""
    if isinstance(raw, (bytes, memoryview)):
        if np is not None:
            return np.frombuffer(raw, dtype=np.float32)
        import struct
        return list(struct.unpack(f'{len(raw)//4}f', raw))
    elif isinstance(raw, str):
        # Backward compatibility for existing JSON-serialized vectors
        parsed = json.loads(raw)
        if np is not None:
            return np.array(parsed, dtype=np.float32)
        return parsed
    raise TypeError(f'Unsupported vector storage type: {type(raw)}')


def reindex_vectors(db):
    if not settings.enable_vector_search:
        raise ValueError('Set ENABLE_VECTOR_SEARCH=true and configure local model assets first')
    with db._get_connection() as conn:
        rows = conn.execute("SELECT * FROM memories WHERE status IN ('active','candidate')").fetchall()
    count = 0
    for row in rows:
        text = row['trigger_pattern'] + '\n' + row['content'] + '\n' + (row['correction'] or '')
        encoded = serialize_vector(vector(text))
        digest = hashlib.sha256(text.encode()).hexdigest()
        with db._get_connection(write=True) as conn:
            # Do not attach a stale embedding if a concurrent writer revised/deleted this record.
            current = conn.execute('SELECT version FROM memories WHERE id=?', (row['id'],)).fetchone()
            if current and current[0] == row['version']:
                conn.execute('INSERT OR REPLACE INTO memory_vectors VALUES (?,?,?,?)', (row['id'], settings.embedding_model_revision, digest, encoded))
                count += 1
    return count


def semantic_recall(db, query, project_name, limit, include_cross_project=False):
    raw_q = vector(query)
    with db._get_connection() as conn:
        sql = "SELECT m.*,v.vector FROM memories m JOIN memory_vectors v ON m.id=v.memory_id WHERE v.model_revision=? AND m.status IN ('active','candidate')"
        params = [settings.embedding_model_revision]
        if not include_cross_project:
            sql += ' AND (m.project_name=? OR m.project_name IS NULL)'
            params.append(project_name)
        rows = conn.execute(sql, params).fetchall()

    if not rows:
        return []

    if np is not None:
        q = np.asarray(raw_q, dtype=np.float32)
        q_norm = np.linalg.norm(q)
        if q_norm > 0:
            q = q / q_norm

        valid_rows = []
        vecs = []
        q_dim = len(q)
        for row in rows:
            try:
                v = deserialize_vector(row['vector'])
                if len(v) != q_dim or not np.all(np.isfinite(v)):
                    continue
                v_norm = np.linalg.norm(v)
                if v_norm > 0:
                    v = v / v_norm
                vecs.append(v)
                valid_rows.append(row)
            except Exception:
                continue

        if not vecs:
            return []

        matrix = np.vstack(vecs)
        similarities = np.dot(matrix, q)  # SIMD BLAS matrix-vector product

        scores = []
        for sim, row in zip(similarities, valid_rows):
            if sim >= 0.4:
                scores.append((float(sim), dict(row)))
    else:
        # Fallback pure-Python path
        scores = []
        q = raw_q
        q_len = len(q)
        for row in rows:
            try:
                values = deserialize_vector(row['vector'])
                if len(values) != q_len or not all(math.isfinite(x) for x in values):
                    continue
                similarity = sum(a * b for a, b in zip(q, values))
                if similarity >= 0.4:
                    scores.append((similarity, dict(row)))
            except Exception:
                continue

    scores.sort(key=lambda item: (-item[0], item[1]['id']))
    return [MemoryItem.model_validate(row) for _, row in scores[:limit]]
