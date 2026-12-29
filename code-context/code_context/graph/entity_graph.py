"""Cross-Domain Entity Knowledge Graph.

Correlates and traverses entities across the 3 domains:
1. Documentation: Business specs, requirements, user manuals (sections)
2. Source Code: UI elements, client calls, routes, controllers, services, repositories
3. Database: Tables, columns, foreign keys (from DDLs or table snapshots)

Emits an interconnected knowledge graph with nodes, edges, and a ready-to-render
Mermaid diagram (graph LR).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
import sqlite3

from .flow_tracer import RepoCtx, _sanitize


@dataclass
class EntityNode:
    id: str
    name: str
    qualified_name: str
    kind: str
    category: str  # 'doc' | 'ui' | 'code' | 'database' | 'api'
    repo: str
    file: str
    line: int
    signature: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "kind": self.kind,
            "category": self.category,
            "repo": self.repo,
            "file": self.file,
            "line": self.line,
            "signature": self.signature,
        }


@dataclass
class EntityEdge:
    source: str
    target: str
    kind: str  # 'specifies' | 'calls' | 'routes_to' | 'triggers' | 'reads_writes' | 'foreign_key'
    label: str = ""

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "target": self.target,
            "kind": self.kind,
            "label": self.label,
        }


def _determine_category(kind: str, file_path: str, lang: str) -> str:
    lower_path = file_path.lower()
    if lang == "doc" or kind == "section" or lower_path.endswith((".md", ".txt", ".docx.md", ".pdf.md")):
        return "doc"
    if (
        lang == "sql"
        or kind in ("table", "column", "schema", "procedure", "trigger", "index")
        or "db/" in lower_path
        or "ddl" in lower_path
        or "migration" in lower_path
    ):
        return "database"
    if kind in ("ui_element", "form", "button", "view") or lower_path.endswith((".cshtml", ".jsx", ".tsx", ".vue", ".html")):
        return "ui"
    return "code"


def build_entity_graph(entity_query: str, repos: list[RepoCtx], max_hops: int = 2, max_nodes: int = 40) -> dict:
    """Build a cross-domain knowledge graph correlating docs, code, and database."""
    query_clean = entity_query.strip().lower()
    if not query_clean:
        return {
            "entity": entity_query,
            "counts": {"doc": 0, "ui": 0, "code": 0, "database": 0, "edges": 0},
            "nodes": [],
            "edges": [],
            "mermaid": "graph LR\n  note[Query cannot be empty]",
            "repos_searched": [c.name for c in repos],
        }

    tokens = [t for t in re.split(r"[\s_\-\.:/]+", query_clean) if len(t) >= 2]
    nodes: dict[str, EntityNode] = {}
    edges: list[EntityEdge] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(src: str, dst: str, kind: str, label: str = ""):
        if src == dst:
            return
        key = (src, dst, kind)
        if key not in seen_edges:
            seen_edges.add(key)
            edges.append(EntityEdge(source=src, target=dst, kind=kind, label=label))

    # 1. Harvest matching symbols across all repos
    for ctx in repos:
        conn: sqlite3.Connection = ctx.conn
        repo_name = ctx.name

        # Exact and substring symbol matches
        like_pattern = f"%{query_clean}%"
        sql = """
        SELECT s.id, s.name, s.qualified_name, s.kind, s.line_start, s.signature,
               f.path as file_path, f.lang, s.pagerank_score
        FROM symbols s
        JOIN files f ON f.id = s.file_id
        WHERE LOWER(s.name) LIKE ? OR LOWER(s.qualified_name) LIKE ? OR LOWER(COALESCE(s.signature, '')) LIKE ?
        ORDER BY s.pagerank_score DESC
        LIMIT 30
        """
        try:
            rows = conn.execute(sql, (like_pattern, like_pattern, like_pattern)).fetchall()
        except Exception:
            continue

        for r in rows:
            node_id = f"{repo_name}:{r['id']}"
            category = _determine_category(r["kind"], r["file_path"], r["lang"])
            nodes[node_id] = EntityNode(
                id=node_id,
                name=r["name"],
                qualified_name=r["qualified_name"],
                kind=r["kind"],
                category=category,
                repo=repo_name,
                file=r["file_path"],
                line=r["line_start"],
                signature=r["signature"] or "",
            )

    # 2. Trace 1-hop relationships for found code symbols (callers/callees and database links)
    for ctx in repos:
        conn = ctx.conn
        repo_name = ctx.name
        repo_node_sids = [
            int(n.id.split(":", 1)[1])
            for n in nodes.values()
            if n.repo == repo_name and n.category in ("code", "ui")
        ]

        if not repo_node_sids:
            continue

        ph = ",".join("?" for _ in repo_node_sids)

        # Call edges between symbols
        sql_edges = f"""
        SELECT e.src_symbol_id, e.dst_symbol_id, e.kind,
               s1.name as src_name, s1.kind as src_kind, s1.line_start as src_line, s1.signature as src_sig, f1.path as src_path, f1.lang as src_lang,
               s2.name as dst_name, s2.kind as dst_kind, s2.line_start as dst_line, s2.signature as dst_sig, f2.path as dst_path, f2.lang as dst_lang
        FROM edges e
        JOIN symbols s1 ON s1.id = e.src_symbol_id
        JOIN files f1 ON f1.id = s1.file_id
        JOIN symbols s2 ON s2.id = e.dst_symbol_id
        JOIN files f2 ON f2.id = s2.file_id
        WHERE (e.src_symbol_id IN ({ph}) OR e.dst_symbol_id IN ({ph}))
          AND e.kind IN ('calls', 'references', 'inherits', 'defines')
        LIMIT 40
        """
        try:
            edge_rows = conn.execute(sql_edges, repo_node_sids + repo_node_sids).fetchall()
            for er in edge_rows:
                src_id = f"{repo_name}:{er['src_symbol_id']}"
                dst_id = f"{repo_name}:{er['dst_symbol_id']}"

                if src_id not in nodes and len(nodes) < max_nodes:
                    nodes[src_id] = EntityNode(
                        id=src_id,
                        name=er["src_name"],
                        qualified_name=er["src_name"],
                        kind=er["src_kind"],
                        category=_determine_category(er["src_kind"], er["src_path"], er["src_lang"]),
                        repo=repo_name,
                        file=er["src_path"],
                        line=er["src_line"],
                        signature=er["src_sig"] or "",
                    )

                if dst_id not in nodes and len(nodes) < max_nodes:
                    nodes[dst_id] = EntityNode(
                        id=dst_id,
                        name=er["dst_name"],
                        qualified_name=er["dst_name"],
                        kind=er["dst_kind"],
                        category=_determine_category(er["dst_kind"], er["dst_path"], er["dst_lang"]),
                        repo=repo_name,
                        file=er["dst_path"],
                        line=er["dst_line"],
                        signature=er["dst_sig"] or "",
                    )

                if src_id in nodes and dst_id in nodes:
                    _add_edge(src_id, dst_id, er["kind"], er["kind"])
        except Exception:
            pass

    # 3. Correlate Code ➔ Database Table Mentions
    # Search for table symbols or SQL query mentions
    db_nodes = [n for n in nodes.values() if n.category == "database"]
    code_nodes = [n for n in nodes.values() if n.category in ("code", "ui")]

    for dn in db_nodes:
        table_name = dn.name.lower()
        for cn in code_nodes:
            # If code symbol name or signature mentions table
            if table_name in cn.name.lower() or table_name in cn.signature.lower():
                _add_edge(cn.id, dn.id, "reads_writes", "SQL/ORM")

    # 4. Correlate Docs ➔ Code / DB Sections
    doc_nodes = [n for n in nodes.values() if n.category == "doc"]
    for doc in doc_nodes:
        doc_words = set(re.findall(r"\w+", doc.name.lower()))
        for cn in code_nodes:
            code_words = set(re.findall(r"\w+", cn.name.lower()))
            common = doc_words & code_words
            # If significant keyword overlap (e.g. 'trading', 'loan', 'kyc')
            if any(len(w) >= 4 for w in common) or any(t in doc_words for t in tokens):
                _add_edge(doc.id, cn.id, "specifies", "spec requirement")

        for dn in db_nodes:
            db_words = set(re.findall(r"\w+", dn.name.lower()))
            if doc_words & db_words:
                _add_edge(doc.id, dn.id, "specifies", "data spec")

    # 5. Render Mermaid Diagram
    mermaid_lines = ["flowchart LR"]
    categories = {
        "doc": ("Documentation (Specs & Rules)", "docs"),
        "ui": ("Frontend UI", "ui"),
        "code": ("Backend Implementation", "code"),
        "database": ("Database Tables", "db"),
    }

    # Group nodes by category
    for cat_key, (cat_title, subg_id) in categories.items():
        cat_nodes = [n for n in nodes.values() if n.category == cat_key]
        if cat_nodes:
            mermaid_lines.append(f"    subgraph {subg_id}[\"{cat_title}\"]")
            for n in cat_nodes:
                safe_id = _sanitize(n.id)
                safe_name = n.name.replace('"', "'")
                if cat_key == "database":
                    mermaid_lines.append(f"        {safe_id}[(\"{safe_name}\")]")
                elif cat_key == "doc":
                    mermaid_lines.append(f"        {safe_id}[\"Doc: {safe_name}\"]")
                else:
                    mermaid_lines.append(f"        {safe_id}[\"{safe_name}\"]")
            mermaid_lines.append("    end")

    # Render edges
    for e in edges:
        src_safe = _sanitize(e.source)
        dst_safe = _sanitize(e.target)
        lbl = f"|{e.label}|" if e.label else ""
        if e.kind == "specifies":
            mermaid_lines.append(f"    {src_safe} -.->{lbl} {dst_safe}")
        else:
            mermaid_lines.append(f"    {src_safe} -->{lbl} {dst_safe}")

    if len(mermaid_lines) == 1:
        mermaid_lines.append("    Empty[\"No matching entity connections found\"]")

    mermaid_str = "\n".join(mermaid_lines)

    counts = {
        "doc": sum(1 for n in nodes.values() if n.category == "doc"),
        "ui": sum(1 for n in nodes.values() if n.category == "ui"),
        "code": sum(1 for n in nodes.values() if n.category == "code"),
        "database": sum(1 for n in nodes.values() if n.category == "database"),
        "edges": len(edges),
    }

    return {
        "entity": entity_query,
        "counts": counts,
        "nodes": [n.to_dict() for n in nodes.values()],
        "edges": [e.to_dict() for e in edges],
        "mermaid": mermaid_str,
        "repos_searched": [c.name for c in repos],
    }
