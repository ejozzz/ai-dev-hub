"""Snapshot allowlisted reference/rule tables to Markdown (read-only, SELECT-only).

Each table becomes one ``.md`` file. The file opens with an overview heading (table
name, row count, columns, and the JPA entity it maps to) followed by one ``###``
heading per row — so the existing DocParser turns every row into a searchable
``section`` symbol that gets embedded + FTS-indexed like any other doc.

Foreign-key UUID columns are resolved to human-readable names where we know the
target (e.g. product_approval_matrix.product_category_id -> the category's name), so
rows read meaningfully to a person and to the model.

Safety: the only SQL issued is ``SELECT`` against the allowlisted tables + lookup
resolutions. Table/identifier names come from a hardcoded allowlist, never from user
input, so there is no injection surface.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from pathlib import Path

from .credentials import DbCredentials

# --- allowlist: reference / lookup / business-rule tables (APP_SCHEMA) -------------
# Each entry: table -> {entity: JPA class it maps to, label: friendly title,
#                       order_by: column for stable output, note: why it matters}
ALLOWLIST: dict[str, dict] = {
    "ACTION_STEP": {
        "entity": "ActionStep", "label": "Action Steps (workflow steps)",
        "order_by": "CODE",
        "note": "Canonical workflow step codes (PF001.., HF001..) + names/stage/status.",
    },
    "ACTION_STEP_DECISION": {
        "entity": "ActionStepDecision", "label": "Action Step Decisions (workflow buttons)",
        "order_by": "CODE",
        "note": "Data-driven decision buttons per step: action_type, decision_type, endpoint, disp_seq.",
    },
    "LOOKUP_GROUP": {
        "entity": "LookupGroup", "label": "Lookup Groups",
        "order_by": "CODE",
        "note": "Groups the lookup codes by domain.",
    },
    "LOOKUP": {
        "entity": "Lookup", "label": "Lookups (reference codes)",
        "order_by": "LOOKUP_GROUP_ID",
        "note": "Master code<->description store (status/reason/decision/enum values).",
    },
    "PRODUCT_CATEGORY": {
        "entity": "ProductCategory", "label": "Product Categories",
        "order_by": "CODE",
        "note": "Product category definitions.",
    },
    "PRODUCT_APPROVAL_MATRIX": {
        "entity": "ProductApprovalMatrix", "label": "Product Approval Matrix (thresholds)",
        "order_by": "APPROVAL_LEVEL",
        "note": "Who can approve: branch grade x amount band x rank x approval level.",
    },
    "SCORING_PROFILE": {
        "entity": "ScoringProfile", "label": "Scoring Profiles",
        "order_by": None,
        "note": "Which scoring profile applies per product category / application type.",
    },
    "SCORING_RULE": {
        "entity": "ScoringRule", "label": "Scoring Rules",
        "order_by": None,
        "note": "Scoring rule expressions/conditions (incl. recommendation_condition).",
    },
    "SCORING_FIELD": {
        "entity": "ScoringField", "label": "Scoring Fields",
        "order_by": None,
        "note": "Fields fed into scoring.",
    },
}

# FK columns we resolve to a human name, mapped to (target_table, key_col, name_col).
# Only resolved when both tables are in the same schema and reachable.
_FK_RESOLVE: dict[str, tuple[str, str, str]] = {
    "ACTION_STEP_ID": ("ACTION_STEP", "ID", "NAME"),
    "LOOKUP_GROUP_ID": ("LOOKUP_GROUP", "ID", "NAME"),
    "PRODUCT_CATEGORY_ID": ("PRODUCT_CATEGORY", "ID", "NAME"),
    "SCORING_PROFILE_ID": ("SCORING_PROFILE", "ID", "NAME"),
    "RANK_ID": ("RANKS", "ID", "DESCRIPTION"),
    "FINANCING_TYPE_ID": ("FINANCING_TYPE", "ID", "NAME"),
}

# Audit/noise columns to drop from the row rendering (kept out of the md).
_SKIP_COLS = {"CREATED_DATE", "CREATED_BY", "LAST_MODIFIED_DATE", "LAST_MODIFIED_BY"}


@dataclass
class SnapshotResult:
    out_dir: str
    tables: list[dict]
    total_rows: int
    written: list[str]
    skipped: list[dict]
    errors: list[str]


def _connect(creds: DbCredentials):
    import oracledb
    kwargs = dict(user=creds.username, password=creds.password, dsn=creds.dsn())
    if creds.sysdba:
        kwargs["mode"] = oracledb.AUTH_MODE_SYSDBA
    return oracledb.connect(**kwargs)


def _fq(schema: str, table: str) -> str:
    # identifiers are from our hardcoded allowlist only
    return f'{schema}."{table}"'


def _table_exists(cur, schema: str, table: str) -> int | None:
    cur.execute(
        "select count(*) from all_tables where owner=:o and table_name=:t",
        o=schema.upper(), t=table.upper(),
    )
    return cur.fetchone()[0]


def _columns(cur, schema: str, table: str) -> list[str]:
    cur.execute(
        "select column_name from all_tab_columns where owner=:o and table_name=:t "
        "order by column_id",
        o=schema.upper(), t=table.upper(),
    )
    return [r[0] for r in cur.fetchall()]


def _build_resolver(cur, schema: str, fk_col: str) -> dict[str, str]:
    """Return {id_value: display_name} for a resolvable FK column, or {}."""
    target = _FK_RESOLVE.get(fk_col.upper())
    if not target:
        return {}
    tbl, key_col, name_col = target
    if not _table_exists(cur, schema, tbl):
        return {}
    try:
        cur.execute(f'select {key_col}, {name_col} from {_fq(schema, tbl)}')
    except Exception:  # noqa: BLE001
        return {}
    return {str(k): ("" if v is None else str(v)) for k, v in cur.fetchall()}


def _fmt_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.isoformat(sep=" ")
    s = str(v)
    return s.replace("\r", " ").replace("\n", " ").strip()


def _row_title(table: str, row: dict) -> str:
    """A stable, human-friendly heading for a row."""
    # special-case tables whose natural key isn't code/name
    if table == "PRODUCT_APPROVAL_MATRIX":
        parts = []
        if _fmt_value(row.get("APPROVAL_STEP_TYPE")):
            parts.append(_fmt_value(row["APPROVAL_STEP_TYPE"]))
        if _fmt_value(row.get("BRANCH_GRADE")):
            parts.append(f"grade {_fmt_value(row['BRANCH_GRADE'])}")
        lo, hi = _fmt_value(row.get("AMOUNT_LOWER")), _fmt_value(row.get("AMOUNT_UPPER"))
        if lo or hi:
            parts.append(f"{lo}-{hi}")
        if _fmt_value(row.get("APPROVAL_LEVEL")):
            parts.append(f"L{_fmt_value(row['APPROVAL_LEVEL'])}")
        if parts:
            return " · ".join(parts)
    for key in ("CODE", "NAME", "ID"):
        if key in row and _fmt_value(row[key]):
            val = _fmt_value(row[key])
            # prefer code + name together if both exist
            if key == "CODE" and _fmt_value(row.get("NAME")):
                return f"{val} — {_fmt_value(row['NAME'])}"
            return val
    return "row"


def _render_table_md(table: str, meta: dict, columns: list[str],
                     rows: list[dict], resolvers: dict[str, dict]) -> str:
    out: list[str] = []
    out.append(f"# {meta['label']}")
    out.append("")
    out.append(f"- **Table:** `{table}`  ")
    out.append(f"- **Maps to entity:** `{meta['entity']}`  ")
    out.append(f"- **Rows:** {len(rows)}  ")
    out.append(f"- **Columns:** {', '.join(columns)}  ")
    out.append(f"- **Why it matters:** {meta['note']}")
    out.append("")
    out.append("---")
    out.append("")
    for row in rows:
        title = _row_title(table, row)
        out.append(f"### {title}")
        for col in columns:
            if col.upper() in _SKIP_COLS:
                continue
            val = _fmt_value(row.get(col))
            if val == "":
                continue
            # append resolved FK name inline
            res = resolvers.get(col.upper())
            if res is not None:
                name = res.get(val)
                if name:
                    out.append(f"- **{col}:** {val} ({name})")
                    continue
            out.append(f"- **{col}:** {val}")
        out.append("")
    return "\n".join(out) + "\n"


def snapshot_to_markdown(out_dir: str, creds: DbCredentials,
                         tables: list[str] | None = None,
                         lookup_row_cap: int = 0) -> SnapshotResult:
    """Snapshot the allowlisted tables to ``out_dir`` as .md. Returns a summary.

    ``tables`` optionally restricts to a subset (names must be in the allowlist).
    ``lookup_row_cap`` caps the huge LOOKUP table (0 = whole table).
    """
    schema = creds.schema.upper()
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)

    want = [t.upper() for t in (tables or list(ALLOWLIST))]
    want = [t for t in want if t in ALLOWLIST]

    result = SnapshotResult(out_dir=str(out), tables=[], total_rows=0,
                            written=[], skipped=[], errors=[])

    conn = _connect(creds)
    try:
        cur = conn.cursor()
        for table in want:
            meta = ALLOWLIST[table]
            try:
                if not _table_exists(cur, schema, table):
                    result.skipped.append({"table": table, "reason": "not found in schema"})
                    continue
                columns = _columns(cur, schema, table)

                order_by = meta.get("order_by")
                order_clause = f' order by "{order_by}"' if order_by and order_by in columns else ""
                sql = f'select * from {_fq(schema, table)}{order_clause}'
                if table == "LOOKUP" and lookup_row_cap and lookup_row_cap > 0:
                    sql = (f'select * from (select * from {_fq(schema, table)}{order_clause}) '
                           f'where rownum <= {int(lookup_row_cap)}')
                cur.execute(sql)
                col_names = [d[0] for d in cur.description]
                fetched = cur.fetchall()
                rows = [dict(zip(col_names, r)) for r in fetched]

                # build FK resolvers used by this table
                resolvers: dict[str, dict] = {}
                for col in col_names:
                    if col.upper() in _FK_RESOLVE:
                        resolvers[col.upper()] = _build_resolver(cur, schema, col)

                md = _render_table_md(table, meta, col_names, rows, resolvers)
                fname = f"{table.lower()}.md"
                (out / fname).write_text(md, encoding="utf-8")

                result.written.append(fname)
                result.total_rows += len(rows)
                result.tables.append({"table": table, "entity": meta["entity"],
                                      "rows": len(rows), "file": fname})
            except Exception as exc:  # noqa: BLE001
                result.errors.append(f"{table}: {exc}")
        cur.close()
    finally:
        conn.close()

    # a small index/readme so the repo has an overview section too
    readme = ["# App DB — Reference & Business-Rule Data",
              "",
              f"Snapshot of read-only reference/rule tables from schema `{schema}`.",
              f"Generated: {_dt.datetime.now().isoformat(sep=' ', timespec='seconds')}",
              "", "## Tables", ""]
    for t in result.tables:
        readme.append(f"- **{t['table']}** ({t['rows']} rows) -> entity `{t['entity']}` — `{t['file']}`")
    (out / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
    result.written.append("README.md")
    return result
