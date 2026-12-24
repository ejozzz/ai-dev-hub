"""F2 hardening: DI call-graph must not over-fan (found on the real my-app repo).

Two real problems this locks down:
1. A ubiquitous method name (save/findById) declared on many unrelated interfaces
   must NOT fan a single call out to every impl in the repo.
2. Cross-language name collisions: a Java call to `getCurrentInstant` must NOT link
   to a JS function of the same name.
"""

from __future__ import annotations

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.graph import queries as gq
from code_context.indexing import sync


def _conn(root):
    return db.connect(db.db_path_for_repo(root), read_only=True, bootstrap=False)


# ---------------------------------------------------------------------------
# 1. ubiquitous 'save' must not fan to unrelated *ServiceImpl.save
# ---------------------------------------------------------------------------

@pytest.fixture()
def ubiquitous_save_repo(tmp_path):
    root = tmp_path / "be"
    src = root / "src"
    src.mkdir(parents=True)
    # the caller: a service that saves a Trade via its own repository interface
    (src / "TradeService.java").write_text(
        "package x;\n"
        "import org.springframework.beans.factory.annotation.Autowired;\n"
        "public class TradeService {\n"
        "  @Autowired private TradeRepository tradeRepository;\n"
        "  public void doTrade() { tradeRepository.save(new Trade()); }\n"
        "}\n"
    )
    (src / "TradeRepository.java").write_text(
        "package x;\npublic interface TradeRepository { Trade save(Trade t); }\n"
    )
    (src / "TradeRepositoryImpl.java").write_text(
        "package x;\nimport org.springframework.stereotype.Repository;\n"
        "@Repository public class TradeRepositoryImpl implements TradeRepository {\n"
        "  public Trade save(Trade t) { return t; }\n}\n"
    )
    # many UNRELATED interfaces + impls that also declare save() — the noise
    for n in ("User", "Diary", "Lookup", "Report", "Audit"):
        (src / f"{n}Repository.java").write_text(
            f"package x;\npublic interface {n}Repository {{ {n} save({n} o); }}\n"
        )
        (src / f"{n}RepositoryImpl.java").write_text(
            f"package x;\nimport org.springframework.stereotype.Repository;\n"
            f"@Repository public class {n}RepositoryImpl implements {n}Repository {{\n"
            f"  public {n} save({n} o) {{ return o; }}\n}}\n"
        )
    sync.full_index(Config(), root)
    return root


def test_save_does_not_fan_to_unrelated_impls(ubiquitous_save_repo):
    """callers_of the UNRELATED UserRepositoryImpl.save must NOT include doTrade."""
    c = _conn(ubiquitous_save_repo)
    try:
        callers = gq.callers_of(c, ubiquitous_save_repo, "save")
        caller_names = {x["name"] for x in callers}
        # doTrade calls tradeRepository.save — it must not be wired as a caller of
        # every save() in the repo. With 6 interfaces declaring save (> threshold),
        # name-only fanout is suppressed, so doTrade is not fanned to all of them.
        # (It may still legitimately resolve to at most the Trade path.)
        impl_save_owners = {
            r["qualified_name"] for r in c.execute(
                "SELECT s.qualified_name FROM symbols s JOIN symbols p ON p.id=s.parent_id "
                "WHERE s.name='save' AND p.kind='class'")
        }
        # sanity: the fixture really has many save() impls
        assert len(impl_save_owners) >= 6
        # the key assertion: doTrade is NOT a caller of the unrelated impls' save.
        # Count how many distinct save-owning classes list doTrade as a caller by
        # checking edges: doTrade should fan to 0 or 1 impl, never all 6.
        rows = c.execute(
            "SELECT COUNT(DISTINCT e.dst_symbol_id) n FROM edges e "
            "JOIN symbols src ON src.id=e.src_symbol_id "
            "JOIN symbols dst ON dst.id=e.dst_symbol_id "
            "WHERE src.name='doTrade' AND dst.name='save' AND e.kind='calls'"
        ).fetchone()
        assert rows["n"] <= 1, f"doTrade fanned to {rows['n']} save() impls (should be <=1)"
    finally:
        c.close()


# ---------------------------------------------------------------------------
# 2. cross-language name collision must not link
# ---------------------------------------------------------------------------

@pytest.fixture()
def cross_lang_repo(tmp_path):
    root = tmp_path / "mix"
    (root / "java").mkdir(parents=True)
    (root / "js").mkdir(parents=True)
    # Java caller invoking a method named getContext()
    (root / "java" / "Svc.java").write_text(
        "package x;\npublic class Svc {\n"
        "  public void run() { helper.getContext(); }\n}\n"
    )
    # a JS function of the SAME name — must never be linked from the Java call
    (root / "js" / "editor.js").write_text(
        "export function getContext() { return window.ctx; }\n"
    )
    sync.full_index(Config(), root)
    return root


def test_java_call_does_not_link_to_js_symbol(cross_lang_repo):
    c = _conn(cross_lang_repo)
    try:
        # find the JS getContext symbol id + its file lang
        row = c.execute(
            "SELECT s.id FROM symbols s JOIN files f ON f.id=s.file_id "
            "WHERE s.name='getContext' AND f.lang IN ('javascript','typescript')"
        ).fetchone()
        assert row is not None  # the JS function was indexed
        js_id = row["id"]
        # no 'calls' edge from the Java run() should target the JS getContext
        bad = c.execute(
            "SELECT COUNT(*) n FROM edges e JOIN symbols src ON src.id=e.src_symbol_id "
            "JOIN files sf ON sf.id=src.file_id "
            "WHERE e.dst_symbol_id=? AND sf.lang='java' AND e.kind='calls'",
            (js_id,),
        ).fetchone()["n"]
        assert bad == 0, "a Java call wrongly linked to a JS symbol of the same name"
    finally:
        c.close()
