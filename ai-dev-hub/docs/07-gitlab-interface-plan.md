# AI Dev Hub — GitLab Interface: Implementation Plan

> Status: **DRAFT for review.** This is a proposal to react to, not final. Open
> questions and decisions to confirm are marked **[DECIDE]**.

## 1. Goal

Add a **GitLab module** to AI Dev Hub: a human-facing workspace (a second "model"
of the app, alongside the code-context engine) for doing GitLab work without leaving
the hub — browsing and reviewing merge requests, commenting, approving, and running
a **visual, safety-checked cherry-pick workbench**.

The headline capability, and the reason this is worth building, is the
**cherry-pick safety analysis**: before a commit is applied to a target branch, the
hub shows whether the pick would **overwrite newer work** on the target (the
"file goes backwards in time" problem), commit by commit and file by file.

## 2. Architecture: hybrid (confirmed)

Two data sources, each doing what it's best at.

```
┌──────────────────────── AI Dev Hub — GitLab module ─────────────────────────┐
│                                                                              │
│   UI (React)                          Rust backend                           │
│   ─────────                           ────────────                           │
│   Merge Requests view  ───────────▶   GitLab API client (reqwest, HTTPS)     │
│   Review / comments    ◀───────────   → MRs, diffs, discussions, approvals,  │
│   Approvals / merge                     pipelines, merge  (network + token)  │
│                                                                              │
│   Compare + Cherry-pick  ─────────▶   Local git engine (git CLI / gix)       │
│   workbench            ◀───────────   → merge-base, divergence, 3-way diff,  │
│   Conflict resolution                   cherry-pick apply, conflict detect,  │
│                                         SAFETY ANALYSIS  (local, offline)    │
└──────────────────────────────────────────────────────────────────────────── ┘
                    │ HTTPS (outbound only, token auth)
                    ▼
             Self-hosted GitLab server
```

- **GitLab API (collaboration):** MRs, diffs, discussion threads, inline comments,
  approvals, pipeline status, create/merge MR. Requires the self-hosted base URL +
  a personal access token.
- **Local git (cherry-pick workbench):** everything about comparing branches and
  applying/​resolving cherry-picks runs against the **repo already checked out on
  disk** (the same repos in the Repositories screen). Fast, offline, and — critically
  — the only place we can compute the merge-base lineage needed for safety analysis
  and actually resolve conflicts.

This stays consistent with the app's **port-free** rule: the API client makes
*outbound* HTTPS calls; it opens no listening socket.

**DECIDED — user chooses the target per operation:**
- **Local working copy** (default): apply to a temporary worktree, resolve conflicts
  in-hub, then commit + push / open an MR. Enables the full safety analysis and
  in-hub conflict resolution below.
- **Server-side branch + MR**: for simple, known-clean picks, create the branch and
  MR on GitLab directly (no local checkout touched). The workbench recommends the
  local path when safety analysis flags risk (newer-on-target / conflict).

The workbench presents this as a choice ("Apply locally" vs "Cherry-pick on GitLab")
at apply time, defaulting to local because that's where the safety + conflict tooling
lives.

## 3. The cherry-pick safety problem (core feature)

### 3.1 The failure it prevents

You cherry-pick commit `X` (made on `sit`) onto `uat`. Git applies `X`'s diff. But
`uat`'s copy of `foo.js` is **newer** than the version `X` was based on — someone
already advanced `foo.js` on `uat`. The cherry-pick "succeeds" but silently
**reverts** those newer changes. No conflict is raised; the regression is invisible.

### 3.2 What the hub computes (before applying)

For each selected commit, and each file it touches:

1. **Merge-base (`B`)** of the commit's branch and the target branch.
2. **Target-side history since B:** has the target modified this file *after* B?
3. **Verdict per file:**
   - `clean` — target hasn't touched this file since B; safe to apply.
   - `newer-on-target` — **⚠ target has newer changes**; applying may move the file
     backwards. Show exactly which target-side lines/hunks would be clobbered.
   - `conflict` — overlapping edits; git would raise a conflict (resolve in-hub).
   - `already-present` — the commit's change is already on the target (e.g.
     previously cherry-picked); picking again is a no-op or a revert risk. Detected
     via patch-id / `git cherry` equivalence.
