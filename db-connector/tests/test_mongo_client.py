"""Unit tests for MongoManager and server.py MongoDB tool dispatch."""

from datetime import datetime, timezone
import json
from unittest.mock import MagicMock, patch

from bson import Decimal128, ObjectId
from pymongo.errors import OperationFailure
import pytest

from db_connector.credential_store import CredentialStore
from db_connector.models import ConnectionProfile
from db_connector.mongo_client import MongoManager
from db_connector import server


def _make_cursor(docs):
    cursor = MagicMock()
    cursor.sort.return_value = cursor
    cursor.skip.return_value = cursor
    cursor.limit.return_value = cursor
    cursor.max_time_ms.return_value = cursor
    cursor.__iter__.return_value = iter(docs)
    return cursor


def _mongo_profile(**overrides):
    data = {
        "name": "mongo-test",
        "db_type": "mongodb",
        "host": "localhost",
        "port": 27017,
        "service_name": "app_db",
        "username": "reader",
        "password": "pw",
    }
    data.update(overrides)
    return ConnectionProfile(**data)


def test_test_connection_success_and_failure():
    mgr = MongoManager()
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    mock_client.server_info.return_value = {"version": "7.0.14"}

    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        res = mgr.test_connection(_mongo_profile())
    assert res.success is True
    assert res.db_type == "mongodb"
    assert res.db_version == "MongoDB 7.0.14"
    assert res.latency_ms is not None

    failing_mgr = MongoManager()
    with patch("db_connector.mongo_client.MongoClient", side_effect=RuntimeError("boom")):
        fail_res = failing_mgr.test_connection(_mongo_profile())
    assert fail_res.success is False
    assert fail_res.db_type == "mongodb"
    assert "boom" in (fail_res.error or "")


def test_run_query_find_normalizes_bson_and_truncates():
    mgr = MongoManager()
    oid = ObjectId("507f1f77bcf86cd799439011")
    dt = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    docs = [
        {"_id": oid, "total": Decimal128("12.50"), "created_at": dt, "meta": {"tag": "a"}, "items": [1, 2]},
        {"_id": ObjectId("507f1f77bcf86cd799439012"), "total": Decimal128("5.00"), "created_at": dt},
        {"_id": ObjectId("507f1f77bcf86cd799439013"), "total": Decimal128("9.00"), "created_at": dt},
    ]

    mock_coll = MagicMock()
    cursor = _make_cursor(docs)
    mock_coll.find.return_value = cursor
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    mock_client.__getitem__.return_value.__getitem__.return_value = mock_coll

    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        qr = mgr.run_query(
            _mongo_profile(),
            json.dumps({"collection": "orders", "operation": "find", "limit": 2}),
            limit=2,
        )

    cursor.limit.assert_called_once_with(3)  # cap + 1 truncation probe
    assert qr.truncated is True
    assert qr.row_count == 2
    assert qr.columns[0] == "_id"
    assert qr.rows[0][0] == "507f1f77bcf86cd799439011"
    assert qr.rows[0][qr.columns.index("total")] == "12.50"
    assert qr.rows[0][qr.columns.index("created_at")] == dt.isoformat()
    assert qr.rows[0][qr.columns.index("meta")] == {"tag": "a"}
    assert qr.rows[0][qr.columns.index("items")] == [1, 2]


def test_run_query_aggregate_count_distinct():
    mgr = MongoManager()
    mock_coll = MagicMock()
    mock_coll.aggregate.return_value = [{"_id": "USD", "sum": 100}]
    mock_coll.count_documents.return_value = 42
    mock_coll.distinct.return_value = ["OPEN", "CLOSED"]
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    mock_client.__getitem__.return_value.__getitem__.return_value = mock_coll

    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        agg_qr = mgr.run_query(
            _mongo_profile(),
            json.dumps({"collection": "orders", "operation": "aggregate", "pipeline": [{"$match": {}}], "limit": 10}),
        )
        cnt_qr = mgr.run_query(
            _mongo_profile(),
            json.dumps({"collection": "orders", "operation": "count", "filter": {"status": "OPEN"}}),
        )
        dist_qr = mgr.run_query(
            _mongo_profile(),
            json.dumps({"collection": "orders", "operation": "distinct", "field": "status"}),
        )

    sent_pipeline = mock_coll.aggregate.call_args.args[0]
    assert sent_pipeline[-1] == {"$limit": 11}
    assert agg_qr.columns == ["_id", "sum"]
    assert cnt_qr.columns == ["count"] and cnt_qr.rows == [[42]]
    assert dist_qr.columns == ["status"] and dist_qr.rows == [["OPEN"], ["CLOSED"]]


def test_run_query_requires_database():
    mgr = MongoManager()
    profile = _mongo_profile(service_name="")
    with pytest.raises(ValueError, match="No MongoDB database specified"):
        mgr.run_query(profile, json.dumps({"collection": "orders"}))


