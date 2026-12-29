"""MongoDB Connection Manager for the db-connector MCP Server.

Handles PyMongo connections, read-only query execution via the strict JSON
query guard, schema inference by sampling documents, and BSON normalization.
"""

from datetime import date, datetime
import hashlib
import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from bson import Binary, Decimal128, ObjectId
from bson.regex import Regex
from pymongo import MongoClient
from pymongo.errors import OperationFailure
from pymongo.uri_parser import parse_uri

from db_connector.models import ConnectionProfile, ConnectionTestResult, QueryResult
from db_connector.query_guard import parse_and_validate_mongo_query

_SYSTEM_DBS = {"admin", "local", "config"}


def parse_mongo_uri_display(uri: str) -> Tuple[str, int, str]:
    """Extract (host, port, database) from a MongoDB URI for display metadata."""
    try:
        parsed = parse_uri(uri)
        nodelist = parsed.get("nodelist") or []
        host, port = ("", 27017)
        if nodelist:
            first_host, first_port = nodelist[0]
            host = str(first_host or "")
            port = int(first_port) if first_port else 27017
        database = str(parsed.get("database") or "")
        return host, port, database
    except Exception:
        return "", 27017, ""


def _normalize_bson(value: Any) -> Any:
    """Recursively convert BSON/Python types to JSON-serializable values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal128):
        return str(value)
    if isinstance(value, (Binary, bytes, bytearray)):
        return f"<binary {len(value)} bytes>"
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Regex):
        return f"/{value.pattern}/{value.flags}"
    if isinstance(value, dict):
        return {str(k): _normalize_bson(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_bson(v) for v in value]
    return str(value)


def _bson_type_name(value: Any) -> str:
    """Return a concise human-readable type name for schema inference."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "string"
    if isinstance(value, ObjectId):
        return "ObjectId"
    if isinstance(value, (datetime, date)):
        return "date"
    if isinstance(value, Decimal128):
        return "decimal"
    if isinstance(value, (Binary, bytes, bytearray)):
        return "binary"
    if isinstance(value, UUID):
        return "uuid"
    if isinstance(value, Regex):
        return "regex"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _sample_preview(value: Any, max_len: int = 80) -> str:
    """Format a compact sample preview string for describe_table."""
    norm = _normalize_bson(value)
    text = str(norm)
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _docs_to_query_result(
    docs: List[Dict[str, Any]],
    truncated: bool,
    duration_ms: float,
) -> QueryResult:
    """Convert a list of MongoDB documents to a tabular QueryResult."""
    columns: List[str] = []
    seen = set()
    has_id = False
    for doc in docs:
        if "_id" in doc:
            has_id = True
        for key in doc.keys():
            if key == "_id" or key in seen:
                continue
            seen.add(key)
            columns.append(str(key))
    if has_id:
        columns.insert(0, "_id")

    rows = [[_normalize_bson(doc.get(col)) for col in columns] for doc in docs]
    return QueryResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        duration_ms=round(duration_ms, 2),
    )


