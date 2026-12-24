"""Shared fixtures: an isolated, freshly-indexed copy of mini_repo."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# CRITICAL: isolate the persisted repo-registry BEFORE any code_context import or
# test runs, so a test run (even a partial/interrupted one) can never read or write
# the developer's real ~/.code-context/registry.json. Set at module import time.
os.environ["CODE_CONTEXT_REGISTRY"] = str(
    Path(tempfile.gettempdir()) / "cc_test_registry" / "registry.json")

import shutil  # noqa: E402

import pytest  # noqa: E402

from code_context.config import Config  # noqa: E402
from code_context.db import connection as db  # noqa: E402
from code_context.indexing import sync  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


@pytest.fixture(scope="session")
def indexed_repo(tmp_path_factory) -> Path:
    """Copy mini_repo to a temp dir and run a full index. Returns the repo root."""
    dest = tmp_path_factory.mktemp("repo") / "mini_repo"
    shutil.copytree(FIXTURE, dest)
    sync.full_index(Config(), dest)
    return dest


@pytest.fixture()
def conn(indexed_repo):
    c = db.connect(db.db_path_for_repo(indexed_repo), read_only=True, bootstrap=False)
    yield c
    c.close()
