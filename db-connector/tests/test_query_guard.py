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


# ----- parse_and_validate_mongo_query -----

import json
from bson import ObjectId
from db_connector.query_guard import parse_and_validate_mongo_query


def test_mongo_accept_find_and_extended_json():
    oid = "507f1f77bcf86cd799439011"
    raw = json.dumps({
        "collection": "orders",
        "database": "app",
        "operation": "find",
        "filter": {"_id": {"$oid": oid}, "created_at": {"$gte": {"$date": "2026-01-01T00:00:00Z"}}},
        "projection": {"_id": 1, "status": 1},
        "sort": {"created_at": -1},
        "skip": 5,
        "limit": 25,
    })
    parsed = parse_and_validate_mongo_query(raw)
    assert parsed["collection"] == "orders"
    assert parsed["database"] == "app"
    assert parsed["operation"] == "find"
    assert parsed["filter"]["_id"] == ObjectId(oid)
    assert parsed["sort"] == [("created_at", -1)]
    assert parsed["skip"] == 5
    assert parsed["limit"] == 25


def test_mongo_accept_aggregate_count_distinct():
    agg = parse_and_validate_mongo_query(
        json.dumps({
            "collection": "orders",
            "operation": "aggregate",
            "pipeline": [{"$match": {"status": "OPEN"}}, {"$group": {"_id": "$currency", "n": {"$sum": 1}}}],
        })
    )
    assert agg["operation"] == "aggregate"
    assert len(agg["pipeline"]) == 2

    cnt = parse_and_validate_mongo_query(json.dumps({"collection": "orders", "operation": "count"}))
    assert cnt["operation"] == "count"
    assert cnt["filter"] == {}

    dist = parse_and_validate_mongo_query(
        json.dumps({"collection": "orders", "operation": "distinct", "field": "status"})
    )
    assert dist["operation"] == "distinct"
    assert dist["field"] == "status"


def test_mongo_limit_clamping():
    high = parse_and_validate_mongo_query(json.dumps({"collection": "orders", "limit": 99999}))
    assert high["limit"] == 1000

    low = parse_and_validate_mongo_query(json.dumps({"collection": "orders", "limit": 0}))
    assert low["limit"] == 1


@pytest.mark.parametrize("bad_op", ["delete", "update", "insert", "drop", "command", "remove"])
def test_mongo_reject_forbidden_operations(bad_op):
    with pytest.raises(QueryGuardError):
        parse_and_validate_mongo_query(json.dumps({"collection": "orders", "operation": bad_op}))


@pytest.mark.parametrize(
    "bad_query",
    [
        {"collection": "orders", "operation": "aggregate", "pipeline": [{"$out": "stolen"}]},
        {"collection": "orders", "operation": "aggregate", "pipeline": [{"$merge": {"into": "stolen"}}]},
        {
            "collection": "orders",
            "operation": "aggregate",
            "pipeline": [{"$lookup": {"from": "users", "pipeline": [{"$out": "x"}], "as": "u"}}],
        },
        {
            "collection": "orders",
            "operation": "aggregate",
            "pipeline": [{"$facet": {"a": [{"$merge": "target"}]}}],
        },
        {"collection": "orders", "operation": "find", "filter": {"$where": "this.a == 1"}},
        {"collection": "orders", "operation": "find", "projection": {"x": {"$function": {"body": "return 1"}}}},
        {"collection": "orders", "operation": "aggregate", "pipeline": [{"$group": {"_id": None, "x": {"$accumulator": {}}}}]},
        {"operation": "find"},
        {"collection": "", "operation": "find"},
        {"collection": "orders", "operation": "distinct"},
    ],
)
def test_mongo_reject_unsafe_operators_and_shapes(bad_query):
    with pytest.raises(QueryGuardError):
        parse_and_validate_mongo_query(json.dumps(bad_query))


@pytest.mark.parametrize("bad_raw", ["", "   ", "{not json", "[]", '"hello"'])
def test_mongo_reject_invalid_json(bad_raw):
    with pytest.raises(QueryGuardError):
        parse_and_validate_mongo_query(bad_raw)
