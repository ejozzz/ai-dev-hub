# code-context Enhancements: Cross-Stack Flow Tracing

> Source of truth for the 4 enhancements that close the engine's known gaps for
> full-flow understanding + SRS generation. All go INTO code-context (same engine,
> same DB, same graph, same cc_serve MCP) — NOT a separate MCP.

## Why in code-context (not a new MCP)
All four need the existing AST/symbols/SQLite/graph. The payoff tool
`trace_full_flow` must traverse ONE unified graph (HTTP edges must sit alongside
`calls` edges). So we add new edge kinds, one new parser, and new graph query tools.
The MCP surface just gains tools; Kiro config unchanged (same cc_serve).

CAVEAT: engine is also PyInstaller-frozen into the AI Dev Hub installer — any change
here means re-freeze + re-bundle when we cut a new installer. Dev/testing uses the
venv engine directly, so no immediate impact.

## Verified gaps (confirmed against real source, this session)
1. Call graph = NAME-only static match in `indexing/edge_extractor.py::_resolve_call`
   (splits callee_text on '.', matches by name; no type resolution). Interface
   declarations only emit a symbol — `implements`/`extends` never read → ZERO
   inheritance edges. So callers_of across @Autowired/DI returns 0.
2. No HTTP edges. Edge kinds only: imports/calls/references. No annotation parsing
   (@GetMapping etc. never visited); FE HTTP call URL literal is discarded.
3. View blindness. `parsers/registry.py::_EXT_TO_LANG` allows only
   .py/.js/.jsx/.mjs/.cjs/.ts/.tsx/.mts/.cts/.java/.cs. .cshtml/.html/.vue/.razor
   never opened (walker skips). .tsx parsed as code only (no JSX element symbols).
4. Graph is strictly per-repo (one index.db + graph_cache.pkl per repo). search_all
   fans SEARCH across repos + merges by score, but NO edges span repos.

## Architecture recap (where things plug in)
- Parsers (`parsers/*_parser.py`) emit symbols + RawCall(callee_text, enclosing).
- `indexing/edge_extractor.py::extract_edges` + `_resolve_call` → rows in `edges`
  table (src_symbol_id, dst_symbol_id, kind).
- `graph/builder.py::build_graph` loads symbols as nodes + edges from DB → NetworkX
  (cached at <repo>/.code-context/graph_cache.pkl).
- `graph/queries.py` = callers_of/callees_of/call_chain/impact_of_change.
- `tools/server.py::build_server` registers MCP tools; `tools/registry.py` = per-repo
  handles + search_all.
- DB schema in `db/schema.sql` + `db/migrations/*.sql`. Adding edge kinds/symbol
  kinds may need a migration (new kind values are just strings — likely no schema
  change; a new migration only if we add columns/tables).

## STACK FACTS (to confirm with user before coding harvesters)
- FE = C# (Razor/MVC) calling BE Java over HTTP (e.g. C# PostRequest("/api/...") ⟷
  Java @PostMapping("/...")). CONFIRM exact FE language + call style.
- Repo layout: my-monorepo wrapper with submodules backend/ (Java, my-backend) +
  frontend/ (C#, my-frontend). HTTP linker should index BOTH into ONE graph (the
  natural cross-repo unit). CONFIRM.

## PLAN — 4 features, in build order

### F1. HTTP bridge linker (trace_http_bridge) — HIGHEST ROI, START HERE
- Harvest BE routes: parse Java @GetMapping/@PostMapping/@PutMapping/@DeleteMapping/
  @PatchMapping/@RequestMapping (class-level base path + method-level, concatenated).
  Store as an http_route attribute/symbol on the handler method: {method:GET/POST,
  path:"/api/order-processing/trade/PF"}.
- Harvest FE calls: C# PostRequest/GetRequest/PutRequest/DeleteRequest(...), JS
  axios.get/post/fetch(...). Capture the URL string literal + verb.
- Normalize both: strip scheme/host, normalize /api prefix, path params
  {id}/:id/${x} → wildcard '*'. Match verb+normalized path.
- New edge kind `calls_http` from FE call-site symbol → BE handler symbol.
- CROSS-REPO: since FE/BE are separate repos, this needs edges spanning repos. First
  approach: a workspace-level linker that reads both repos' route/call tables and
  writes cross links (store in a workspace graph, or in each repo's DB with a
  qualified remote id). DECIDE at build time — simplest: build the bridge in-memory
  in the tool over both registered repos rather than persisting cross-repo edges.
