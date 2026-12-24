# MCP-Memory 0.2

Private local memory for coding agents, with automatic host-event capture, evidence references, history, scoped recall, and resumable working state. Each team member owns a separate database; there is no synchronization or cloud inference.

## What runs automatically

After a supported host's hooks are installed and trusted, no per-incident “save this” request is needed:

- Failed tool operations become observed episodes.
- An exact operation rerun that succeeds in the same host/session/checkout creates a recovery observation with linked evidence.
- User prompts containing correction/preference signals become candidate lessons, without overriding accepted preferences.
- Session/prompt entry returns a bounded private-memory briefing for the current checkout.
- A host-provided end-of-turn summary can preserve working state. Explicit checkpoint/finalization tools cover hosts that do not supply a summary.

The deterministic capture pipeline does not claim to understand every mistake. A successful rerun proves a limited observation, not its causal fix. A failed test might be expected. Proposed lessons remain candidates; explicit preferences beat contradictory inferences. English and a small set of Malay correction markers are supported; nuanced corrections may require `record_mistake` or `finalize_task` until a locally evaluated extraction model is added.

No whole-transcript scraping, hidden edit monitoring, external LLM calls, or automatic command execution is performed. Hook adapters receive only the host-provided event fields. Different commands are not automatically labeled a verified fix for one another.

## Runtime

Python 3.11+ with the core dependencies in `pyproject.toml`. The tested runtime is recorded in `requirements-tested.txt`; it is an environment snapshot, not a universal cross-platform lock. CPU operation is supported; no GPU or model weights are required for lexical memory.

```powershell
python server_entry.py
python -m mcp_memory.cli diagnostics
python demo.py
python -m pytest tests -q
```

Existing `python -m mcp_memory.server` configurations still work. Old binaries under `dist/` are not updated by source changes; do not distribute them as version 0.2.

For an offline installation, provision Python and compatible dependency wheels through your organization's approved process. Install from a local wheelhouse with `pip --no-index --find-links <wheelhouse> ...`; do not expect the source archive to contain dependencies or models. The hook entry scripts can run from source without an editable install when their chosen Python already has the dependencies.

## Private storage and upgrade

Default: `~/.mcp_memory/memory.db`, outside the checkout. `DATA_DIR` and `DB_NAME` override this location. Use a private directory for each OS account. Do not point different team members at a network-shared SQLite file. Multiple local clients for the same member may use the same private database.

Version 0.1 data is migrated transactionally on first use. Before replacing a running installation, stop its hosts and make an SQLite backup, then restart all clients. The deployment script used for this upgrade makes a source backup and a database snapshot before applying files. Keep those private backups out of team distribution packages.

```powershell
python -m mcp_memory.cli backup C:\private-backups\memory-before-upgrade.db
```

Backup destinations must be new files. Restoring is an operator action: stop clients, preserve the current database, then restore the chosen snapshot with appropriate handling of SQLite WAL/SHM files. Do not overwrite a live database.

## Configure host adapters

Generate profiles separately on every member's machine. Paths are discovered or supplied, not copied from another member's installation:

```powershell
python -m mcp_memory.cli generate-integrations --output integrations
```

Generated JSON files are reviewable fragments; generation does **not** install or enable them. On Windows, they call the generated `run-hook.cmd`, passing event JSON directly through stdin. No PowerShell execution-policy or hook-trust bypass is configured. A member can choose a different compatible Python with `--python` and source checkout with `--source-root`.

| Host | Where to merge the generated configuration |
|---|---|
| Codex | `~/.codex/hooks.json`; review/trust through the supported hooks UI or `/hooks` |
| Claude Code | Merge `hooks` into user/project `.claude/settings.json`; review permissions |
| Kiro current IDE / CLI V3 | Place `kiro.hooks.json` in `.kiro/hooks/`; current v1 standalone schema |
| Qoder | Merge `hooks` into `.qoder/settings.json`; IDE/CLI payload differences are normalized |
| Antigravity | Merge the named hook into `.agents/hooks.json` or `~/.gemini/config/hooks.json` |

