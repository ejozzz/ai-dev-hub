"""Per-file indexing orchestration (spec §5–§6, Addendum A.6).

index_file: parse -> extract symbols -> write symbol rows (linking parent_id) ->
chunk -> embed chunk texts -> write chunks + chunk_vec.

Edges are handled separately (edge_extractor) after symbols for the dirty set are
written, because call/import resolution needs the full symbol table.
"""

from __future__ import annotations

import logging
import time

from ..db import connection as db
from ..parsers.registry import parser_for_path
from .chunker import approx_tokens, chunk_symbol
from .embedder import Embedder
from .symbol_extractor import ExtractedSymbol, extract_symbols
from .walker import WalkedFile

logger = logging.getLogger(__name__)


def upsert_file(conn, wf: WalkedFile) -> int:
    row = conn.execute("SELECT id FROM files WHERE path=?", (wf.rel_path,)).fetchone()
    now = time.time()
    if row is None:
        cur = conn.execute(
            "INSERT INTO files(path, lang, size_bytes, content_hash, mtime, last_indexed, is_deleted) "
            "VALUES(?,?,?,?,?,?,0)",
            (wf.rel_path, wf.lang, wf.size_bytes, wf.content_hash, wf.mtime, now),
        )
        return int(cur.lastrowid)
    fid = int(row["id"])
    conn.execute(
        "UPDATE files SET lang=?, size_bytes=?, content_hash=?, mtime=?, last_indexed=?, is_deleted=0 "
        "WHERE id=?",
        (wf.lang, wf.size_bytes, wf.content_hash, wf.mtime, now, fid),
    )
    return fid


def _clear_file_symbols(conn, file_id: int) -> None:
    """Delete symbols+chunks (and their vec rows) for a file. vec0 is not FK-cascaded."""
    chunk_ids = [r[0] for r in conn.execute(
        "SELECT id FROM chunks WHERE file_id=?", (file_id,))]
    if chunk_ids and db.has_vec(conn):
        conn.executemany("DELETE FROM chunk_vec WHERE rowid=?", [(c,) for c in chunk_ids])
    # chunks + symbols cascade via FK, but delete chunks explicitly first so the
    # FTS delete triggers fire while rows still exist.
    conn.execute("DELETE FROM chunks WHERE file_id=?", (file_id,))
    conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))


def _write_symbols(conn, file_id: int, syms: list[ExtractedSymbol]) -> dict[str, int]:
    """Insert symbols; link parent_id in a second pass. Returns qualified_key->id."""
    key_to_id: dict[str, int] = {}
    for s in syms:
        cur = conn.execute(
            "INSERT INTO symbols(file_id, name, qualified_name, kind, line_start, line_end, "
            "col_start, col_end, signature, docstring, parent_id, content_hash, pagerank_score) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0.0)",
            (file_id, s.name, s.qualified_name, s.kind, s.line_start, s.line_end,
             s.col_start, s.col_end, s.signature, s.docstring, None, s.content_hash),
        )
        key_to_id[s.qualified_key] = int(cur.lastrowid)
    # link parents
    for s in syms:
        if s.parent_key and s.parent_key in key_to_id:
            conn.execute(
                "UPDATE symbols SET parent_id=? WHERE id=?",
                (key_to_id[s.parent_key], key_to_id[s.qualified_key]),
            )
    return key_to_id


def _body_text(source_lines: list[str], s: ExtractedSymbol) -> str:
    # 1-indexed inclusive lines
    start = max(0, s.line_start - 1)
    end = min(len(source_lines), s.line_end)
    return "\n".join(source_lines[start:end])