- Tool `trace_http_bridge(endpoint?)`: list FE↔BE links (all, or for one endpoint).

### F2. DI / interface resolver
- In parsers: read implements/extends (Java super_interfaces/superclass; C# base_list;
  TS implements) → emit `implements`/`extends` edges (interface_id → impl handled in
  extractor).
- In edge_extractor: when a call resolves to an INTERFACE method, also add edges to
  all concrete impls' same-named method. Flag "N candidate impls" to avoid false
  precision when many implement one interface.
- Fixes callers_of returning 0 across DI. Watch over-linking.

### F3. View / template indexer
- New parsers for .cshtml (Razor), .vue, .html; extract JSX elements from .tsx.
- Emit first-class symbols: html_element/button/form/action-binding with kind like
  'ui_element' + attributes (onclick handler name, form action URL, asp-action).
- Add extensions to _EXT_TO_LANG (needs tree-sitter grammars: Razor/Vue/HTML — may
  require adding tree-sitter-html; Razor has no clean grammar → may regex-extract
  buttons/forms/@Url.Action/ajax as a lightweight pass).
- Link UI action bindings (form action / ajax url / asp-action) into the HTTP graph.

### F4. trace_full_flow(entrypoint) — the payoff
- Given an endpoint or symbol, traverse: UI trigger (F3) → FE controller/handler →
  calls_http (F1) → BE handler → callees (calls + DI edges F2) → DB/3rd-party.
- Emit a Mermaid sequence diagram + collected input/output DTOs.

## TEST STRATEGY
- Crafted mini fixtures: a C# file with PostRequest("/api/x/{id}") + a Java file with
  @RestController @RequestMapping("/api/x") + @PostMapping("/{id}") → assert a
  calls_http edge is created and trace_http_bridge links them.
- DI: interface A + class B implements A, caller uses A.m() → assert edge to B.m().
- Keep all 84+ existing tests green.

## STATUS
- [x] F1 HTTP bridge linker (DONE — 102 tests green, 18 new). See "F1 AS BUILT" below.
- [x] F2 DI/interface resolver (DONE — 107 tests green, +5). See "F2 AS BUILT" below.
- [x] F3 view/template indexer (DONE — 112 tests green, +5). See "F3 AS BUILT" below.
- [x] F4 trace_full_flow (DONE — 115 tests green, +3). See "F4 AS BUILT" below.

ALL 4 GAPS CLOSED. Full suite: 115 tests green (started at 84+). Engine changes are live in
the venv engine (cc_serve.exe / dev). NOT yet re-frozen into the installer — see
"RE-FREEZE TODO" at the bottom.

## F4 AS BUILT
- `graph/queries.py::downstream_calls(symbol, max_depth=6, max_nodes=60)`: bounded BFS
  over `calls` edges (includes F2 DI-fanned edges) from a symbol; returns hops with depth
  + from_symbol_id, ordered (depth, pagerank desc).
- `graph/flow_tracer.py` (NEW): `trace_full_flow(endpoint, repos, max_depth)` composes:
  1. cross-repo HTTP bridge (build_bridge, endpoint-filtered) → FE↔BE link(s).
  2. FE upstream: `_find_ui_triggers` — ui_elements linked by handler call edge to the FE
     handler, OR in the same view file as the client call.
  3. HTTP hop step FE→BE.
  4. BE downstream: downstream_calls from the BE handler → services/DB/integrations.
  5. DTOs: `_dto_for_symbol` (longest signature) for BE handler; deduped.
  Emits `steps` + a Mermaid `sequenceDiagram` per flow. Resilient: no link → returns
  unmatched_servers/unmatched_clients for a partial picture.
- `tools/registry.py::RepoRegistry.trace_full_flow` builds RepoCtx(name, root, conn) per
  indexed repo (cross-repo, like search_all).