4. **Commit-level roll-up:** a single badge per commit (safe / needs-attention /
   already-present) so you can scan a list fast.

### 3.3 UI for it

- **Two-branch header:** source (pick *from*) and target (pick *onto*) pickers.
- **Divergence list:** commits on source not on target (like `git log target..source`),
  each with the safety badge, author, date, message, files-touched count.
- **Per-commit drill-down:** the commit's diff, and a **"target comparison" panel**
  showing, per file, the verdict and — for `newer-on-target` — a 3-way view
  (base / target-current / incoming) highlighting what would go backwards.
- **Selection + plan:** tick the commits to pick (in order), see a combined preview.
- **Dry-run then apply:** apply to a scratch worktree first (no risk to your working
  copy), report result, then commit for real on confirmation.

**DECIDED — yes, detect "already-present" via patch-id.** After a cherry-pick, the
commit on the target has a *different SHA* than the original even though the change is
identical. Patch-id fingerprints the *content of the diff* (SHA-independent), so the
hub can warn "this change is already on the target — skip it" and prevent
double-picking (which at best is a no-op, at worst re-reverts).

## 4. Conflict resolution in-hub (confirmed)

When a pick conflicts, resolve it inside the hub:

- A **3-pane merge view** per conflicted file: *incoming (from cherry-pick)* /
  *result (editable)* / *current (target)*, with conflict hunks navigable.
- Per-hunk actions: take incoming, keep current, take both, or hand-edit the result.
- The safety layer feeds this: hunks where the target is newer are flagged so you
  don't blindly "take incoming" and regress.
- On resolve → stage → continue the cherry-pick; on abort → clean rollback
  (`git cherry-pick --abort`, worktree restored).

**Implementation note:** to keep your real working copy safe, the whole operation
runs in a **dedicated git worktree** (a temporary linked checkout). Nothing touches
your main checkout until you explicitly confirm. Abort is always safe.