class MongoManager:
    """Manages active read-only MongoDB sessions keyed by connection profile."""

    MAX_TIME_MS = 15000
    DESCRIBE_SAMPLE_SIZE = 50
    _MAX_META_ROWS = 1000

    def __init__(self):
        self._clients: Dict[str, MongoClient] = {}

    def _get_cache_key(self, profile: ConnectionProfile) -> str:
        if profile.connection_uri:
            digest = hashlib.sha256(profile.connection_uri.encode("utf-8")).hexdigest()[:16]
            return f"mongo:{profile.name}:uri:{digest}"
        return (
            f"mongo:{profile.name}:{profile.username}@{profile.host}:{profile.port}"
            f"/{profile.service_name}?authSource={profile.auth_source or ''}&tls={profile.tls}"
        )

    def _ping(self, client: MongoClient, profile: ConnectionProfile) -> None:
        """Ping admin database, falling back to profile.service_name if auth-restricted."""
        try:
            client.admin.command("ping")
        except OperationFailure:
            if profile.service_name:
                client[profile.service_name].command("ping")
            else:
                raise

    def connect(self, profile: ConnectionProfile) -> MongoClient:
        """Get or establish an active MongoClient for the profile."""
        cache_key = self._get_cache_key(profile)

        if cache_key in self._clients:
            client = self._clients[cache_key]
            try:
                self._ping(client, profile)
                return client
            except Exception:
                try:
                    client.close()
                except Exception:
                    pass
                del self._clients[cache_key]

        common_kwargs: Dict[str, Any] = {
            "serverSelectionTimeoutMS": 5000,
            "connectTimeoutMS": 5000,
            "socketTimeoutMS": self.MAX_TIME_MS,
        }
        if profile.connection_uri:
            client = MongoClient(profile.connection_uri, **common_kwargs)
        else:
            kwargs: Dict[str, Any] = {
                "host": profile.host or "localhost",
                "port": profile.port or 27017,
                **common_kwargs,
            }
            if profile.username:
                kwargs["username"] = profile.username
                if profile.password is not None:
                    kwargs["password"] = profile.password
            if profile.auth_source:
                kwargs["authSource"] = profile.auth_source
            if profile.tls:
                kwargs["tls"] = True
            client = MongoClient(**kwargs)

        try:
            self._ping(client, profile)
        except Exception:
            try:
                client.close()
            except Exception:
                pass
            raise

        self._clients[cache_key] = client
        return client

    def _display_target(self, profile: ConnectionProfile) -> Tuple[str, int, str]:
        if profile.connection_uri:
            uri_host, uri_port, uri_db = parse_mongo_uri_display(profile.connection_uri)
            return (
                profile.host or uri_host,
                profile.port or uri_port,
                profile.service_name or uri_db,
            )
        return profile.host, profile.port, profile.service_name

    def test_connection(self, profile: ConnectionProfile) -> ConnectionTestResult:
        """Test connectivity to MongoDB and return diagnostic info."""
        host, port, db_name = self._display_target(profile)
        start_time = time.perf_counter()
        try:
            client = self.connect(profile)
            self._ping(client, profile)
            latency_ms = (time.perf_counter() - start_time) * 1000

            db_version = None
            try:
                info = client.server_info()
                ver = info.get("version")
                if ver:
                    db_version = f"MongoDB {ver}"
            except Exception:
                db_version = None

            return ConnectionTestResult(
                success=True,
                db_type="mongodb",
                name=profile.name,
                host=host,
                port=port,
                service_name=db_name,
                username=profile.username,
                latency_ms=round(latency_ms, 2),
                db_version=db_version,
                error=None,
            )
        except Exception as e:
            return ConnectionTestResult(
                success=False,
                db_type="mongodb",
                name=profile.name,
                host=host,
                port=port,
                service_name=db_name,
                username=profile.username,
                latency_ms=None,
                db_version=None,
                error=str(e),
            )

    def _default_db(self, profile: ConnectionProfile) -> str:
        if profile.service_name:
            return profile.service_name
        if profile.connection_uri:
            _, _, uri_db = parse_mongo_uri_display(profile.connection_uri)
            return uri_db
        return ""

    def run_query(
        self,
        profile: ConnectionProfile,
        query_str: str,
        limit: int = 100,
    ) -> QueryResult:
        """Validate and run a read-only MongoDB JSON query."""
        parsed = parse_and_validate_mongo_query(query_str, default_limit=limit)
        db_name = parsed["database"] or self._default_db(profile)
        if not db_name:
            raise ValueError(
                "No MongoDB database specified. Set a default database on the connection "
                "or include 'database' in the query JSON."
            )

        client = self.connect(profile)
        coll = client[db_name][parsed["collection"]]
        op = parsed["operation"]
        cap = parsed["limit"]
        start_time = time.perf_counter()

        if op == "find":
            cursor = coll.find(parsed["filter"], projection=parsed["projection"])
            if parsed["sort"]:
                cursor = cursor.sort(parsed["sort"])
            if parsed["skip"]:
                cursor = cursor.skip(parsed["skip"])
            cursor = cursor.limit(cap + 1).max_time_ms(self.MAX_TIME_MS)
            docs = list(cursor)
            duration_ms = (time.perf_counter() - start_time) * 1000
            truncated = len(docs) > cap
            return _docs_to_query_result(docs[:cap], truncated=truncated, duration_ms=duration_ms)

        if op == "aggregate":
            pipeline = list(parsed["pipeline"]) + [{"$limit": cap + 1}]
            docs = list(coll.aggregate(pipeline, maxTimeMS=self.MAX_TIME_MS))
            duration_ms = (time.perf_counter() - start_time) * 1000
            truncated = len(docs) > cap
            return _docs_to_query_result(docs[:cap], truncated=truncated, duration_ms=duration_ms)

        if op == "count":
            count = coll.count_documents(parsed["filter"], maxTimeMS=self.MAX_TIME_MS)
            duration_ms = (time.perf_counter() - start_time) * 1000
            return QueryResult(
                columns=["count"],
                rows=[[count]],
                row_count=1,
                truncated=False,
                duration_ms=round(duration_ms, 2),
            )

        # op == "distinct"
        field = parsed["field"]
        values = coll.distinct(field, filter=parsed["filter"], maxTimeMS=self.MAX_TIME_MS)
        duration_ms = (time.perf_counter() - start_time) * 1000
        truncated = len(values) > cap
        rows = [[_normalize_bson(v)] for v in values[:cap]]
        return QueryResult(
            columns=[field],
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=round(duration_ms, 2),
        )

    def list_schemas(self, profile: ConnectionProfile) -> QueryResult:
        """List databases visible to the MongoDB connection."""
        client = self.connect(profile)
        start_time = time.perf_counter()
        default_db = self._default_db(profile)
        try:
            dbs = sorted(client.list_database_names())
        except OperationFailure:
            if default_db:
                dbs = [default_db]
            else:
                raise
        duration_ms = (time.perf_counter() - start_time) * 1000
        truncated = len(dbs) > self._MAX_META_ROWS
        rows = [[db] for db in dbs[: self._MAX_META_ROWS]]
        return QueryResult(
            columns=["DATABASE"],
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=round(duration_ms, 2),
        )

    def list_tables(
        self,
        profile: ConnectionProfile,
        owner: Optional[str] = None,
    ) -> QueryResult:
        """List collections visible to the MongoDB connection, optionally filtered by database."""
        client = self.connect(profile)
        start_time = time.perf_counter()
        default_db = self._default_db(profile)

        if owner:
            target_dbs = [owner]
        elif default_db:
            target_dbs = [default_db]
        else:
            target_dbs = [
                db for db in sorted(client.list_database_names()) if db not in _SYSTEM_DBS
            ]

        rows: List[List[str]] = []
        truncated = False
        for db_name in target_dbs:
            for coll_name in sorted(client[db_name].list_collection_names()):
                rows.append([db_name, coll_name])
                if len(rows) >= self._MAX_META_ROWS:
                    truncated = True
                    break
            if truncated:
                break

        duration_ms = (time.perf_counter() - start_time) * 1000
        return QueryResult(
            columns=["DATABASE", "COLLECTION"],
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=round(duration_ms, 2),
        )

    def describe_table(
        self,
        profile: ConnectionProfile,
        table: str,
        owner: Optional[str] = None,
    ) -> QueryResult:
        """Infer field names and observed types by sampling documents in a collection."""
        db_name = owner or self._default_db(profile)
        if not db_name:
            raise ValueError(
                "No MongoDB database specified. Provide 'owner' (database name) "
                "or configure a default database on the connection."
            )

        client = self.connect(profile)
        start_time = time.perf_counter()
        docs = list(
            client[db_name][table]
            .find({})
            .limit(self.DESCRIBE_SAMPLE_SIZE)
            .max_time_ms(10000)
        )
        duration_ms = (time.perf_counter() - start_time) * 1000

        columns = ["DATABASE", "FIELD_NAME", "DATA_TYPE", "PRESENCE", "NULLABLE", "SAMPLE_VALUE"]
        if not docs:
            return QueryResult(
                columns=columns,
                rows=[],
                row_count=0,
                truncated=False,
                duration_ms=round(duration_ms, 2),
            )

        total = len(docs)
        stats: Dict[str, Dict[str, Any]] = {}

        def record_field(field_name: str, value: Any) -> None:
            entry = stats.get(field_name)
            if entry is None:
                entry = {"types": set(), "count": 0, "saw_null": False, "sample": None}
                stats[field_name] = entry
            entry["count"] += 1
            entry["types"].add(_bson_type_name(value))
            if value is None:
                entry["saw_null"] = True
            elif entry["sample"] is None:
                entry["sample"] = _sample_preview(value)

        for doc in docs:
            if not isinstance(doc, dict):
                continue
            for key, value in doc.items():
                field_name = str(key)
                record_field(field_name, value)
                if isinstance(value, dict):
                    for sub_key, sub_val in value.items():
                        record_field(f"{field_name}.{sub_key}", sub_val)

        ordered_names = sorted(stats.keys(), key=lambda n: (0 if n == "_id" else 1, n))
        rows: List[List[Any]] = []
        for field_name in ordered_names:
            entry = stats[field_name]
            types_str = " | ".join(sorted(entry["types"]))
            presence = f"{entry['count']}/{total}"
            nullable = "Y" if (entry["saw_null"] or entry["count"] < total) else "N"
            sample = entry["sample"] if entry["sample"] is not None else ""
            rows.append([db_name, field_name, types_str, presence, nullable, sample])

        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=False,
            duration_ms=round(duration_ms, 2),
        )

    def close_all(self) -> None:
        """Close all active MongoDB clients."""
        for client in self._clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._clients.clear()

    def close_for_profile(self, profile: ConnectionProfile) -> None:
        """Close the MongoDB client for a specific profile."""
        cache_key = self._get_cache_key(profile)
        if cache_key in self._clients:
            try:
                self._clients[cache_key].close()
            except Exception:
                pass
            del self._clients[cache_key]
