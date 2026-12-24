"""DB reference/rule ingestion for code-context.

Snapshots an allowlist of *reference / lookup / business-rule* tables from a live
database (read-only, SELECT-only) and writes them as clean Markdown — one heading per
row — into an output folder that is then indexed as an ordinary code-context repo
(same pattern as docs_ingest). This closes the "data-driven config lives in the DB,
not the code" gap (action_step_decision, lookup, product_approval_matrix, scoring_*)
without any schema change to the code index.

Public surface:
    credentials.save_credentials / load_credentials / test_connection
    snapshot.snapshot_to_markdown(out_dir, creds) -> dict
"""

from __future__ import annotations

__all__ = ["credentials", "snapshot"]