def test_list_schemas_fallback_on_operation_failure():
    mgr = MongoManager()
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    mock_client.list_database_names.side_effect = OperationFailure("not authorized")

    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        qr = mgr.list_schemas(_mongo_profile(service_name="app_db"))

    assert qr.columns == ["DATABASE"]
    assert qr.rows == [["app_db"]]


def test_list_tables_excludes_system_dbs_when_no_default():
    mgr = MongoManager()
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    mock_client.list_database_names.return_value = ["admin", "local", "config", "sales", "hr"]

    def get_db(name):
        db = MagicMock()
        db.list_collection_names.return_value = ["orders"] if name == "sales" else ["employees"]
        return db

    mock_client.__getitem__.side_effect = get_db

    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        qr = mgr.list_tables(_mongo_profile(service_name=""))

    assert qr.columns == ["DATABASE", "COLLECTION"]
    assert qr.rows == [["hr", "employees"], ["sales", "orders"]]


def test_describe_table_infers_fields_and_empty_collection():
    mgr = MongoManager()
    docs = [
        {"_id": ObjectId("507f1f77bcf86cd799439011"), "name": "Alice", "age": 30, "addr": {"city": "KL"}},
        {"_id": ObjectId("507f1f77bcf86cd799439012"), "name": "Bob", "age": None, "addr": {"city": "SG", "zip": "12345"}},
    ]
    mock_coll = MagicMock()
    mock_coll.find.return_value = _make_cursor(docs)
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    mock_client.__getitem__.return_value.__getitem__.return_value = mock_coll

    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        qr = mgr.describe_table(_mongo_profile(), "users")

    by_field = {row[1]: row for row in qr.rows}
    assert qr.rows[0][1] == "_id"
    assert by_field["age"][2] == "int | null"
    assert by_field["age"][4] == "Y"
    assert by_field["name"][4] == "N"
    assert by_field["addr.city"][5] == "KL"
    assert by_field["addr.zip"][3] == "1/2"
    assert by_field["addr.zip"][4] == "Y"

    mock_coll.find.return_value = _make_cursor([])
    with patch("db_connector.mongo_client.MongoClient", return_value=mock_client):
        empty_qr = mgr.describe_table(_mongo_profile(), "empty_coll")
    assert empty_qr.row_count == 0
    assert empty_qr.columns[1] == "FIELD_NAME"


def test_server_dispatch_mongodb(tmp_path, monkeypatch):
    temp_store = CredentialStore(config_dir=str(tmp_path))
    fake_mongo = MagicMock()
    fake_oracle = MagicMock()

    monkeypatch.setattr(server, "store", temp_store)
    monkeypatch.setattr(server, "mongo", fake_mongo)
    monkeypatch.setattr(server, "oracle", fake_oracle)

    fake_mongo.test_connection.return_value.model_dump.return_value = {"success": True, "db_type": "mongodb"}
    fake_mongo.test_connection.return_value.success = True
    fake_mongo.test_connection.return_value.latency_ms = 12.3

    saved = server.db_save_connection(
        name="atlas",
        connection_uri="mongodb+srv://u:TopSecretPass@cluster.example.net/shop",
        set_active=True,
        test_now=True,
    )
    assert saved["saved"] is True
    assert saved["profile"]["db_type"] == "mongodb"
    assert "TopSecretPass" not in saved["message"]
    assert fake_mongo.test_connection.called
    assert not fake_oracle.test_connection.called

    listed = server.db_list_connections()
    assert listed["active_name"] == "atlas"
    assert listed["connections"][0]["db_type"] == "mongodb"

    from db_connector.models import QueryResult

    fake_mongo.run_query.return_value = QueryResult(
        columns=["_id"], rows=[["abc"]], row_count=1, truncated=False, duration_ms=1.5
    )
    fake_mongo.list_tables.return_value = QueryResult(
        columns=["DATABASE", "COLLECTION"], rows=[["shop", "orders"]], row_count=1, truncated=False, duration_ms=1.0
    )
    fake_mongo.describe_table.return_value = QueryResult(
        columns=["DATABASE", "FIELD_NAME", "DATA_TYPE", "PRESENCE", "NULLABLE", "SAMPLE_VALUE"],
        rows=[["shop", "_id", "ObjectId", "1/1", "N", "abc"]],
        row_count=1,
        truncated=False,
        duration_ms=1.0,
    )
    fake_mongo.list_schemas.return_value = QueryResult(
        columns=["DATABASE"], rows=[["shop"]], row_count=1, truncated=False, duration_ms=1.0
    )

    q = server.db_run_query(json.dumps({"collection": "orders"}))
    assert q["success"] is True and q["db_type"] == "mongodb"
    assert server.db_list_tables()["db_type"] == "mongodb"
    assert server.db_describe_table("orders")["db_type"] == "mongodb"
    assert server.db_list_schemas()["db_type"] == "mongodb"
    assert not fake_oracle.run_query.called