**DECIDED — v1 = full 3-pane hand-editable merge editor.**
Per conflicted file, a 3-pane view — *incoming (from cherry-pick)* / *result
(fully editable)* / *current (target)* — where you can navigate conflict hunks, use
per-hunk quick actions ("take incoming" / "keep current" / "take both") AND directly
hand-edit the merged result inline. The safety layer flags hunks where the target is
newer so you don't blindly take incoming and regress. This is the richer build but
gives complete in-hub resolution with no editor round-trip. (An "open in external
editor" escape-hatch is still offered as a convenience, but is not the primary path.)

## 5. Code review features (GitLab API) — priority order

Confirmed scope, ranked for phased delivery:

1. **View MRs + diffs** — list MRs (filter by state/author/target), open one, browse
   file diffs. (foundation)
2. **Comments & discussion threads** — read threads; write new comments; **inline
   line comments** on a diff; reply; resolve/unresolve threads.
3. **Approve / unapprove** — see approval state + rules; approve or revoke.
4. **Pipeline / CI status** — per-MR pipeline + job status; link out for logs.
5. **Create MR** — from a branch (e.g. after a local cherry-pick) → source/target,
   title, description, reviewers, labels.
6. **Merge MR** — merge with the project's method (merge/squash/rebase), guarded by
   approval + pipeline state.

Each maps to GitLab REST (v4) endpoints; several already have analogues in the
GitLab MCP, but this module calls the API **directly from Rust** for a synchronous,
GUI-driven experience (the MCP is agent-oriented; see §9).

## 6. Auth & settings (self-hosted)

- **Inputs:** GitLab **base URL** (your server) + **personal access token** (scopes:
  `api` for full review/approve/merge; `read_api` if read-only).
- **Storage:** token in the **OS keychain** (Windows Credential Manager via the
  `keyring` crate), never in plaintext settings or logs. Base URL in `settings.json`.
- **Entry:** a GitLab Settings panel — enter URL + token, "Test connection" button
  (calls `/user`), shows the authenticated username on success.
- **Safety:** token is referenced by key, never echoed back to the UI; redacted in
  any logs.

**DECIDED — support both, auto-detect.** On first use the hub looks for a token it can
reuse (from the GitLab MCP config the app already knows about, or an env var); if
found, it offers "use existing token". Otherwise it prompts for a token stored in the
OS keychain for this module. Either way the resolved token is validated via
`/user`, and the user can always override with a module-specific token in Settings.

## 7. Backend design (Rust)

New module `src-tauri/src/gitlab/`:

```
gitlab/
  mod.rs           # exports
  api/
    client.rs      # reqwest client: base URL + token, GET/POST/PUT, pagination, errors
    mrs.rs         # merge requests: list, get, diffs, merge, create
    discussions.rs # threads, notes, inline comments, resolve
    approvals.rs   # approve / unapprove / state
    pipelines.rs   # pipeline + job status
    models.rs      # typed structs (serde) for GitLab payloads
  git/
    compare.rs     # divergence: target..source commit list (reuse ideas from
                   #   code-context compare_refs, but git-native here)
    safety.rs      # merge-base, per-file verdict (clean / newer-on-target /
                   #   conflict / already-present), patch-id equivalence
    cherry.rs      # worktree mgmt, dry-run apply, apply, --continue / --abort
    conflicts.rs   # parse conflicted files/hunks, stage resolutions
```

Tauri commands (thin, async, over IPC — no ports):

- API: `gitlab_test_connection`, `gitlab_list_mrs`, `gitlab_get_mr`,
  `gitlab_get_mr_diffs`, `gitlab_list_discussions`, `gitlab_create_note`,
  `gitlab_create_inline_note`, `gitlab_resolve_thread`, `gitlab_approve_mr`,
  `gitlab_unapprove_mr`, `gitlab_get_pipeline`, `gitlab_create_mr`, `gitlab_merge_mr`.
- Cherry-pick: `gl_compare_branches`, `gl_cherry_analyze` (safety verdicts),
  `gl_cherry_dryrun`, `gl_cherry_apply`, `gl_cherry_conflicts`,
  `gl_cherry_resolve`, `gl_cherry_continue`, `gl_cherry_abort`.

**git execution: DECIDED — shell out to system `git`.** It *is* real git, so
cherry-pick, worktrees, and conflict markers behave exactly as expected — correctness
matters most for these tricky operations, and every dev machine already has git. Runs
with `CREATE_NO_WINDOW` (the console-hiding fix used for the engine), wrapped in a
small typed helper. (Pure-Rust `gix` rejected for v1: its cherry-pick/worktree/conflict
support is less mature.)

## 8. Frontend design (React)

New sidebar item **"GitLab"** → three sub-views (tabs within the module):

1. **Merge Requests** — filterable list → MR detail (overview, diffs with inline
   comments, threads sidebar, approve/merge actions, pipeline badge).
2. **Cherry-pick** — the workbench of §3: branch pickers, divergence list with safety
   badges, per-commit drill-down + target-comparison panel, selection, dry-run, apply.
3. **Conflicts** (appears when a pick conflicts) — the 3-pane resolver of §4.

Reuses the existing design system (orange accent, light/dark, cards, the modal
pattern from `ConfirmDialog`/`ConfigResultModal`). Diffs use a syntax-highlighted
diff component **[DECIDE]** (add a small dependency like a diff-viewer, or render our
own — I lean on a lightweight library for correctness).

## 9. Relationship to the GitLab MCP (kept separate)

The existing GitLab **MCP** is for the **AI agent** to query GitLab. This new module
is a **human GUI** calling the API directly. They coexist:

- MCP (agent): unchanged; the config generator still emits it.
- GitLab module (human): direct Rust API client, richer interactive UX.

**Bidirectional MCP integration** (e.g. the agent driving this UI, or this UI exposing
its own tools) is **deferred / low priority** per your call. Noted as a future item.

## 10. Milestones (proposed)

- **G0 — Auth + connection.** Settings panel, keychain token, `test_connection`.
  *Exit:* enter URL+token, see your username.
- **G1 — MR browsing.** List MRs + open one + view diffs (read-only).
  *Exit:* browse your project's open MRs and read a diff in-hub.
- **G2 — Review actions.** Comments (incl. inline), threads resolve, approve/unapprove,
  pipeline status.
  *Exit:* leave an inline comment and approve an MR from the hub.
- **G3 — Compare + cherry-pick safety analysis (read-only).** Branch pickers,
  divergence list, per-commit + per-file verdicts (clean / newer-on-target /
  conflict / already-present). **No apply yet.**
  *Exit:* pick `sit`→`uat`, see which commits are safe vs would clobber newer files.
- **G4 — Cherry-pick apply + conflict resolution.** Worktree dry-run, apply, and the
  **full 3-pane hand-editable merge editor** (per-hunk quick actions + inline
  editing), continue/abort. Includes the local-vs-server apply choice.
  *Exit:* cherry-pick a commit end-to-end in-hub, hand-resolve a conflict in the
  3-pane editor, and be warned before overwriting newer target work.
- **G5 — Create/merge MR + polish.** Create MR from a picked branch; merge; error
  states; logs.

**MVP for this module:** G0 + G1 + G3. That delivers browsing + the unique
safety-analysis value fast; G4 (apply) is the next high-value step.

## 11. Risks / things to watch

- **Cherry-pick safety correctness** is subtle (renames, partial hunks, squashed
  history). Must have solid git-level tests with crafted repos (backwards-file case,
  already-present case, rename case).
- **Self-hosted GitLab API differences** across versions; guard with the version
  endpoint and feature-detect where needed.
- **Token security** — keychain only, redaction everywhere, least-scope guidance.
- **Large diffs / many MRs** — paginate, lazy-load diffs.
- **Worktree hygiene** — always clean up temp worktrees; abort must fully restore.

## 12. Decisions (resolved with user)

All open questions are settled:

1. **Cherry-pick target — user chooses per operation.** Local working copy (default,
   full safety + in-hub conflict resolution) *or* server-side branch+MR for
   known-clean picks. See §2.
2. **"Already-present" via patch-id — YES.** Detects changes already on the target
   even when SHAs differ; prevents double-picking. See §3.2.
3. **Merge editor — full 3-pane hand-editable (option 2).** Incoming / editable
   result / current, with per-hunk quick actions AND inline hand-editing. See §4.
4. **Token — support both, auto-detect.** Reuse an existing token (MCP config / env)
   if found, else prompt for a module token in the OS keychain; always validated via
   `/user`. See §6.
5. **Git execution — shell out to system `git`.** Real git = correct cherry-pick /
   worktree / conflict behavior. See §7.
6. **Diff rendering — add a small diff-viewer dependency.** See §8.
7. **Scope — current feature set is sufficient for now.** Extras (issues, MR labels,
   draft/WIP toggle, rebase button) deferred; can be added later without rework.

**Ready to build.** Suggested starting point is the module MVP: **G0 (auth) → G1
(browse MRs) → G3 (compare + cherry-pick safety analysis, read-only)**, then **G4**
(apply + full 3-pane conflict resolution) as the next high-value step.

## 13. Working agreements (confirmed)

1. **Deliver milestone by milestone.** Build and *verify* each milestone (G0, G1, …)
   before starting the next — never all at once. Each has explicit exit criteria
   above; a milestone isn't "done" until its exit criteria are demonstrated live.
2. **Cherry-pick safety correctness is non-negotiable.** The safety analysis (§3) must
   ship with a solid git-level test suite using crafted repositories covering at
   minimum: the **backwards-file** case (target newer than pick base →
   `newer-on-target`), the **already-present** case (patch-id equivalence after a
   prior pick), and the **rename** case (file moved on one side). These tests gate
   G3/G4 — the feature does not ship without them passing.


---

# 14. GitLab workspace + multi-branch compare/cherry-pick (design — my call, for review)

> This section supersedes the earlier two-branch framing. It's my design decision
> for the centerpiece, written up for you to react to. Flag anything that doesn't
> match what you expect.

## 14.1 Active project (persisted, app-wide)

The GitLab section operates on ONE **active project**, chosen once and remembered.

- **Set in Settings** (a new tabbed Settings screen: *GitLab Connection · Active
  Project · About*). Not re-selected on every page.
- An **active project = GitLab project + linked local repo checkout.**
  - The GitLab project (via API) powers MRs, branches, commits, approvals.
  - The linked local repo (one of the repos indexed in Hub Engine) powers compare,
    cherry-pick, conflict resolution, and the semantic (symbol) analysis — these
    need real files on disk at each ref.
- **Auto-match**: the hub compares each local repo's `origin` remote URL to the
  GitLab project's URL and links them automatically; the user can override.
- **Persisted** in settings.json (non-secret: project id/path + linked local path)
  and exposed app-wide via a small zustand store, so every GitLab sub-view reads the
  same active project and it survives restarts.

## 14.2 GitLab screen = a project workspace (tabs)

With an active project selected, the GitLab screen shows sub-views:
- **Merge Requests** (built in G1) — list → detail → diffs; +approve/comment (G2).
- **Branches** — list branches with last-commit + date + author.
- **Commits** — per-branch history; select commits for cherry-pick.
- **Compare** — the centerpiece (below).

## 14.3 The centerpiece: multi-branch, time-aware Compare + Cherry-pick

The real problem being solved: **cherry-picking is dangerous because a change lives
at different points in time across branches** (dev/sit/uat/prod). You need to see
*where a change lives and when*, across several branches at once, and get a
safety verdict before picking — not eyeball commit dates by hand.

### Design decisions (my call)
- **Unit: layered, not a single choice.**
  - You cherry-pick a **commit** (that's the action).
  - The **safety verdict is computed per-file** (that's where "newer-on-target"
    lives).
  - A **symbol/semantic** layer sits on top (signature feature, §14.4).
- **Multi-branch matrix (2–6 branches).** Optimized for promotion flows
  (dev → sit → uat → prod). Pick the branches you care about.
- **Time-aware AND computed.** Show commit timestamps per branch/file *and* compute
  the safe/unsafe verdict — never rely on the user eyeballing dates.

### The multi-branch matrix view
Pick N branches + a subject (a file, a commit, or a symbol). The matrix shows, per
branch:
- last commit that touched it, its **date/time**, author, short SHA;
- state vs the others: **same / ahead / behind / diverged**;
- for a chosen target branch, a **cherry-pick safety verdict** per file:
  - `clean` — safe to apply.
  - `already-present` — effectively already on target (patch-id match) → skip.
  - `⚠ newer-on-target` — target's version is NEWER (later commit date / not an
    ancestor); applying would move it **backwards**. Shows exactly which target-side
    changes would be clobbered.
  - `conflict` — overlapping edits; resolve in-hub.

### Cherry-pick from the matrix
Select a commit + a target branch → **safety analysis shown first** → apply on the
linked **local checkout** (temporary git worktree, working copy untouched until
confirm) → **in-hub 3-pane conflict resolution** if needed → commit + push / open MR.
(Full mechanics per §3/§4 earlier.)

## 14.4 Semantic-aware compare (signature feature)

Beyond line diffs, use the **code-context engine** (already built: `compare_refs`
does file- AND symbol-level diff between two refs locally) to show comparison at the
**symbol level**:
- "function `authenticate_user` signature changed between sit and uat"
- "class `PaymentService` added on sit, absent on uat"
- "method `X.foo` removed on target"

Layered onto the matrix: for a changed file, expand to see *which functions/classes*
differ, not just which lines. No GitLab UI does this; we can because the engine is
in-process. (Graph-based "impact of cherry-picking this" is a later stretch.)

## 14.5 Data sources recap
- **GitLab API:** projects, branches, commits, MRs, approvals, pipelines.
- **Local git (linked repo):** merge-base, per-file timestamps/ancestry, the safety
  verdict, cherry-pick apply + conflict resolution.
- **code-context engine (`compare_refs`):** symbol-level semantic diff.

## 14.6 Proposed build order
1. **Active-project layer** — Settings tab + persistence + zustand store +
   GitLab↔local-repo auto-match. (Backbone; everything else reads this.)
2. **Branches + Commits sub-views** (API) — needed to feed the matrix.
3. **Multi-branch compare matrix** — time-aware, per-file safety verdict (local git).
4. **Semantic layer** — symbol-level diff via `compare_refs` on the matrix.
5. **Cherry-pick apply + 3-pane conflict resolution** (local git worktree).
6. Then G2 review (approve/comment/merge) as a parallel track on MRs.

## 14.7 Open items for your reaction
- Is the **multi-branch matrix** (track a change across dev/sit/uat with dates +
  safety verdict) the thing you picture, vs a plain 2-branch side-by-side?
- Confirm **active project = GitLab project + linked local repo** (needed for
  semantic + cherry-pick), auto-matched by remote.
- Any preference on the matrix's primary axis: **branches × files** (a grid), or a
  **timeline** (commits over time per branch)? My call: branches × files grid, with
  a timeline drill-down per file.


---

# 15. Liquibase-aware cherry-pick (grounded in the REAL my-monorepo files)

> Investigated the actual repo (my-monorepo, indexed via code-context). This
> section is based on ground truth, not assumptions.

## 15.1 What the real repo looks like

- Each backend module has its own Liquibase master at
  `backend/<module>/src/main/resources/config/liquibase/master.xml`
  (modules: batch, batch-service, api-service, web-service).
- `master.xml` is a `<databaseChangeLog>` containing a **flat, append-only,
  order-significant list of `<include file="config/liquibase/changelog/NAME.xml"
  relativeToChangelogFile="false"/>` lines.** Order = document order (top runs first).
- New fixes are **appended (mostly at the end)**, ticket-named (e.g.
  `cbp1535_...`, `cbp_epoch..._mantis22211_...`).
- Changesets are one-file-per-change under `config/liquibase/changelog/` (good) —
  so the conflict is NOT in the changesets; it is in the **shared master index**.
- CONFIRMED FAILURE FINGERPRINT already in the file: three includes concatenated
  onto a single physical line (`...0003.../><include ...0007.../><include ...0009../>`)
  — the residue of a git TEXT merge mashing two sides together. This is the exact
  class of breakage (scrambled order / near-duplicates) the tool must prevent.
- Constraints (from user): the single shared master index CANNOT be changed to
  `includeAll` without team sign-off (assume not available); **ordering is
  semantically important**. So the tool manages the symptom safely — it does not
  rely on restructuring.

## 15.2 Core principle

**Never let git text-merge `master.xml`.** Parse it as an ordered list of
`<include>` entries on BOTH refs, reason at the entry level, then re-serialize
cleanly. This is the "works every time" move — git's line merge has no concept of
"ordered include entries", which is why cherry-pick sit→uat keeps colliding here.

## 15.3 Cherry-pick planner behavior for master.xml

For a fix promoted sit → uat, for each `<include>` the picked commit(s) add:
- **already present in uat** (path match) → skip (prevents duplicate include).
- **absent** → compute correct insertion position (default: append at end, matching
  how the file grows; or after the same predecessor it followed on sit when
  inserted mid-list) → propose the exact edit.
- **ordering conflict** → the include exists but at a position that violates order
  vs uat's entries → flag with the specific conflict.

Present as an **entry-level 3-way**: sit order | proposed uat result | uat current —
highlight the new entry, duplicates, order violations. Apply by editing the parsed
list and re-serializing **one include per line** (this also heals the jammed-line
mess). Changeset files apply normally; non-Liquibase conflicts use the standard
3-pane resolver.

## 15.4 Parsing notes (concrete)
- Parse by XML element, NOT by line (file has multiple includes on one line).
- Entry key = the `file` attribute. Preserve `relativeToChangelogFile` etc.
- Keep the `<property>` header block intact; only manage the `<include>` sequence.
- Multiple masters exist (one per module) — the planner picks the master(s) the
  cherry-picked commit actually touches.

## 15.5 Best-practice guidance the tool should surface (teach, not just patch)
- Root-cause fix (when team agrees): split ordering via `includeAll` + sortable
  filenames, or per-release include files — removes the shared-index conflict.
- Interim safety: `.gitattributes` on master.xml to force conflicts (never silent
  auto-merge). NOT `merge=union` (can't guarantee order; can duplicate).
- Prefer merge-based promotion over cherry-pick where the workflow allows (keeps
  ancestry so git itself prevents backward-overwrite/double-apply).


---

# 16. IMPLEMENTATION STATUS (as of this session — source of truth)

## 16.1 What is BUILT and working

### App shell / UI (antd v6, themed to GitHub-style reference)
- Ant Design v6.6.3 + @ant-design/icons. Theme in `src/antdTheme.ts` (orange
  #F58207 primary, GitHub grays, light/dark via algorithm; NO compact algorithm —
  base font 14; page content scoped smaller via `.page-content` in styles.css).
- `src/App.tsx`: antd Layout — dark Sider (3 nav groups: Overview→Dashboard;
  Resources→Hub Engine, GitLab; System→Settings) + user footer; Header with
  collapse, breadcrumb, search, theme toggle, notification bell, avatar. Wrapped in
  `<ConfigProvider>` + `<AntApp>`. Hydrates the GitLab active-project store on load.
- Screens: `Dashboard.tsx` (metric cards + repo list + quick actions + health),
  `EngineScreen.tsx` (engine controls + Repositories card + MCP config generator —
  Repositories folded in here, NOT a separate nav item), `GitlabScreen.tsx`,
  `SettingsScreen.tsx` (tabbed: GitLab Connection / Active Project / About).
- Card headers have an orange accent bar; light-mode cards have shadow + firmer
  border (styles.css). Tables have a shaded, bold, bordered header row.
- Deleted legacy components: ConfirmDialog, ConfigResultModal, ProgressBar,
  ThemeToggle (all replaced by antd). styles.css is minimal (reset + scrollbars +
  the light-mode card/table/header tweaks + `.page-content` font scoping).

### Engine bundling (Approach A — DONE earlier)
- PyInstaller freeze of cc_serve in code-context/ (cc_serve.spec, scripts/
  cc_serve_frozen.py, export_model.py). Shipped as Tauri resource; installer
  `AI Dev Hub_0.1.0_x64-setup.exe` (~287MB) built & verified (engine runs w/o Python).
- Build gotchas documented in earlier sections: MUST use scripts\with-msvc.bat for
  cargo; NSIS MAX_PATH needs short-path junction C:\adh + prune torch/include etc.

### GitLab G0 — auth (DONE)
- Rust: `gitlab/auth.rs` (keychain token via keyring, auto-detect keychain→env→mcp),
  `gitlab/api/client.rs` (reqwest, PRIVATE-TOKEN, normalize_base, redact, friendly
  errors). Commands: gitlab_get_settings/set_base_url/set_token/clear_token/
  test_connection. Token in OS keychain, base URL in settings.json.
- UI: connection card lives in Settings → GitLab Connection tab.

### GitLab G1 — MR browsing (DONE)
- Client: list_projects/list_merge_requests/get_merge_request/get_merge_request_changes
  + list_branches (fetches ALL pages)/list_commits/compare_refs. Commands registered.
- UI: `MrDetail.tsx` (+ `UnifiedDiff.tsx` renders GitLab unified diff text with
  +/- coloring), `mrState.ts`. MR list Table + state filter in GitlabScreen "Merge
  Requests" tab (row → MrDetail full-screen).

### Active project (DONE)
- `store.rs` ActiveProject {id, path_with_namespace, web_url, local_repo}; commands
  gitlab_get/set_active_project + gitlab_match_local_repo (git remote → project path
  normalize match). Zustand store `src/store/gitlabProject.ts` (hydrate/setActive,
  persisted). `ActiveProjectSettings.tsx` in Settings: pick project + "Set as active"
  button (staged, not instant) + auto-match/manual "Link local clone" folder-pick.
  IMPORTANT: local_repo must point at the my-backend git repo = the `backend`
  SUBMODULE inside my-monorepo (…\my-monorepo\backend), not the wrapper.

### Compare workbench Layer 1 — API (DONE, but user finds it clunky)
- `CompareWorkbench.tsx` (GitlabScreen "Compare" tab): base + multi-branch matrix
  (ahead/behind via compare_refs), source→target diff. Branch selects are
  server-searchable (backend list_branches paginates all). Selected branches shown
  as removable chips below the box. NOTE: user felt multi-select matrix harder than
  GitLab — the REAL value is the Release Audit below, not this generic compare.

### Release Audit / Release Readiness (DONE — THE key feature)
- Rust `gitlab/audit.rs` (READ-ONLY: git log/show/patch-id/diff-tree/rev-list/
  rev-parse/merge-base/branch only — NEVER commit/merge/cherry-pick/push):
  - commit_patch_id (git show|git patch-id --stable, byte pipeline).
  - ticket_commits (log --grep --no-merges --regexp-ignore-case, dedupe by patch-id,
    clean_subject resolves merge-wrapper → real fix line).
  - target_patch_ids map for present/missing.
  - classify(): LIQUIBASE (master.xml/app-changelog.xml//liquibase//changelog) + BINARY
    (.docx/.rtf/.xlsx/.pdf/.jar/.zip/.png/.jpg/.class).
  - staleness_warning (local ref vs origin/<ref> rev-list count).
  - run_audit → ReleaseAuditResult with per-ticket verdict (ready/partial/
    already_done/not_found) + risk + overall gate (go/review/no_go) + gate_reason +
    counts. list_branches().
- Commands: gitlab_release_audit(repoPath,source,target,tickets), 
  gitlab_list_repo_branches(repoPath) — both spawn_blocking, registered in lib.rs.
- UI `ReleaseAudit.tsx` (GitlabScreen "Release Audit" tab): source/target branch
  selects (from linked clone) + tickets input + Run. Report = big GO/REVIEW/NO-GO
  banner + per-ticket status board (Card grid, verdict tag + risk badges) + drill-
  down Collapse (per-commit PRESENT/MISSING + flagged files). Uses active project's
  local_repo.
- Standalone proof script: `context-system/ai-dev-hub/tools/release_audit.py`
  (validated on real my-backend).

## 16.2 PROVEN on real data (my-backend, uat→prod, 7 tickets)
- source=release/pfmfvf/uat, target=release/pfmfvf/prod.
- 33828(2), 28370(13, heavy LIQUIBASE+BINARY), 33238(1), 34051(1), 34086(1) →
  present on uat, MISSING on prod. 33997 + 33243 → NOT FOUND (real catch).
- Patch-id present/missing is the core value GitLab can't do (cherry-pick gives new
  SHA; GitLab is SHA-based). Local uat was 7 days behind origin → staleness warning.

## 16.3 Why this beats GitLab (positioning — confirmed with user)
User's real pain: as a LEAD verifying others' work, they open MANY GitLab windows +
eyeball + diff branches. Release Audit collapses that into ONE go/no-go verdict,
correct across cherry-picks (patch-id), whole ticket list at once, with Liquibase/
binary risk flags. It is a GATEKEEPER/verification tool, not a cherry-pick automator.
Root-cause advice (merge-based promotion, includeAll) is documented but the team
won't fully adopt — so the tool must safely handle the symptom + nudge.

## 16.4 NEXT (not yet built) — likely priorities
1. From a NO-GO/missing result → generate a **cherry-pick PLAN** (ordered commits to
   pick, per ticket) — read-only suggestion first (commands to run), not auto-exec.
2. **Liquibase ordered-include placement** (docs §15): parse app-changelog.xml/master.xml
   as ordered <include> list, compute correct insertion, detect dup/misorder — the
   deep planner. This is the highest-value hard part.
3. Fetch button to clear staleness; export/copy the audit report.
4. Binary-template conflict handling (take-theirs, since can't 3-way merge).
5. (Lower) G2 review: approve/comment/pipeline on MRs.
6. Possibly retire/simplify the generic Compare matrix (user found it clunky) in
   favor of the audit-centric flow.

## 16.5 Build/run reminders
- Frontend build: `npm run build` (from ai-dev-hub). Rust: 
  `cmd /c "scripts\with-msvc.bat cargo build --manifest-path src-tauri\Cargo.toml"`.
- Dev app: `cmd /c "scripts\with-msvc.bat npm run tauri:dev"` (MSVC env required).
- Vite ignores src-tauri; changing Rust/capabilities restarts app (engine stops →
  needs Start again). antd MCP available (mcp_antd_*) for v6 API/tokens.
- All GitLab audit git ops are read-only; verified repo untouched via reflog.
