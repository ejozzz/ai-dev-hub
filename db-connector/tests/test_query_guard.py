import pytest

from db_connector.query_guard import assert_read_only, apply_row_cap, QueryGuardError


# ----- assert_read_only: accepted statements -----

def test_accept_simple_select():
    assert_read_only("SELECT * FROM emp")


def test_accept_with_cte():
    assert_read_only("WITH t AS (SELECT 1 FROM dual) SELECT * FROM t")


def test_accept_select_with_trailing_semicolon():
    assert_read_only("SELECT * FROM emp;")


# ----- assert_read_only: rejected statements -----

def test_reject_drop():
    with pytest.raises(QueryGuardError):
        assert_read_only("DROP TABLE emp")


def test_reject_update():
    with pytest.raises(QueryGuardError):
        assert_read_only("UPDATE emp SET x=1")


def test_reject_multi_statement():
    with pytest.raises(QueryGuardError):
        assert_read_only("SELECT 1; DELETE FROM emp")


def test_reject_comment_hidden_second_statement():
    # The line comment hides a ';DROP' but a real second statement ';DROP TABLE y' remains.
    with pytest.raises(QueryGuardError):
        assert_read_only("SELECT 1 -- ;DROP TABLE x\n;DROP TABLE y")


def test_block_comment_hiding_second_statement_is_rejected():
    # When a block comment hides a second statement, comment-stripping then
    # multi-statement detection must reject it.
    with pytest.raises(QueryGuardError):
        assert_read_only("SELECT 1 FROM dual /* harmless */; DROP TABLE x")


def test_block_comment_without_hidden_statement_is_allowed():
    # A block comment that only contains forbidden-looking text but hides no
    # second statement is fine once stripped.
    assert_read_only("SELECT /* ; DROP TABLE x */ 1 FROM dual")


def test_reject_select_into():
    with pytest.raises(QueryGuardError):
        assert_read_only("SELECT * INTO y FROM emp")


def test_reject_empty():
    with pytest.raises(QueryGuardError):
        assert_read_only("   ")


# ----- apply_row_cap -----

def test_apply_row_cap_appends_when_absent():
    out = apply_row_cap("SELECT * FROM emp", 50)
    assert out == "SELECT * FROM emp FETCH FIRST 50 ROWS ONLY"


def test_apply_row_cap_strips_trailing_semicolon():
    out = apply_row_cap("SELECT * FROM emp;", 10)
    assert out == "SELECT * FROM emp FETCH FIRST 10 ROWS ONLY"


def test_apply_row_cap_leaves_existing_fetch_first():
    sql = "SELECT * FROM emp FETCH FIRST 5 ROWS ONLY"
    assert apply_row_cap(sql, 100) == sql


def test_apply_row_cap_leaves_existing_rownum():
    sql = "SELECT * FROM emp WHERE ROWNUM <= 5"
    assert apply_row_cap(sql, 100) == sql


def test_apply_row_cap_clamps_high():
    out = apply_row_cap("SELECT * FROM emp", 5000)
    assert out == "SELECT * FROM emp FETCH FIRST 1000 ROWS ONLY"


def test_apply_row_cap_clamps_low():
    out = apply_row_cap("SELECT * FROM emp", 0)
    assert out == "SELECT * FROM emp FETCH FIRST 1 ROWS ONLY"