Use `mcp-config.json` to register local MCP tools. Codex uses its TOML equivalent. Restart the host and trigger a harmless test event; a visible configuration entry alone does not prove its runtime executes hooks. See [Codex](https://learn.chatgpt.com/docs/hooks), [Claude Code](https://code.claude.com/docs/en/hooks), [Kiro](https://kiro.dev/docs/hooks/), [Qoder](https://docs.qoder.com/extensions/hooks), and [Antigravity](https://www.antigravity.google/docs/hooks).

Adapters are covered by schema/behavior tests, including all five failure/recovery flows. Live application acceptance has to be performed for each team's actual client/version. Kiro Web is outside the local hook support promise. Antigravity's hook error field supports failure detection, but successful output is not fabricated when it is unavailable. Missing working directory/session identity or unsupported payloads are skipped with a sanitized stderr diagnostic. Hooks fail open for agent execution, preventing a memory error from blocking normal work.

Capture filters out this service's own MCP calls and maintenance commands to prevent recursion. Native event IDs are preferred; without one, identical observations in the same session can be coalesced. Persistent diagnostics are exposed through stderr rather than a hidden transcript log.

## Scope and evidence

`get_task_briefing(project_dir, query, ...)` uses canonical checkout identity, independent of folder basename, and includes global preferences. `recall_memories(..., include_cross_project=True)` retains legacy cross-project lookup for deliberate use. New automatic capture does not make unrelated project events global.

Legacy named-project memories remain accessible through recall and project dossiers. Automatic path-based briefings do not silently guess an old project's identity when no root path was recorded; use explicit recall or register the correct project root. Checkout paths identify local working copies; portable repository/branch/environment identity is a later extension.

New records carry full UUIDs, source references, statuses, versions, and timestamps. `inspect_memory` exposes evidence and previous versions. `revise_memory` requires `expected_version` to reject stale concurrent writers. `forget_memory` supports logical deletion of a memory or a source plus linked derived records, FTS entries, revisions, and vectors. Old backup files, project catalog entries, task checkpoints, and forensic disk recovery require separate retention handling; this API is not a disk secure-erase claim.

Partial project updates preserve omitted fields; an explicit empty list clears a list. Project summaries and architecture are included in lexical recall. Retrieval uses actual FTS BM25 ranking rather than severity as a substitute for relevance. Read-only recall does not update counters in the same transaction.

## Optional semantic retrieval

The core never downloads a model. Install compatible optional `semantic` dependencies and provision model files locally. Configure:

```text
ENABLE_VECTOR_SEARCH=true
EMBEDDING_MODEL_PATH=<existing local directory>
EMBEDDING_MODEL_REVISION=<immutable revision or artifact checksum>
```

Then run `python -m mcp_memory.cli reindex-vectors`. Queries combine lexical and local dense candidates with reciprocal rank fusion. Revised records invalidate vectors; rerun indexing after changes. The initial vector store is a portable exact scan suitable for evaluation, not a claimed high-scale ANN engine. A semantic similarity threshold is a starting configuration, not a measured quality guarantee.

Local model loading uses `local_files_only=True`, rejects remote-code execution, forces Hub offline/telemetry-disabled mode, and has no hosted fallback. Missing local assets cause a clear semantic-mode error; leave vector search disabled to use the lexical core. Generative extraction, learned reranking, temporal graphs, and outcome-based confidence calibration are **not enabled** in this release.

## Privacy boundary

Best-effort redaction runs before persistence/indexing and handles common token, private-key, credential-URL, and password assignments. It is not a complete secret/PII detector. Do not ingest sensitive files or raw databases. Memory returned to a cloud-backed host can enter that host's model context; end-to-end offline privacy requires a local host/model or withholding private memory from that consumer. SQLite storage is not represented as encrypted.

## Evaluation and team delivery

The included regressions cover data safety, migrations, preference conflicts, strict scope, exact-operation recovery, event retries, source deletion, concurrent writers, backup restoration, host configuration generation, Windows hook execution, and MCP runtime calls. Core tests deny outbound socket connections; loopback is allowed for Windows asyncio internals. No model-quality or agent-performance improvement is claimed by unit tests.

Run the same fixtures on the team's representative environments. Add held-out coding/investigation tasks and report model/version/budget/hardware details separately. The owner's laptop is not a benchmark baseline. A source distribution excludes all personal databases, credentials, generated machine-specific profiles, old executables, and model assets.