def index_file(
    conn,
    wf: WalkedFile,
    source: bytes,
    embedder: Embedder | None = None,   # unused; embedding is deferred to embed_pending
    *,
    max_error_ratio: float = 0.3,
) -> int:
    """Full (re)index of a single file (symbols + chunks only). Returns the file_id.

    Embedding is NOT done here — call embed_pending(conn, embedder) afterward for a
    fast batched pass. This keeps per-file work cheap and progress honest.
    """
    parser = parser_for_path(wf.rel_path)
    if parser is None:
        return upsert_file(conn, wf)

    parsed = parser.parse_file(wf.rel_path, source)
    file_id = upsert_file(conn, wf)
    _clear_file_symbols(conn, file_id)

    syms = extract_symbols(wf.rel_path, parsed)

    # A.6 degraded parse: too many errors -> index at file granularity only.
    if parsed.error_ratio > max_error_ratio or not syms:
        syms = _file_granularity_symbol(wf, source)

    key_to_id = _write_symbols(conn, file_id, syms)

    # chunk only — embedding is deferred to a batched pass (embed_pending) so the
    # model encodes many chunks at once (far faster on CPU) instead of per-file.
    source_text = source.decode("utf-8", errors="replace")
    source_lines = source_text.splitlines()
    _write_chunks(conn, file_id, syms, key_to_id, source_lines)
    return file_id


def _file_granularity_symbol(wf: WalkedFile, source: bytes) -> list[ExtractedSymbol]:
    from .symbol_extractor import module_name_for
    txt = source.decode("utf-8", errors="replace")
    n_lines = txt.count("\n") + 1
    mod = module_name_for(wf.rel_path)
    return [
        ExtractedSymbol(
            name=wf.rel_path.rsplit("/", 1)[-1],
            qualified_name=mod or wf.rel_path,
            kind="file",
            line_start=1,
            line_end=n_lines,
            col_start=0,
            col_end=0,
            signature=wf.rel_path,
            docstring=None,
            parent_key=None,
            qualified_key=mod or wf.rel_path,
            content_hash=wf.content_hash,
        )
    ]


def _write_chunks(conn, file_id, syms, key_to_id, source_lines) -> None:
    """Write a file's chunks (no embedding). should_embed marks batched-embed targets."""
    for s in syms:
        sid = key_to_id.get(s.qualified_key)
        if sid is None:
            continue
        body = _body_text(source_lines, s)
        line_span = s.line_end - s.line_start + 1
        chunks = chunk_symbol(
            kind=s.kind,
            signature=s.signature,
            docstring=s.docstring,
            body_text=body,
            line_span=line_span,
        )
        for ch in chunks:
            conn.execute(
                "INSERT INTO chunks(symbol_id, file_id, chunk_index, text, token_count, "
                "should_embed, is_embedded) VALUES(?,?,?,?,?,?,0)",
                (sid, file_id, ch.chunk_index, ch.text, ch.token_count,
                 1 if ch.should_embed else 0),
            )


def count_pending_embeddings(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM chunks WHERE should_embed=1 AND is_embedded=0"
    ).fetchone()[0]


def embed_pending(conn, embedder: Embedder, *, batch_size: int = 256,
                  progress=None) -> int:
    """Batched embedding pass over all pending chunks. Returns number embedded.

    Encodes in large batches (fast on CPU) and writes chunk_vec + marks is_embedded.
    Safe to call repeatedly / resume — only processes chunks still pending. If the
    embedder or sqlite-vec is unavailable, does nothing (lexical search still works).
    """
    if not db.has_vec(conn) or not embedder.available:
        return 0

    total = count_pending_embeddings(conn)
    if total == 0:
        return 0

    done = 0
    while True:
        rows = conn.execute(
            "SELECT id, text FROM chunks WHERE should_embed=1 AND is_embedded=0 "
            "ORDER BY id LIMIT ?",
            (batch_size,),
        ).fetchall()
        if not rows:
            break
        ids = [r["id"] for r in rows]
        texts = [r["text"] for r in rows]
        blobs = embedder.encode(texts)
        if blobs is None:
            break
        conn.execute("BEGIN")
        for cid, blob in zip(ids, blobs):
            conn.execute("INSERT INTO chunk_vec(rowid, embedding) VALUES(?, ?)", (cid, blob))
            conn.execute("UPDATE chunks SET is_embedded=1 WHERE id=?", (cid,))
        conn.commit()
        done += len(ids)
        if progress is not None:
            try:
                progress("embedding", done, total)
            except Exception:  # noqa: BLE001
                pass
    return done
