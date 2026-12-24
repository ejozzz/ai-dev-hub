"""Tests for MCP-Memory Phase 1 Enterprise Hardening (PRAGMAs, Indexes, Triggers, Scrubbing)."""

import sqlite3
import tempfile
from pathlib import Path
import pytest

from mcp_memory.db import MemoryDB
from mcp_memory.models import MemoryType, MemoryCategory
from mcp_memory.scrubber import scrub_text


@pytest.fixture
def enterprise_db():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "enterprise_memory.db"
        db = MemoryDB(str(db_path))
        yield db
        db.close()


def test_enterprise_pragmas_configured(enterprise_db):
    with enterprise_db._get_connection() as conn:
        sync_mode = conn.execute("PRAGMA synchronous").fetchone()[0]
        # In SQLite: 1 = NORMAL
        assert sync_mode == 1

        mmap_size = conn.execute("PRAGMA mmap_size").fetchone()[0]
        assert mmap_size == 268435456

        temp_store = conn.execute("PRAGMA temp_store").fetchone()[0]
        # In SQLite: 2 = MEMORY
        assert temp_store == 2

        secure_delete = conn.execute("PRAGMA secure_delete").fetchone()[0]
        # In SQLite: 1 = ON
        assert secure_delete == 1


def test_enterprise_indexes_exist(enterprise_db):
    with enterprise_db._get_connection() as conn:
        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            ).fetchall()
        }
        assert "idx_memories_evidence" in indexes
        assert "idx_memory_links_memory" in indexes
        assert "idx_memory_history_lookup" in indexes
        assert "idx_memories_scope_recency" in indexes


def test_atomic_fts5_triggers_synchronize_automatically(enterprise_db):
    with enterprise_db._get_connection() as conn:
        triggers = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            ).fetchall()
        }
        assert "trg_memories_ai" in triggers
        assert "trg_memories_ad" in triggers
        assert "trg_memories_au" in triggers

    # Add memory and verify it is immediately in FTS5
    mem = enterprise_db.add_memory(
        memory_type=MemoryType.MISTAKE,
        trigger_pattern="oracle transaction deadlock",
        content="Deadlock detected in order settlement worker",
        correction="Order lock acquisition by account ID",
        category=MemoryCategory.DATABASE,
    )

    results = enterprise_db.search_memories("order settlement")
    assert len(results) == 1
    assert results[0].id == mem.id

    # Test update trigger via raw SQL or revise_memory
    enterprise_db.revise_memory(
        mem.id,
        expected_version=1,
        content="Updated: Deadlock resolved in disbursement settlement worker",
    )
    revised_results = enterprise_db.search_memories("disbursement settlement")
    assert len(revised_results) == 1

    # Test delete trigger
    enterprise_db.forget_memory(mem.id)
    post_delete = enterprise_db.search_memories("disbursement settlement")
    assert len(post_delete) == 0


def test_expanded_scrubber_patterns():
    # 1. AWS Key
    aws_text = "Deploy with key AKIA1234567890ABCDEF in config"
    assert "[REDACTED_AWS_KEY]" in scrub_text(aws_text)
    assert "AKIA" not in scrub_text(aws_text)

    # 2. Anthropic Key
    ant_text = "API key is sk-ant-api03-abcdef1234567890abcdef1234567890"
    assert "[REDACTED_ANTHROPIC_KEY]" in scrub_text(ant_text)
    assert "sk-ant-" not in scrub_text(ant_text)

    # 3. HuggingFace Token
    hf_text = "Model download token hf_abcdef1234567890abcdef1234567890"
    assert "[REDACTED_HF_TOKEN]" in scrub_text(hf_text)
    assert "hf_" not in scrub_text(hf_text)

    # 4. Slack Token
    slack_text = "Webhook token xoxb-1234567890-abcdef1234"
    assert "[REDACTED_SLACK_TOKEN]" in scrub_text(slack_text)

    # 5. JWT Token
    jwt_text = "Authorization token eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jV"
    assert "[REDACTED_JWT_TOKEN]" in scrub_text(jwt_text)
    assert "eyJhbGci" not in scrub_text(jwt_text)
