# Indexing documents (UR / CR / SRS) as a separate repo

Business documents (User Reference, Change Requests, SRS) hold knowledge the CODE cannot
provide — screen/workflow ORDER, field rules, decision branches, "why". We index them as a
**separate code-context repo** so they never re-index when code changes (and code never
re-indexes when a doc changes).

## Why separate
- The engine serves multiple repos, each with its OWN index and OWN refresh cycle.
- `my-monorepo` (code) and `app-docs` (documents) are independent: re-indexing one
  does not touch the other.
- Docs rarely change, so `app-docs` is indexed ONCE and left alone. A rare doc edit is a
  fast incremental `refresh_repo` (only the changed file is re-processed).
- `search_all` / `trace_*` still span BOTH repos; results are tagged by repo, so doc-hits
  (`app-docs/...`) are distinguishable from code-hits.

## Pipeline
1. Convert office docs -> clean markdown (headings, tables, numbered workflow lists kept;
   Word XML noise stripped). Uses stdlib only (works in the frozen engine):
   ```
   python -m code_context.docs_ingest.convert <src_dir> <out_dir>
   ```
   - `.docx` preferred; a `.pdf` that duplicates a `.docx` is skipped. Standalone `.pdf`
     needs pdfminer.six (best-effort text only) — else reported, not indexed.
2. Point `out_dir` at a sibling folder, e.g. `context-system/app-docs/` (NEVER inside the
   code repo).
3. Index `app-docs` as its own repo (MCP `index_repo path=<app-docs>` — instant re-attach
   if already built), or `cc_index --repo <app-docs>`.
4. Query: `search_all` returns code + doc hits, repo-tagged.

## Doc parsing
- `.md` / `.markdown` / `.txt` are indexed as language `doc` (parsers/doc_parser.py):
  each markdown heading -> a `section` symbol (nesting via a level stack), so a doc is
  outline-able and its sections are searchable (e.g. "List of Workflow Process",
  "Order Processing"). Plain `.txt` with no headings -> one file-level section.

## AS BUILT (this session)
- docs_ingest/{docx_to_md,pdf_to_md,convert}.py — extractor + folder converter.
- parsers/doc_parser.py + registry (.md/.markdown/.txt -> 'doc') + config languages += 'doc'.
- Converted the OneDrive UR set (PF/MF/AF) -> context-system/app-docs/*.md (4 files) and
  indexed as its own repo: 4 files, 626 section symbols, 0 errors. Verified search_all
  spans my-monorepo + app-docs, repo-tagged, doc-hits rank top for workflow-order queries.
- NOTE: indexing README.md in the CODE repo is now on by default too (doc language); this
  is intentional and harmless. Tests updated accordingly (mini_repo now 10 files).

## Using docs + code together (the point)
Treat the doc as the CLAIM (business/order truth) and the code as the VERIFIER (current
reality). For a flow question: trace the code flow, pull the UR ordering, and flag where
they AGREE or DRIFT — never trust a possibly-stale doc as ground truth on its own.
