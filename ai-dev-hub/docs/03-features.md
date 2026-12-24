# AI Dev Hub — Feature Specifications

Each feature: behavior, UI, edge cases. Backed by the interfaces in
`04-integration.md`.

---

## F1. Engine control (start / stop / restart)

**What:** Control the hub-owned `cc_serve` engine that powers the dashboard.

**Behavior:**
- **Start:** locate engine binary/venv → spawn `cc_serve` (stdio) → MCP `initialize`
  → healthy. Show PID + uptime.
- **Stop:** close stdin, wait, kill if needed. UI shows "Stopped".
- **Restart:** stop → start (used after changing engine settings/languages).
- **Health poll:** every ~10s call `list_repos`; if the child exited, mark stopped +
  offer Start. Auto-restart with backoff on crash (max 3), then surface error.

**UI:** `EngineControls.tsx` — status pill (Running/Stopped/Error), Start/Stop/Restart
buttons, uptime, engine path, "locate engine" link if not found.

**Edge cases:** engine binary not found → guided "install or locate engine" flow;
crash loop → stop retrying, show logs link.

> Honest scope note (Model A): this controls the **hub's** engine only. It does not
> stop a `cc_serve` an IDE spawned. The UI copy must say "Hub engine" to avoid
> implying it controls the IDE's server.

---

## F2. Repo management (list / add / refresh / remove / status)

**What:** The core dashboard — every repo the hub knows, with live status.

**Behavior:**
- **List:** `list_repos` → name, root, indexed?, file count.
- **Add (index):** user picks a folder → `index_repo(path, background=true)` → poll
  `index_status` for percent/ETA. Newly indexed repo auto-registers (engine persists
  registry; hub mirrors it).
- **Refresh:** `refresh_repo(repo, background=true)` → poll progress. Also offered
  automatically by auto-sync (F4).
- **Remove:** `remove_repo(repo)` (default deletes the on-disk index to reclaim
  space; `keep_index` option to only unregister). Confirm dialog; report freed space.
- **Status:** `repo_status(repo)` → indexed vs current branch/commit (root +
  submodules), stale flag, embedding %, file count.

**UI:** `RepoList.tsx` + `RepoStatusCard.tsx`:
- per repo: name, branch badge, submodule badges, "stale" indicator, embedding %,
  Refresh / Remove / Compare actions.
- `ProgressBar.tsx` shows `phase percent (done/total) ~ETA` from `index_status`.

**Edge cases:** index missing → "Not indexed" + Index button; empty index → hint;
engine down → disable actions with a message.

---

## F3. Git branch & submodule watching

**What:** Detect when a repo's checked-out branch/commit changes (root or any
submodule), so the hub can react (F4) and show stale status (F2).

**Behavior:**
- Watch each registered repo's `.git/HEAD`, packed-refs, and — via `.gitmodules` —
  each submodule's `HEAD` (submodule `.git` is a file → resolve to
  `.git/modules/<name>/HEAD`).
- **Debounce** rapid changes (e.g. a checkout touches several files) — coalesce to one
  event per ~1s per repo.
- On change: recompute git state (branch/commit + submodules), compare to the indexed
  state (via `repo_status`), update the repo's stale flag, and (if auto-sync on) fire
  F4.

**UI:** stale badge on the repo card; a subtle "branch changed: dev → uat" note.

**Edge cases:** rebases/detached HEAD (report commit, mark detached); submodule
add/remove between indexings; non-git repos (watching disabled).

---

## F4. Auto-sync toggle

**What:** When a watched repo changes branch/commit, automatically refresh its index.

**Behavior:**
- **Two toggles:** a **global** auto-sync switch and a **per-repo** override. Effective
  = global AND per-repo (per-repo can opt out; default on when global on).
- On a detected change with auto-sync effective-ON: call `refresh_repo(repo,
  background=true)`, show progress, clear stale on completion.
- With auto-sync OFF: do **not** refresh; mark the repo stale and show a Refresh
  button + the `repo_status` hint (e.g. "Submodule backend moved main→dev").
