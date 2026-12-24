# Version 0.2 implementation notes

This release implements the reliable offline core and automatic host-event adapters from the assessment. It does not claim completion of the entire research roadmap or benchmark superiority.

Implemented: atomic input validation, legacy schema migration, connection closure/WAL, preserved partial updates, scoped preferences and contradiction protection, relevance-ranked unified lexical recall, bounded briefings, candidate correction capture, exact-operation recovery observations, idempotent events, evidence/revision links, optimistic concurrency, source deletion, checkpoints, backups, diagnostics, and reviewable hook configurations for five host families.

Optional local-file-only dense embeddings and reciprocal rank fusion are implemented behind explicit configuration. No model assets are bundled or downloaded. The portable vector scan requires measured scale limits and periodic reindexing. Generative lesson extraction, learned reranking, temporal knowledge graphs, portable branch/environment identity, automatic procedure verification, and calibrated confidence remain future work.

The regression suite includes the original six tests, adapter acceptance across five hosts, actual failed/passing subprocess tests, Windows launcher behavior, blocked outbound calls in the core test process, corruption/rollback/migration checks, source deletion, concurrent writes, restore, and MCP runtime calls. Native application hook dispatch still requires installation/trust and a client-specific acceptance run; JSON fixtures alone do not prove that the application's installed version emits those events.

The migration rehearsal used a private snapshot and preserved all existing values for the eight projects, two original memories, and one style preference. Eight derived catalog index records were added in the snapshot. Production data is migrated on first use after deployment/restart, with a pre-upgrade backup retained privately.

Compatibility: existing MCP tool names remain, but their responses are now structured objects instead of Markdown strings. Strict consumers must adapt. Old named-project records are deliberately not guessed into path-based automatic scope. Prebuilt version 0.1 executables are not rebuilt.

Distribution: the source archive excludes personal databases, private backup copies, generated machine-specific profiles, model weights, and old executables. Dependencies must be provisioned for the target platform; `requirements-tested.txt` records the tested environment rather than claiming to be a complete portable wheel bundle.
