"""Limitation fix: a receiver-qualified call to a common setter/getter must NOT link to
an unrelated class' same-named method (the convertToPFDTO -> SpekarAuditCriteria.setCaseNo
name-twin leaf seen in the real order flow).

Rule under test: for `someVar.setX(...)` where the receiver type is unknown, resolution
must NOT fabricate a `calls` edge to "the one global setX". Unqualified calls `helper()`
still resolve globally; same-class/self and imported resolution still work.
"""

from __future__ import annotations

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync


def _conn(root):
    return db.connect(db.db_path_for_repo(root), read_only=True, bootstrap=False)


JAVA_BUILDER = """
package x;
public class OrderDTO {
    public static PFDTO convertToPFDTO(OrderProcessing entity) {
        OrderDetailDTO detailDTO = new OrderDetailDTO();
        detailDTO.setCaseNo(entity.getCaseNo());   // receiver detailDTO type unknown to resolver
        return new PFDTO();
    }
}
"""

# MULTIPLE unrelated classes that declare setCaseNo (so it is ambiguous by name).
# With >1 candidates and an unknown receiver type, resolution must NOT pick one.
JAVA_UNRELATED = """
package x;
public class SpekarAuditCriteria {
    private String caseNo;
    public void setCaseNo(String c) { this.caseNo = c; }
}
class DisbursementCriteria {
    private String caseNo;
    public void setCaseNo(String c) { this.caseNo = c; }
}
class AuditLogCriteria {
    private String caseNo;
    public void setCaseNo(String c) { this.caseNo = c; }
}
"""


@pytest.fixture()
def name_twin_repo(tmp_path):
    root = tmp_path / "be"
    (root / "src").mkdir(parents=True)
    (root / "src" / "OrderDTO.java").write_text(JAVA_BUILDER)
    (root / "src" / "SpekarAuditCriteria.java").write_text(JAVA_UNRELATED)
    sync.full_index(Config(), root)
    return root


def test_qualified_setter_does_not_link_to_unrelated_twin(name_twin_repo):
    c = _conn(name_twin_repo)
    try:
        # find the unrelated SpekarAuditCriteria.setCaseNo symbol id
        row = c.execute(
            "SELECT s.id FROM symbols s JOIN symbols p ON p.id=s.parent_id "
            "WHERE s.name='setCaseNo' AND p.name='SpekarAuditCriteria'").fetchone()
        assert row is not None  # it was indexed
        twin_id = row["id"]
        # there must be NO 'calls' edge from convertToPFDTO to that unrelated setCaseNo
        bad = c.execute(
            "SELECT COUNT(*) n FROM edges e JOIN symbols src ON src.id=e.src_symbol_id "
            "WHERE src.name='convertToPFDTO' AND e.dst_symbol_id=? AND e.kind='calls'",
            (twin_id,)).fetchone()["n"]
        assert bad == 0, "qualified setter wrongly linked to an unrelated class' twin"
    finally:
        c.close()


# unqualified bare-call global resolution must STILL work
JAVA_BARE = """
package y;
public class Helper {
    public int compute() { return doWork(); }   // unqualified -> resolves to local doWork
    public int doWork() { return 42; }
}
"""


@pytest.fixture()
def bare_call_repo(tmp_path):
    root = tmp_path / "bare"
    (root / "src").mkdir(parents=True)
    (root / "src" / "Helper.java").write_text(JAVA_BARE)
    sync.full_index(Config(), root)
    return root


def test_unqualified_call_still_resolves(bare_call_repo):
    from code_context.graph import queries as gq
    c = _conn(bare_call_repo)
    try:
        callees = gq.callees_of(c, bare_call_repo, "compute")
        assert any(x["name"] == "doWork" for x in callees), \
            "unqualified same-class call should still resolve"
    finally:
        c.close()


# --- accessor suppression: a qualified setX/getX to a UNIQUE cross-class match ---
# (the Lombok case: real setter is generated, only an unrelated source setter exists)
JAVA_ACCESSOR_CALLER = """
package z;
public class OrderDTO {
    public static PFDTO convertToPFDTO(OrderProcessing entity) {
        OrderDetailDTO detailDTO = new OrderDetailDTO();  // setCaseNo here is Lombok-generated (not in AST)
        detailDTO.setCaseNo(entity.getCaseNo());
        return new PFDTO();
    }
}
"""

# the ONLY hand-written setCaseNo in the repo (unrelated criteria class)
JAVA_LONE_ACCESSOR = """
package z;
public class SpekarAuditCriteria {
    private String caseNo;
    public void setCaseNo(String c) { this.caseNo = c; }
}
"""

# a real (non-accessor) service method that IS the unique target -> must still link
JAVA_SERVICE = """
package z;
public class OrderProcessingServiceImpl {
    private TradeRepository tradeRepository;
    public void run() { tradeRepository.saveTrade(); }
}
class TradeRepository {
    public void saveTrade() { }
}
"""


@pytest.fixture()
def accessor_repo(tmp_path):
    root = tmp_path / "acc"
    (root / "src").mkdir(parents=True)
    (root / "src" / "OrderDTO.java").write_text(JAVA_ACCESSOR_CALLER)
    (root / "src" / "SpekarAuditCriteria.java").write_text(JAVA_LONE_ACCESSOR)
    (root / "src" / "OrderProcessingServiceImpl.java").write_text(JAVA_SERVICE)
    sync.full_index(Config(), root)
    return root


def test_unique_accessor_not_fabricated(accessor_repo):
    """A qualified detailDTO.setCaseNo(), whose ONLY source match is an unrelated class,
    must NOT be linked (Lombok makes the real target invisible)."""
    c = _conn(accessor_repo)
    try:
        row = c.execute(
            "SELECT s.id FROM symbols s JOIN symbols p ON p.id=s.parent_id "
            "WHERE s.name='setCaseNo' AND p.name='SpekarAuditCriteria'").fetchone()
        assert row is not None
        bad = c.execute(
            "SELECT COUNT(*) n FROM edges e JOIN symbols src ON src.id=e.src_symbol_id "
            "WHERE src.name='convertToPFDTO' AND e.dst_symbol_id=? AND e.kind='calls'",
            (row["id"],)).fetchone()["n"]
        assert bad == 0, "qualified accessor wrongly linked to unrelated unique setter"
    finally:
        c.close()


def test_unique_nonaccessor_still_links(accessor_repo):
    """A qualified call to a real (non-accessor) unique method must STILL resolve —
    accessor suppression must not over-reach (saveTrade is not set*/get*)."""
    from code_context.graph import queries as gq
    c = _conn(accessor_repo)
    try:
        callees = gq.callees_of(c, accessor_repo, "run")
        assert any(x["name"] == "saveTrade" for x in callees), \
            "non-accessor unique qualified call should still resolve"
    finally:
        c.close()