- `tools/server.py`: `trace_full_flow(endpoint, max_depth=6)` MCP tool.
- Tests: `tests/test_full_flow.py` (3): full stack stitch (Java controller→@Autowired
  service iface→impl→repo + C# cshtml view+client), via-server-tool, graceful no-match.
- PROVEN Mermaid output (crafted fixture):
    UI_button_submitBtn ->> FE_SubmitTrade: user action
    FE_SubmitTrade ->> BE_tradePF: POST /api/order-processing/trade/PF
    BE_tradePF ->> BE_executeTrade: executeTrade      (DI hop across the interface!)
    BE_executeTrade ->> BE_saveTrade: saveTrade        (repository)
  i.e. one call replaces ~8 manual searches + grep, and the interface→impl hop that used
  to return zero is now traced.

## F1 FIX (post-real-repo validation) — fluent/generic/interpolated C# client calls
Real my-app frontend calls the backend via a wrapper:
    _client.Set(txnId, user).PostRequest<Dto, Result>($"/api/x/trade/PF/{a}/{b}", dto)
The first harvester MISSED these (verified on the live index: 0 FE↔BE links for
order-processing despite 1024 routes + 1974 clients captured — the captured "clients"
were only .cshtml nav links). Three fixes in indexing/http_routes.py:
1. `_member_name()` strips a trailing generic type-arg list so `PostRequest<Dto,Result>`
   resolves to member `PostRequest` (was failing the verb-map lookup). Also handles the
   fluent chain (`.Set(...).PostRequest`) by taking the last dotted segment.
2. `_first_string_literal()` now collects ALL string args and picks the FIRST path-looking
   one by byte offset (so it reliably picks the URL arg, not the DTO), and includes C#
   interpolated/verbatim string node types.
3. `_unquote()` strips `$`/`@`/`$@`/`@$` prefixes so `$"/api/.../{id}"` → `/api/.../{id}`
   → normalized `/api/.../*`.
Tests added (test_http_bridge.py): fluent/generic/interpolated harvest + e2e bridge link
to Java @PostMapping. 117 tests green.
NOTE: FE MVC nav links (/Login/Logout in .cshtml) correctly DON'T match backend API
routes (/login/authenticate) — different URL spaces; that's right, not a miss. The real
API calls live in the *Integration classes, which are now harvested.
NOTE: this fix is in the dev venv engine; the CURRENTLY INDEXED my-monorepo was built
before it, so it still shows 0 links until a re-index with the fixed engine.

VALIDATED ON REAL REPO (2nd re-index): trace_http_bridge went 0 -> 8 FE↔BE links for
order-processing (ApplicationListingIntegration/SystemSettingIntegration -> OrderProcessingResource/
OrderRevertResource), incl. query-string case. Client count 1974 -> 2619 (Integration
calls now captured). ~135 min (was ~152, parse-once fix).

## F1 FIX #2 — literal-vs-mid-path-wildcard matching (found on real repo)
Real gap: FE hardcodes a literal where BE declares a path variable:
    client /api/order-processing/enquiry/PF/{orderId}  -> norm /enquiry/PF/*
    server /api/order-processing/enquiry/{financingType}/{orderId} -> norm /enquiry/*/*
Exact-key matching missed these (PF != *). Fix in graph/http_bridge.py: `_segments_match`
(new) — wildcard-aware, position-by-position, equal segment count, where a SERVER '*'
absorbs any client literal (a param slot accepts any value); differing literals in a
non-wildcard slot still fail (no over-match). Wired as a fallback in build_bridge alongside
_prefix_of_wildcard_route. Tests added (test_http_bridge.py): literal->midpath-wildcard link
+ _segments_match unit. NEEDS the running engine reload to take effect for live queries
(no re-index needed — this is query-time matching, reads existing http_endpoints).

VALIDATED ON REAL REPO: 8 -> 15 links (enquiry PF/HF now link to enquiryOrder),
BUT the first cut OVER-MATCHED (a client /*/*  fanned to 3 backends; an unrelated
${fontServer}/${token}/get -> /*/*/get matched order GET routes). FIXED below.

## F1 FIX #3 — stop wildcard OVER-matching (found on real repo, same session)
The first _segments_match was symmetric (client '*' could absorb a server literal) and
had no anchor, so mostly-wildcard client paths matched unrelated concrete routes. Rewrote
_segments_match with TWO guardrails:
  1. ASYMMETRIC: only a SERVER '*' absorbs a client literal (path variable accepts any
     value); a CLIENT '*' matches ONLY a server '*', never a server literal. Kills
     '/*/*/get' -> concrete-route collisions.
  2. LITERAL ANCHOR: the paths must share >=1 identical non-wildcard segment. Kills the
     unrelated-tool false link and one-client-fans-to-many-backends. The exact-string
     shortcut also now requires a literal (so '/*/*' == '/*/*' does NOT link).
Trade-off (correct, honest): a client /order-processing/{financingType}/{caseNo} (verb GET,
both segments runtime values) no longer links to the concrete /PF/{caseNo} or /HF/{caseNo}
routes — because which one it hits is a RUNTIME value, unknowable statically; linking to
both would be guessing. It shows as unmatched, which is accurate. enquiry/PF & enquiry/HF
still link (they share the 'enquiry' literal anchor). Tests: anti-over-match unit cases +
e2e (fontSave /*/*/get must NOT link; enquiry/PF must link). 120 tests green.

## PERF FIX — parse-once two-pass edge rebuild (regression I introduced in F2)
The F2 two-pass rebuild originally re-read + re-parsed EVERY file TWICE (once per phase),
turning the silent "resolving edges" step into ~2-3x its old cost on a 6.5k-file repo (the
~1hr silent window the AI saw). Fixed in indexing/sync.py::_rebuild_all_edges:
- PARSE ONCE: each file parsed a single time into a cache list[(file_id, rel_path,
  ParsedFile)]; both passes reuse it. New _write_file_edges() writes from an already-parsed
  ParsedFile (no re-parse). Per-file try/except so one bad file can't abort the rebuild.
- PROGRESS: reports every 25 files — phase 'resolving edges' (parse + inherit pass) then
  'linking calls' (calls + DI fanout + HTTP pass), so index_status shows live percent/ETA
  instead of a frozen counter. Threaded from full_index.
- Incremental path (_rebuild_edges_for_paths / _resolve_file_edges) kept as-is (re-parses
  the small dirty set, cheap, phase='all').
Verified: identical edges (DI fanout, implements, http) + progress phases now emitted.

## F2 FIX — DI over-fanning + cross-language collisions (found via trace_full_flow on real repo)
trace_full_flow worked (10 order flows traced end-to-end w/ Mermaid + DTOs), but the
DEEP call-graph over-fanned:
  - `save`/`findById` fanned to ALL ~35 *ServiceImpl.save (name-only DI fanout hit every
    interface declaring the name).
  - cross-language leaves: a Java call to getCurrentInstant/getContext linked to a JS
    function of the same name (tinymce etc).
Fixes (edge_extractor.py) — EXTRACTION-TIME (needs a re-index to take effect):
  - file_lang map + _lang_family (js/ts->'web'; java/csharp/python/view distinct) +
    _langs_compatible (view may call csharp code-behind OR web/js; else exact family).
  - interface_method_impls now (a) SUPPRESSES fanout when a name is declared on >3 distinct
    interface owners (ubiquitous save/findById) and (b) language-gates results. Kills the
    35-way save fan-out; keeps legit 1-impl @Autowired DI.
  - _resolve_call global by-name fallback now language-filtered before the unambiguous
    check -> no Java->lone-JS-symbol links.
  - DI fanout site language-gated per edge.
Trade-off (honest): the top of each flow (UI->HTTP->controller->primary service) stays
accurate; a ubiquitous leaf like save() now links to at most the type-anchored impl rather
than guessing all — deep leaves are tighter, not exhaustive. Tests: test_di_overfan.py (2)
+ full-flow UI trigger still works (view<->csharp compat). 122 tests green.
NOTE: view->csharp compatibility was required so Razor onclick="Handler()" still links to
the C# handler (a legit cross-language surface).

## F3 GAP CLOSED — UI leg of the flow (button -> JS -> ajax -> MVC controller -> integration)
The real my-app chain is:
  button onclick="submitOrder(id)"  (ui_element in .cshtml)
    -> JS fn submitOrder() in a <script> block
       -> $.post("/Case/SubmitOrder", ...)              (ajax to an MVC controller route)
          -> [HttpPost] CaseController.SubmitOrder       (MVC action)
             -> _integration.SubmitOrderAsync(...)       (call edge)
                -> PostRequest("/api/...")                 (F1 HTTP client -> Java route)
Two links were missing: (a) onclick -> JS function (JS in <script> was never indexed),
(b) ajax URL -> MVC controller action (MVC actions were never routes). Fixes:
- indexing/http_routes.py::harvest_csharp_mvc_actions - a `<Name>Controller` class emits
  its public action methods as role='server' routes /{Name}/{Action}, verb from
  [HttpGet/Post/...] attr (else ANY); [Route]/[HttpPost("x")] override; skips
  private/protected/internal + [NonAction]. So frontend ajax links to them via the bridge.
- parsers/view_parser.py::_extract_scripts - parses <script> bodies with the real JS
  parser, offsets lines, merges symbols/calls/https. JS fns become symbols, onclick
  handlers resolve to them, their ajax URLs are harvested anchored to the JS fn.
- graph/flow_tracer.py::_find_ui_triggers - bounded reverse walk (depth 6) from the FE
  handler over `calls` edges, collecting ui_elements, AND crossing the internal
  ajax->MVC-controller hop via _bridge_client_symbols_for_servers (query-time route match).
Tests: test_ui_flow_gap.py (3). 125 tests green. EXTRACTION-time -> needs a re-index for
the UI leg to appear on my-app (new MVC server routes + <script> JS symbols).
REMAINING (limitation, tackled next): deep-leaf name-twins (setCaseNo/save resolving to a
same-named method on an unrelated class) - needs type-aware resolution.

## LIMITATION FIXED — name-twin leaves (ambiguous qualified calls)
Symptom (real order trace): convertToPFDTO -> SpekarAuditCriteria.setCaseNo, i.e. a
`someVar.setCaseNo(...)` call attached to an UNRELATED class' same-named setter.
Root cause: _resolve_call step 4 (global by-name fallback) linked a receiver-qualified
call to a global name-match even when the receiver type was unproven.
Fix (edge_extractor.py::_resolve_call step 4): link ONLY when there is EXACTLY ONE
same-named candidate repo-wide (safe for both `helper()` and `x.saveTrade()` — nothing
else it could mean). With MULTIPLE candidates + unresolved receiver -> `references` (no
fabricated edge). Preserves legit single-target resolution (e.g. executeTrade->saveTrade)
while killing the arbitrary-pick name-twin. (First attempt blocked ALL qualified calls and
broke saveTrade; corrected to the unique-candidate rule.)
Tests: test_name_twin.py (2). 127 tests green.

## POST-REINDEX ROUND 2 — @Url.Action UI leg + Lombok accessor name-twin
After the re-index, two real cases remained (both now fixed; both extraction-time so a
further re-index is required to see on my-app):

(A) UI leg still empty because the real ajax uses a Razor helper inside a JS template
literal with NO controller arg:
    url: `@Url.Action("SubmitOrder")?tradeInstruction=${x}&orderId=${y}`
Fixes:
- view_parser.py: @Url.Action handled PER <script> block with JS-function anchoring (new
  _url_action_http), single-arg -> /X (controller implicit), two-arg -> /Ctrl/Act.
- http_bridge.py::_action_name_match — a single-segment client /X matches a server route
  whose LAST segment == X (X len>3, server >=2 segs). Wired into build_bridge fallback.
- flow_tracer.py::_bridge_client_symbols_for_servers also uses _action_name_match (the
  missing piece that kept ui_triggers empty).
Result: button -> submitOrder (JS fn) -> @Url.Action /SubmitOrder -> MVC
/Case/SubmitOrder -> SubmitOrderAsync -> /api/... -> Java. ui_triggers now populated.

(B) convertToPFDTO -> SpekarAuditCriteria.setCaseNo was NOT a classic name-twin: setCaseNo
is the ONLY source-level match (the real OrderDetailDTO.setCaseNo is Lombok @Data
generated, absent from the AST). The unique-candidate rule linked the unrelated one.
Fix: _resolve_call step 4 — a RECEIVER-QUALIFIED call to a trivial accessor
(_is_trivial_accessor: set/get/is + uppercase suffix) does NOT fabricate the unique-global
link (-> references). Non-accessor unique qualified calls (e.g. saveTrade) still resolve.
Tests: test_name_twin.py (4 total incl. accessor cases). 129 tests green.

## NEW MCP TOOLS ADDED (surface summary)
- trace_http_bridge(endpoint?, repo?)  — FE↔BE HTTP links (F1).
- trace_full_flow(endpoint, max_depth?) — end-to-end flow + Mermaid + DTOs (F4).
Existing tools (callers_of/callees_of/call_chain/impact_of_change) are now MORE accurate
because the graph has DI-fanned calls edges (F2) and view/handler edges (F3).

## SCHEMA / CONFIG CHANGES (for re-index awareness)
- Migration 005 adds `http_endpoints` (auto-applies on write-connection open; read-only
  server tolerates absence). Existing indexes must be re-indexed (full) to populate
  http_endpoints + implements/extends edges + ui_element symbols + DI fanout. A plain
  refresh only re-resolves changed files; a FULL re-index is needed to get the new edges
  across the whole repo. => After deploying, run index_repo force=true (or delete
  .code-context and re-index) on my-monorepo.
- config languages now include 'view' (cshtml/razor/vue/html/htm). config.yaml updated.

## WAL CHECKPOINT — reclaim disk + fix "index looks empty -> forced re-attach"
Symptom seen live: a ~7.4 GB orphaned index.db-wal never folded into index.db, wasting
disk AND leaving the index in a state where an unclean process exit made it look empty on
next open -> the server pruned the repo from the registry -> user had to re-attach every
reconnect. Fix:
- db/connection.py::checkpoint_wal(conn) — PRAGMA wal_checkpoint(TRUNCATE), best-effort
  (never raises; tolerates read-only/busy).
- Called at the END of full_index and incremental_sync (WAL is largest right after the
  write burst) -> folds WAL into index.db + truncates -wal to 0. VERIFIED: fixture index
  leaves index.db-wal = 0 bytes (was multi-GB).
- RepoRegistry.close() checkpoints each handle on clean server shutdown (belt-and-suspenders).
- The existing 7.4 GB WAL on my-monorepo clears when the NEXT full re-index completes.
- EXTRACTION/engine change -> part of the final re-index batch; needs re-freeze for installer.

## RE-FREEZE TODO (installer)
The AI Dev Hub installer bundles a PyInstaller freeze of this engine. These enhancements
are ONLY in the dev venv so far. To ship: re-freeze cc_serve (cc_serve.spec), re-bundle
into ai-dev-hub, rebuild NSIS installer (short-path junction C:\adh + prune torch/include).
No new runtime deps were added (regex-based view parser, no new tree-sitter grammars), so
the freeze should be a straight rebuild.

## F3 AS BUILT
- DECISION: regex-based view parser, NOT tree-sitter grammar — only python/java/js/ts/c#
  grammars are installed; adding html/vue/razor grammars would bloat the frozen installer.
  For .tsx/.jsx, JSX is already parsed by the tsx grammar (jsx_opening_element etc.), so a
  future JSX-element pass can reuse it; F3 focused on the markup views which are the gap.
- `parsers/registry.py`: added .cshtml/.razor/.vue/.html/.htm → lang 'view' → ViewParser.
- `config.py` + `config.yaml`: added 'view' to the languages list (walker filters by
  cfg.languages — WITHOUT this the view files are skipped; this was the key wiring).
- `parsers/view_parser.py` (NEW): regex pass emitting
  - `ui_element` RawSymbols for <button>/<a>/<form>/<input type=submit|button|image>/
    <select>/<textarea>, named "tag:label" (label from id/name/value/asp-action), deduped.
  - HTTP client calls (RawHttp role='client') from: form/anchor action|href|formaction|
    data-url|data-action|hx-get|hx-post; asp-controller/asp-action → /Ctrl/Act;
    @Url.Action("Act","Ctrl")/@Html.Action → /Ctrl/Act; inline <script> $.get/$.post/
    $.ajax/axios.*/fetch with literal URL. verb: form default POST (or method attr).
  - event handlers (onclick/@onclick/v-on:click/@click/(click)/ng-click) → RawCall from
    the ui_element to the handler symbol name (_clean_handler pulls the leaf call name).
- These flow through the SAME pipeline (symbols, chunks, http_endpoints), so view action
  URLs participate in trace_http_bridge (verified: a .cshtml form POST links to Java
  @PostMapping) and ui_element symbols are searchable + graph nodes.
- Tests: `tests/test_view_indexer.py` (5): registration, direct cshtml/vue parse, indexed
  ui_element symbols, view action → HTTP bridge link to backend handler.
- NOTE: chunker handles kind='ui_element' fine (single short head chunk). error_ratio=0.

## F2 AS BUILT
- `parsers/base.py`: `RawInherit(subtype, supertypes[], kind['implements'|'extends'], line)`
  + `ParsedFile.inherits`.
- Java: `_emit_inherits` reads `superclass` (extends), `interfaces` (implements),
  `extends_interfaces`; `_type_names` strips generics, dedupes, preserves order.
- C#: `_emit_inherits` reads `base_list` — all bases recorded as 'implements' (C# doesn't
  syntactically separate class vs interface base).
