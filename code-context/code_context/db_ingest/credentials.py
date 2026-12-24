"""DB credential store for the ingester.

Credentials are saved to ``~/.code-context/db-credentials.json`` (per-user, outside
any repo/index, git-ignored by living in the home dir). Passwords are lightly
obfuscated at rest (base64) — this is a *local dev* convenience store, not a secrets
vault; do not point it at production. The saved profile is what ``ingest_db`` /
``refresh_db`` use unless an explicit override is passed.

Only Oracle is implemented today (python-oracledb, thin mode). The schema is generic
enough to add other engines later (a ``driver`` field).
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def _store_path() -> Path:
    override = os.environ.get("CODE_CONTEXT_DB_CREDENTIALS")
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / ".code-context" / "db-credentials.json"


@dataclass
class DbCredentials:
    driver: str = "oracle"          # only 'oracle' today
    host: str = "localhost"
    port: int = 1521
    service: str = "ORCLPDB1"       # Oracle service name (PDB)
    username: str = ""
    password: str = ""
    sysdba: bool = False            # connect with SYSDBA privilege
    schema: str = "APP_SCHEMA"           # default schema to snapshot from

    def dsn(self) -> str:
        return f"{self.host}:{self.port}/{self.service}"

    def redacted(self) -> dict:
        d = asdict(self)
        d["password"] = "***" if self.password else ""
        d["dsn"] = self.dsn()
        return d


def _obfuscate(pw: str) -> str:
    return base64.b64encode(pw.encode("utf-8")).decode("ascii")


def _deobfuscate(s: str) -> str:
    try:
        return base64.b64decode(s.encode("ascii")).decode("utf-8")
    except Exception:  # noqa: BLE001
        return s  # tolerate a plain value


def save_credentials(creds: DbCredentials) -> Path:
    p = _store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(creds)
    data["password"] = _obfuscate(creds.password)
    data["_note"] = "local dev DB credentials for code-context ingester; do not use prod"
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)  # best-effort tighten perms (no-op semantics on Windows)
    except OSError:
        pass
    return p


def load_credentials() -> DbCredentials | None:
    p = _store_path()
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    data.pop("_note", None)
    data.pop("dsn", None)
    pw = data.get("password", "")
    data["password"] = _deobfuscate(pw) if pw else ""
    # keep only known fields
    fields = {f for f in DbCredentials().__dataclass_fields__}  # type: ignore[attr-defined]
    clean = {k: v for k, v in data.items() if k in fields}
    return DbCredentials(**clean)


def test_connection(creds: DbCredentials) -> dict:
    """Open a read-only connection and return a small diagnostic. Never mutates."""
    if creds.driver != "oracle":
        return {"ok": False, "error": f"unsupported driver '{creds.driver}'"}
    try:
        import oracledb
    except ImportError:
        return {"ok": False, "error": "python-oracledb not installed (pip install oracledb)"}

    kwargs = dict(user=creds.username, password=creds.password, dsn=creds.dsn())
    if creds.sysdba:
        kwargs["mode"] = oracledb.AUTH_MODE_SYSDBA
    try:
        conn = oracledb.connect(**kwargs)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    try:
        cur = conn.cursor()
        cur.execute("select banner from v$version where rownum=1")
        version = cur.fetchone()[0]
        cur.execute(
            "select count(*) from all_tables where owner=:o", o=creds.schema.upper())
        table_count = cur.fetchone()[0]
        cur.close()
        return {"ok": True, "version": version, "schema": creds.schema.upper(),
                "table_count": table_count, "dsn": creds.dsn()}
    finally:
        conn.close()