- **Debounce/queue:** if a change arrives while a refresh is running for that repo,
  queue one follow-up (don't stack many).

**UI:** `AutoSyncToggle.tsx` — global switch in the header; per-repo switch on each
card; a small activity log ("auto-synced backend 12:04, 3 files").

**Edge cases:** very frequent branch hopping → coalesce; refresh error → surface,
leave stale flag on so the user can retry; a repo being removed mid-sync → cancel.

---

## F5. MCP config generator (copy-paste)

**What:** Generate ready-to-paste MCP client config for each IDE, for **both** the
code-context MCP and the GitLab MCP. The hub does **not** write into IDE files — the
user copies the snippet. (Rationale: IDE config locations/merge rules vary and are
owned by the user; generating avoids clobbering their existing config.)

**Inputs:** target IDE (Claude Code / Kiro / Qoder / VS Code), engine command +
args (repo path(s)), and optional GitLab MCP details.

**Behavior:** produce a syntactically valid snippet + a note on where to paste it.
On Windows, paths are `\\`-escaped in JSON.

### code-context MCP snippet (shared shape)

```jsonc
{
  "mcpServers": {
    "code-context": {
      "command": "<abs path to cc_serve(.exe)>",
      "args": ["--repo", "<abs repo path>"],   // repeat --repo for multi-repo, or omit to auto-attach
      "disabled": false
    }
  }
}
```

### Per-IDE placement notes the generator shows

| IDE | Config location the generator tells the user to paste into |
|-----|------------------------------------------------------------|
| **Kiro** | Workspace: `<workspace>/.kiro/settings/mcp.json` · User: `~/.kiro/settings/mcp.json` |
| **Claude Code** | `claude_desktop_config.json` (per Claude Code's docs location) — same `mcpServers` shape |
| **Qoder** | Qoder's MCP settings file — same `mcpServers` shape |
| **VS Code** | VS Code MCP config (e.g. `.vscode/mcp.json` or user settings, per the MCP extension) — same shape |

> All four use the same `mcpServers` map shape; only the file location/UI differs. The
> generator emits the JSON plus a short "paste here" instruction per IDE. Keep a small
> per-IDE table in `configtpl.rs`; if an IDE uses a wrapper key (e.g. VS Code's
> `"servers"` vs `"mcpServers"`), template that variant.

### GitLab MCP snippet

```jsonc
{
  "mcpServers": {
    "gitlab": {
      "command": "<gitlab mcp launch cmd>",
      "args": ["<...>"],
      "env": { "GITLAB_TOKEN": "<user pastes their token>", "GITLAB_URL": "https://gitlab.example.com" },
      "disabled": false
    }
  }
}
```

The generator inserts placeholders for the token/URL and warns the user to keep the
token secret (never stored by the hub unless the user explicitly opts to save it in
hub settings — see `05-data-model.md` on secret handling).

**UI:** `ConfigGenerator.tsx` — IDE dropdown, repo multi-select, "include GitLab MCP"
checkbox, generated snippet in a code block with **Copy** button + placement note.

**Edge cases:** multiple repos → multiple `--repo` args (or advise omitting to
auto-attach); spaces in paths → proper JSON escaping; token field left as placeholder
by default.

---

## F6. Branch compare view

**What:** Diff two branches/tags (e.g. `uat` vs `sit`) with file + symbol changes.

**Behavior:** user picks repo + ref_a (base) + ref_b → `compare_refs(ref_a, ref_b,
repo)` → render:
- **Summary:** files changed, added/modified/deleted, insertions/deletions.
- **Files:** list with status + line counts; click → `read_range` to view.
- **Symbols:** per file, which functions/classes/methods were added/removed/modified.

**UI:** `CompareView.tsx` — two ref pickers (populated from local branches), summary
cards, a files table, and an expandable symbol-changes section per file.

**Edge cases:** ref not fetched → show engine's "fetch first" error + a "Run git
fetch" button (explicit); huge diffs → paginate/limit symbol diff (engine already
caps); submodule → point compare at the submodule path.

---

## F7. Settings

**What:** Configure engine location, defaults, and preferences.

**Includes:** engine path (auto-detected or user-set), default languages, embedder
device (cpu/cuda), auto-sync default, watch debounce, whether to remember a GitLab
token (opt-in), log level.

**UI:** a Settings panel; changes that affect the engine offer a Restart.

---

## Cross-cutting UX rules

- **Every stale/failed state shows a next action.** No dead ends.
- **Progress is always visible** for long ops (index/refresh) via percent + ETA.
- **Nothing writes to user code or IDE config** without explicit user action.
- **Secrets** (GitLab token) are never logged and only persisted if the user opts in.