- TS/JS: `_emit_inherits` reads `class_heritage` → extends_clause/implements_clause.
- `edge_extractor.py`: SymbolIndex builds `types_by_name` (class|interface|enum) +
  `subtypes_of` (from persisted implements/extends edges); `methods_of_class` now includes
  interface/enum owners. New: `impl_methods(owner_id, name)` (recursive subtype walk),
  `interface_method_impls(name)` (any interface declaring `name` that has subtypes → impl
  methods). `extract_edges(phase='all'|'inherit'|'calls')` emits implements/extends edges
  and, after each call, a DI FANOUT: adds real `calls` edges from the caller to concrete
  impl methods — by (a) resolved-dst owner and (b) call simple-name — so it works even when
  the call resolves ambiguously (interface+impl share the method name).
- `sync.py::_rebuild_all_edges` is now TWO-PASS: pass 1 (phase='inherit') writes
  imports+implements/extends; rebuild SymbolIndex; pass 2 (phase='calls') resolves
  calls + DI fanout + HTTP harvest. Incremental uses phase='all' (subtypes_of from DB edges).
- callers_of/callees_of filter to calls/references, so implements/extends edges don't
  pollute them; the DI fanout `calls` edges make callers_of(implMethod) find interface callers.
- Tests: `tests/test_di_resolver.py` (5) — Java @Autowired + C# injected-interface both link.
- KNOWN LIMITATION: incremental add of a NEW impl file won't retroactively fan out callers
  in unchanged files (their edges aren't re-resolved); a full reindex fixes it. Acceptable.

## F1 AS BUILT
- Migration 005 + schema: `http_endpoints(id, file_id, symbol_id, role['server'|'client'],
  verb, raw_path, norm_path, line)`.
- `indexing/http_routes.py`: `normalize_path` (strip scheme/host, query/frag; {id}/:id/
  ${x}/#{x}/%s → '*'; collapse slashes; leading slash; drop trailing), `strip_api_prefix`
  (/api and /api/vN), `match_keys` (norm + api-stripped), `join_paths`; harvesters
  `harvest_java_routes` (@Get/Post/Put/Delete/PatchMapping + @RequestMapping w/ method attr;
  class-level @RequestMapping base concatenated; RestController/Controller flag),
  `harvest_csharp_calls` (PostRequest/GetRequest/PutRequest/DeleteRequest/PatchRequest +
  GetAsync/PostAsync/PostAsJsonAsync/... ), `harvest_js_calls` (axios.get/post/..., fetch,
  $.ajax/$.get/$.post, api.post). Literal URL required; interpolated-only → '*' wildcard.
- `parsers/base.py`: `RawHttp(role, verb, raw_path, line, enclosing_symbol)` +
  `ParsedFile.https`. Java/C#/JS parsers call harvesters at end of parse_file (try/except
  so harvest never breaks parsing).
- `indexing/edge_extractor.py`: `HttpRow` + `extract_http_rows` (anchors to enclosing
  symbol by same-file name lookup; computes norm_path).
- `indexing/sync.py`: `_resolve_file_http` writes rows per file (idempotent: delete file's
  rows then insert); `_rebuild_all_edges` clears the table first.
- `tools/registry.py::RepoRegistry.trace_http_bridge(endpoint?, repo?)` — reads
  http_endpoints across ALL indexed repos (or one), correlates in-memory.
- `graph/http_bridge.py::build_bridge` — match client→server by (verb, norm key) with
  api-stripped fallback + `_prefix_of_wildcard_route` (client "/x/y" links to server
  "/x/y/*" when C# concat drops the runtime param). Verb ANY compatible with any.
  Returns links[{verb, path, frontend{repo,symbol,file,line,raw_path}, backend{...}}],
  unmatched_clients, unmatched_servers, counts.
- `tools/server.py`: `trace_http_bridge` MCP tool registered (endpoint?, repo?).
- CROSS-REPO: no cross-repo edges persisted — bridge built at query time (as planned).
- Tests: `tests/test_http_bridge.py` (18). Fixed `tests/test_migration_drift.py` to assert
  max(_discover_migrations()) instead of hardcoded '4'.
- NOTE for F4: HTTP link is currently a query-time correlation, NOT a graph edge (repos
  have separate DBs/graphs). trace_full_flow must compose: within-repo graph traversal
  (calls/DI edges) + cross-repo HTTP correlation from build_bridge. Keep this in mind.
