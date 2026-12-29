//! Tauri commands exposed to the UI. Thin layer over configtpl + store.
//! Engine control / repo status commands are stubbed here and implemented in later
//! milestones (see docs/06-roadmap.md M1+).

use serde_json::{json, Value};
use tauri::State;

use crate::configtpl::{
    self, CodeContextOpts, EngineLaunchOpts, GeneratedConfig, GitlabOpts, Ide,
};
use crate::engine::EngineStatus;
use crate::state::AppState;
use crate::store::{self, Settings};

/// Generate an MCP config snippet for the given IDE.
#[tauri::command]
pub fn generate_config(
    ide: String,
    cc_serve_path: String,
    repos: Vec<String>,
    include_code_context: Option<bool>,
    include_rhel: Option<bool>,
    include_db: Option<bool>,
    include_win: Option<bool>,
    include_memory: Option<bool>,
    include_logreader: Option<bool>,
    include_gitlab: bool,
    gitlab_command: Option<String>,
    gitlab_url: Option<String>,
) -> Result<GeneratedConfig, String> {
    let ide = match ide.to_lowercase().as_str() {
        "kiro" => Ide::Kiro,
        "claudecode" | "claude" | "claude-code" => Ide::ClaudeCode,
        "qoder" => Ide::Qoder,
        "vscode" | "vs-code" | "vs_code" => Ide::VsCode,
        other => return Err(format!("unknown IDE: {other}")),
    };

    let settings = store::load_settings();

    // Code-context defaults ON for backward compatibility (the previous command
    // always emitted it).
    let cc = if include_code_context.unwrap_or(true) {
        Some(CodeContextOpts { cc_serve_path, repos })
    } else {
        None
    };

    // RHEL / DB resolve their launch the SAME way the supervisors do: bundled
    // frozen exe (arg-free) first, else a python interpreter with `-m <module>`.
    let rhel = if include_rhel.unwrap_or(false) {
        Some(resolve_engine_launch(
            crate::engine::locate_rhel::resolve_rhel_launch(
                settings.rhel.python_path.as_deref(),
                settings.rhel.project_dir.as_deref(),
            ),
            settings.rhel.module.as_deref().unwrap_or("rhel_mcp.server"),
        )?)
    } else {
        None
    };

    let db = if include_db.unwrap_or(false) {
        Some(resolve_engine_launch(
            crate::engine::locate_db::resolve_db_launch(
                settings.db.python_path.as_deref(),
                settings.db.project_dir.as_deref(),
            ),
            settings.db.module.as_deref().unwrap_or("db_connector.server"),
        )?)
    } else {
        None
    };

    let win = if include_win.unwrap_or(false) {
        Some(resolve_engine_launch(
            crate::engine::locate_win::resolve_win_launch(
                settings.win.python_path.as_deref(),
                settings.win.project_dir.as_deref(),
            ),
            settings
                .win
                .module
                .as_deref()
                .unwrap_or("winserver_connector.server"),
        )?)
    } else {
        None
    };

    let memory = if include_memory.unwrap_or(false) {
        Some(resolve_engine_launch(
            crate::engine::locate_memory::resolve_memory_launch(
                settings.memory.python_path.as_deref(),
                settings.memory.project_dir.as_deref(),
            ),
            settings
                .memory
                .module
                .as_deref()
                .unwrap_or("mcp_memory.server"),
        )?)
    } else {
        None
    };

    let logreader = if include_logreader.unwrap_or(false) {
        Some(resolve_engine_launch(
            crate::engine::locate_logreader::resolve_logreader_launch(
                settings.logreader.python_path.as_deref(),
                settings.logreader.project_dir.as_deref(),
            ),
            settings
                .logreader
                .module
                .as_deref()
                .unwrap_or("mcp_log_reader.server"),
        )?)
    } else {
        None
    };

    let gitlab = if include_gitlab {
        Some(GitlabOpts {
            command: gitlab_command.unwrap_or_else(|| "<gitlab-mcp-command>".into()),
            args: vec![],
            url: gitlab_url.unwrap_or_else(|| "https://gitlab.example.com".into()),
            token: None, // placeholder; user pastes their own
        })
    } else {
        None
    };

    Ok(configtpl::generate(
        ide,
        cc.as_ref(),
        rhel.as_ref(),
        db.as_ref(),
        win.as_ref(),
        memory.as_ref(),
        logreader.as_ref(),
        gitlab.as_ref(),
    ))
}

/// Turn a resolver result `(exe, is_frozen)` into launch options: a frozen exe
/// launches arg-free; a python interpreter launches with `-m <module>`.
fn resolve_engine_launch(
    resolved: Option<(std::path::PathBuf, bool)>,
    module: &str,
) -> Result<EngineLaunchOpts, String> {
    let (exe, is_frozen) = resolved.ok_or_else(|| {
        "could not resolve the engine location — set its path/project dir in \
         Settings, or make python available on PATH."
            .to_string()
    })?;
    let command = exe.to_string_lossy().to_string();
    let args = if is_frozen {
        vec![]
    } else {
        vec!["-m".to_string(), module.to_string()]
    };
    Ok(EngineLaunchOpts { command, args })
}

/// Resolve the cc_serve engine path the same way the supervisor does
/// (explicit setting -> PATH -> sibling venv guess). Returns the absolute path
/// as a string, or an empty string if it can't be found. The UI uses this to
/// auto-fill the MCP config so users don't have to type the path themselves.
#[tauri::command]
pub fn resolve_engine_path() -> String {
    let settings = store::load_settings();
    crate::engine::locate::resolve_cc_serve(settings.engine.cc_serve_path.as_deref())
        .map(|p| p.to_string_lossy().to_string())
        .unwrap_or_default()
}

/// Load persisted hub settings.
#[tauri::command]
pub fn get_settings() -> Settings {
    store::load_settings()
}

/// Save hub settings.
#[tauri::command]
pub fn set_settings(settings: Settings) -> Result<(), String> {
    store::save_settings(&settings)
}

// ---------------------------------------------------------------------------
// GitLab module (G0): auth + connection
// ---------------------------------------------------------------------------

use crate::gitlab::api::client::{
    GitlabBranch, GitlabClient, GitlabCommit, GitlabCompareResult, GitlabMergeRequest,
    GitlabMrChanges, GitlabProject, GitlabUser,
};
use crate::gitlab::auth;

/// Build a GitlabClient from the persisted base URL + resolved token, or a clear
/// error the UI can show. Shared by all GitLab data commands.
fn gitlab_client() -> Result<GitlabClient, String> {
    let settings = store::load_settings();
    let url = settings
        .gitlab
        .base_url
        .ok_or_else(|| "No GitLab base URL set. Configure it on the GitLab screen.".to_string())?;
    let (token, _src) = auth::resolve_token();
    let token = token.ok_or_else(|| {
        "No GitLab token available. Add a personal access token on the GitLab screen.".to_string()
    })?;
    GitlabClient::new(&url, &token).map_err(|e| e.to_string())
}

/// GitLab settings for the UI: base URL + whether a token is available (and from
/// where). The token itself is NEVER returned to the UI.
#[derive(serde::Serialize)]
pub struct GitlabSettingsView {
    pub base_url: Option<String>,
    pub has_token: bool,
    pub token_source: String,
}

/// Load GitLab settings (base URL from settings.json; token presence from keychain
/// / env / mcp auto-detect).
#[tauri::command]
pub fn gitlab_get_settings() -> GitlabSettingsView {
    let settings = store::load_settings();
    let (tok, source) = auth::resolve_token();
    GitlabSettingsView {
        base_url: settings.gitlab.base_url,
        has_token: tok.is_some(),
        token_source: source.as_str().to_string(),
    }
}

/// Persist the GitLab base URL (non-secret) to settings.json.
#[tauri::command]
pub fn gitlab_set_base_url(base_url: Option<String>) -> Result<(), String> {
    let mut settings = store::load_settings();
    settings.gitlab.base_url = base_url.filter(|s| !s.trim().is_empty());
    store::save_settings(&settings)
}

/// Save a personal access token to the OS keychain. Never persisted in settings.json.
#[tauri::command]
pub fn gitlab_set_token(token: String) -> Result<(), String> {
    if token.trim().is_empty() {
        return Err("token is empty".into());
    }
    auth::save_token(token.trim())
}

/// Remove the module token from the keychain.
#[tauri::command]
pub fn gitlab_clear_token() -> Result<(), String> {
    auth::clear_token()
}

/// The authenticated user, returned by a successful connection test.
#[derive(serde::Serialize)]
pub struct GitlabConnection {
    pub username: String,
    pub name: String,
    pub token_source: String,
}

/// Test the GitLab connection: resolve the token, call `GET /user`, return the
/// authenticated username. `base_url` (optional) lets the UI test a value before
/// saving; falls back to the persisted base URL.
#[tauri::command]
pub async fn gitlab_test_connection(base_url: Option<String>) -> Result<GitlabConnection, String> {
    let settings = store::load_settings();
    let url = base_url
        .filter(|s| !s.trim().is_empty())
        .or(settings.gitlab.base_url)
        .ok_or_else(|| "No GitLab base URL set.".to_string())?;

    let (token, source) = auth::resolve_token();
    let token = token.ok_or_else(|| {
        "No token available. Enter a personal access token in GitLab settings.".to_string()
    })?;

    let client = GitlabClient::new(&url, &token).map_err(|e| e.to_string())?;
    let user: GitlabUser = client.current_user().await.map_err(|e| e.to_string())?;
    Ok(GitlabConnection {
        username: user.username,
        name: user.name,
        token_source: source.as_str().to_string(),
    })
}

// ---------------------------------------------------------------------------
// GitLab G1: MR browsing (read-only)
// ---------------------------------------------------------------------------

/// List projects the user is a member of (optionally filtered by search text).
#[tauri::command]
pub async fn gitlab_list_projects(search: Option<String>) -> Result<Vec<GitlabProject>, String> {
    let client = gitlab_client()?;
    client
        .list_projects(search.as_deref())
        .await
        .map_err(|e| e.to_string())
}

/// List merge requests for a project (state: opened | closed | merged | all).
#[tauri::command]
pub async fn gitlab_list_mrs(
    project_id: u64,
    state: Option<String>,
) -> Result<Vec<GitlabMergeRequest>, String> {
    let client = gitlab_client()?;
    client
        .list_merge_requests(project_id, state.as_deref().unwrap_or("opened"))
        .await
        .map_err(|e| e.to_string())
}

/// Get a single merge request by its per-project internal id (iid).
#[tauri::command]
pub async fn gitlab_get_mr(project_id: u64, iid: u64) -> Result<GitlabMergeRequest, String> {
    let client = gitlab_client()?;
    client
        .get_merge_request(project_id, iid)
        .await
        .map_err(|e| e.to_string())
}

/// Get an MR's changes (metadata + per-file unified diffs).
#[tauri::command]
pub async fn gitlab_get_mr_diffs(project_id: u64, iid: u64) -> Result<GitlabMrChanges, String> {
    let client = gitlab_client()?;
    client
        .get_merge_request_changes(project_id, iid)
        .await
        .map_err(|e| e.to_string())
}

// ---- branches / commits / compare (Compare workbench Layer 1) ----

/// List branches for a project (optional search filter).
#[tauri::command]
pub async fn gitlab_list_branches(
    project_id: u64,
    search: Option<String>,
) -> Result<Vec<GitlabBranch>, String> {
    let client = gitlab_client()?;
    client
        .list_branches(project_id, search.as_deref())
        .await
        .map_err(|e| e.to_string())
}

/// List commits on a ref (branch/tag/sha).
#[tauri::command]
pub async fn gitlab_list_commits(
    project_id: u64,
    ref_name: String,
    per_page: Option<u32>,
) -> Result<Vec<GitlabCommit>, String> {
    let client = gitlab_client()?;
    client
        .list_commits(project_id, &ref_name, per_page.unwrap_or(50))
        .await
        .map_err(|e| e.to_string())
}

/// Compare two refs (from -> to): commits in `to` not in `from` + file diffs.
#[tauri::command]
pub async fn gitlab_compare_refs(
    project_id: u64,
    from: String,
    to: String,
) -> Result<GitlabCompareResult, String> {
    let client = gitlab_client()?;
    client
        .compare_refs(project_id, &from, &to)
        .await
        .map_err(|e| e.to_string())
}

// ---- active project (persisted, shared across GitLab views) ----

/// Get the persisted active GitLab project (or null if none selected).
#[tauri::command]
pub fn gitlab_get_active_project() -> Option<store::ActiveProject> {
    store::load_settings().gitlab.active_project
}

/// Persist the active GitLab project. Pass null to clear it.
#[tauri::command]
pub fn gitlab_set_active_project(project: Option<store::ActiveProject>) -> Result<(), String> {
    let mut settings = store::load_settings();
    settings.gitlab.active_project = project;
    store::save_settings(&settings)
}

// ---- Release Audit (read-only lead's gatekeeper) ----

/// Run a read-only release audit on a local clone: for each ticket, report which
/// commits are present/missing on `target` vs `source`, not-found tickets, and
/// Liquibase/binary risk flags. Never mutates the repo.
#[tauri::command]
pub async fn gitlab_release_audit(
    repo_path: String,
    source: String,
    target: String,
    tickets: Vec<String>,
) -> Result<crate::gitlab::audit::ReleaseAuditResult, String> {
    // run on a blocking thread — git subprocesses are synchronous & can be slow.
    tokio::task::spawn_blocking(move || {
        crate::gitlab::audit::run_audit(&repo_path, &source, &target, &tickets)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// List branches (local + remote) of a local clone, for source/target pickers.
#[tauri::command]
pub async fn gitlab_list_repo_branches(repo_path: String) -> Result<Vec<String>, String> {
    tokio::task::spawn_blocking(move || Ok(crate::gitlab::audit::list_branches(&repo_path)))
        .await
        .map_err(|e| e.to_string())?
}

/// Try to auto-match a GitLab project to a local repo checkout by comparing the
/// project's path (group/proj) against each candidate repo's `origin` remote URL.
/// `candidates` are absolute local repo paths (from the engine registry / hub).
/// Returns the first matching local path, or null.
#[tauri::command]
pub fn gitlab_match_local_repo(
    project_path: String,
    candidates: Vec<String>,
) -> Option<String> {
    let want = normalize_repo_key(&project_path);
    for c in candidates {
        if let Some(remote) = git_origin_url(&c) {
            if normalize_repo_key(&remote) == want {
                return Some(c);
            }
        }
    }
    None
}

/// Read `origin` remote URL for a local repo via system git (hidden window).
fn git_origin_url(repo: &str) -> Option<String> {
    use std::process::Command;
    let mut cmd = Command::new("git");
    cmd.args(["-C", repo, "remote", "get-url", "origin"]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt as _;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let out = cmd.output().ok()?;
    if !out.status.success() {
        return None;
    }
    let url = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if url.is_empty() {
        None
    } else {
        Some(url)
    }
}

/// Normalize a git remote URL or a GitLab project path to a comparable key:
/// lowercased "group/subgroup/project" with host, scheme, .git, and leading
/// slashes stripped. Handles both `git@host:group/proj.git` and
/// `https://host/group/proj.git` and a bare `group/proj`.
fn normalize_repo_key(s: &str) -> String {
    let mut v = s.trim().to_lowercase();
    // strip scheme
    if let Some(idx) = v.find("://") {
        v = v[idx + 3..].to_string();
    }
    // strip user@ (ssh)
    if let Some(idx) = v.find('@') {
        v = v[idx + 1..].to_string();
    }
    // ssh form host:group/proj -> drop host before ':'
    if let Some(idx) = v.find(':') {
        // only treat as host separator if there's no '/' before the ':'
        if !v[..idx].contains('/') {
            v = v[idx + 1..].to_string();
        }
    }
    // https form host/group/proj -> drop the leading host segment
    else if let Some(idx) = v.find('/') {
        // if it looks like a host (contains a dot) drop it
        if v[..idx].contains('.') {
            v = v[idx + 1..].to_string();
        }
    }
    v = v.trim_matches('/').to_string();
    if let Some(stripped) = v.strip_suffix(".git") {
        v = stripped.to_string();
    }
    v
}

// ---------------------------------------------------------------------------
// Engine control (M1)
// ---------------------------------------------------------------------------

fn engine_settings(state: &Settings) -> (Option<String>, Vec<String>) {
    let path = state.engine.cc_serve_path.clone();
    // repos: empty for now -> engine auto-attaches its persisted registry.
    (path, Vec::new())
}

#[tauri::command]
pub async fn engine_status(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let sup = state.supervisor.lock().await;
    Ok(sup.status())
}

#[tauri::command]
pub async fn engine_start(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (path, repos) = engine_settings(&settings);
    let mut sup = state.supervisor.lock().await;
    sup.start(path.as_deref(), &repos).await
}

#[tauri::command]
pub async fn engine_stop(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let mut sup = state.supervisor.lock().await;
    Ok(sup.stop().await)
}

#[tauri::command]
pub async fn engine_restart(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (path, repos) = engine_settings(&settings);
    let mut sup = state.supervisor.lock().await;
    sup.restart(path.as_deref(), &repos).await
}

// ---------------------------------------------------------------------------
// Repo queries (M1) — passthrough to engine MCP tools
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn list_repos(state: State<'_, AppState>) -> Result<Value, String> {
    let sup = state.supervisor.lock().await;
    if !sup.is_running() {
        return Err("engine not running".into());
    }
    sup.call_tool("list_repos", json!({})).await
}

#[tauri::command]
pub async fn repo_status(
    state: State<'_, AppState>,
    repo: Option<String>,
) -> Result<Value, String> {
    let sup = state.supervisor.lock().await;
    if !sup.is_running() {
        return Err("engine not running".into());
    }
    let args = match repo {
        Some(r) => json!({ "repo": r }),
        None => json!({}),
    };
    sup.call_tool("repo_status", args).await
}

// ---------------------------------------------------------------------------
// Indexing actions (M2) — passthrough to engine MCP tools
// ---------------------------------------------------------------------------

async fn require_engine(state: &State<'_, AppState>) -> Result<(), String> {
    let sup = state.supervisor.lock().await;
    if sup.is_running() {
        Ok(())
    } else {
        Err("engine not running".into())
    }
}

#[tauri::command]
pub async fn index_repo(
    state: State<'_, AppState>,
    path: String,
    background: Option<bool>,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    sup.call_tool(
        "index_repo",
        json!({ "path": path, "background": background.unwrap_or(true) }),
    )
    .await
}

#[tauri::command]
pub async fn refresh_repo(
    state: State<'_, AppState>,
    repo: String,
    background: Option<bool>,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    sup.call_tool(
        "refresh_repo",
        json!({ "repo": repo, "background": background.unwrap_or(true) }),
    )
    .await
}

#[tauri::command]
pub async fn remove_repo(
    state: State<'_, AppState>,
    repo: String,
    keep_index: Option<bool>,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    sup.call_tool(
        "remove_repo",
        json!({ "repo": repo, "keep_index": keep_index.unwrap_or(false) }),
    )
    .await
}

#[tauri::command]
pub async fn ingest_docs(
    state: State<'_, AppState>,
    source_path: String,
    repo_name: Option<String>,
    target_dir: Option<String>,
    background: Option<bool>,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    sup.call_tool(
        "ingest_docs",
        json!({
            "source_path": source_path,
            "repo_name": repo_name,
            "target_dir": target_dir,
            "background": background.unwrap_or(false),
        }),
    )
    .await
}

#[tauri::command]
pub async fn entity_graph(
    state: State<'_, AppState>,
    entity: String,
    repo: Option<String>,
    max_hops: Option<i32>,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    sup.call_tool(
        "entity_graph",
        json!({
            "entity": entity,
            "repo": repo,
            "max_hops": max_hops.unwrap_or(2),
        }),
    )
    .await
}

#[tauri::command]
pub async fn index_status(
    state: State<'_, AppState>,
    job_id: Option<String>,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    let args = match job_id {
        Some(id) => json!({ "job_id": id }),
        None => json!({}),
    };
    sup.call_tool("index_status", args).await
}

#[tauri::command]
pub async fn discover_repos(
    state: State<'_, AppState>,
    workspace_path: String,
) -> Result<Value, String> {
    require_engine(&state).await?;
    let sup = state.supervisor.lock().await;
    sup.call_tool("discover_repos", json!({ "workspace_path": workspace_path }))
        .await
}

// ---------------------------------------------------------------------------
// RHEL managed engine (FEAT-001) — a second, FULLY INDEPENDENT engine.
//
// Every command below locks ONLY `state.rhel_supervisor`. None of them touch
// `state.supervisor` (the code-context engine), so the two engines can be
// enabled independently or together.
// ---------------------------------------------------------------------------

/// Resolve the (exe, args, env) needed to launch the RHEL MCP server.
///
/// Bundled-first: when the frozen `rhel_mcp_server.exe` is present (the normal
/// installed-build path) it is self-contained — NOT python — so it is launched
/// with EMPTY args and only `PYTHONUNBUFFERED=1`. Otherwise we fall back to a
/// resolved python interpreter launched as `python -m <module>` (dev path),
/// also with `PYTHONUNBUFFERED=1`.
fn rhel_launch(
    settings: &Settings,
) -> Result<(std::path::PathBuf, Vec<String>, Vec<(String, String)>), String> {
    let (exe, is_frozen) = crate::engine::locate_rhel::resolve_rhel_launch(
        settings.rhel.python_path.as_deref(),
        settings.rhel.project_dir.as_deref(),
    )
    .ok_or_else(|| {
        "RHEL MCP server not found. The bundled server is missing and no python \
         interpreter resolved. Set the RHEL-MCP project directory (or a python \
         path) in Settings, or make `python` available on PATH."
            .to_string()
    })?;
    let env = vec![("PYTHONUNBUFFERED".into(), "1".into())];
    let args = if is_frozen {
        // Frozen self-contained server: no module args.
        Vec::new()
    } else {
        // Python interpreter: run the module.
        let module = settings
            .rhel
            .module
            .clone()
            .unwrap_or_else(|| "rhel_mcp.server".into());
        vec!["-m".into(), module]
    };
    Ok((exe, args, env))
}

#[tauri::command]
pub async fn rhel_status(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let sup = state.rhel_supervisor.lock().await;
    Ok(sup.status())
}

#[tauri::command]
pub async fn rhel_start(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = rhel_launch(&settings)?;
    let mut sup = state.rhel_supervisor.lock().await;
    sup.start_with(exe, args, env).await
}

#[tauri::command]
pub async fn rhel_stop(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    state.rhel_pty.close_for_alias(None).await;
    let mut sup = state.rhel_supervisor.lock().await;
    Ok(sup.stop().await)
}

#[tauri::command]
pub async fn rhel_restart(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    state.rhel_pty.close_for_alias(None).await;
    let settings = store::load_settings();
    let (exe, args, env) = rhel_launch(&settings)?;
    let mut sup = state.rhel_supervisor.lock().await;
    sup.stop().await;
    sup.start_with(exe, args, env).await
}

// ---- RHEL passthrough tool commands (lock rhel_supervisor only) ----

/// Lock the RHEL supervisor and ensure the RHEL engine is running.
async fn require_rhel_engine<'a>(
    state: &'a State<'_, AppState>,
) -> Result<tokio::sync::MutexGuard<'a, crate::engine::Supervisor>, String> {
    let sup = state.rhel_supervisor.lock().await;
    if sup.is_running() {
        Ok(sup)
    } else {
        Err("RHEL engine not running".into())
    }
}

#[tauri::command]
pub async fn rhel_list_hosts(state: State<'_, AppState>) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    sup.call_tool("rhel_list_hosts", json!({})).await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn rhel_test_connection(
    state: State<'_, AppState>,
    alias: Option<String>,
    host: Option<String>,
    username: Option<String>,
    password: Option<String>,
    port: Option<u64>,
    key_path: Option<String>,
) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = alias {
        args.insert("alias".into(), json!(v));
    }
    if let Some(v) = host {
        args.insert("host".into(), json!(v));
    }
    if let Some(v) = username {
        args.insert("username".into(), json!(v));
    }
    if let Some(v) = password {
        args.insert("password".into(), json!(v));
    }
    if let Some(v) = port {
        args.insert("port".into(), json!(v));
    }
    if let Some(v) = key_path {
        args.insert("key_path".into(), json!(v));
    }
    sup.call_tool("rhel_test_connection", Value::Object(args)).await
}

#[tauri::command]
pub async fn rhel_run_command(
    state: State<'_, AppState>,
    command: String,
    alias: Option<String>,
    timeout: Option<u64>,
) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("command".into(), json!(command));
    if let Some(v) = alias {
        args.insert("alias".into(), json!(v));
    }
    if let Some(v) = timeout {
        args.insert("timeout".into(), json!(v));
    }
    sup.call_tool("rhel_run_command", Value::Object(args)).await
}

#[tauri::command]
pub async fn rhel_get_system_info(
    state: State<'_, AppState>,
    alias: Option<String>,
) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    let args = match alias {
        Some(a) => json!({ "alias": a }),
        None => json!({}),
    };
    sup.call_tool("rhel_get_system_info", args).await
}

#[tauri::command]
pub async fn rhel_set_active_host(
    state: State<'_, AppState>,
    alias: String,
) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    sup.call_tool("rhel_set_active_host", json!({ "alias": alias }))
        .await
}

#[tauri::command]
pub async fn rhel_remove_credentials(
    state: State<'_, AppState>,
    alias: String,
) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    sup.call_tool("rhel_remove_credentials", json!({ "alias": alias }))
        .await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn rhel_save_credentials(
    state: State<'_, AppState>,
    host: Option<String>,
    username: Option<String>,
    alias: Option<String>,
    port: Option<u64>,
    password: Option<String>,
    key_path: Option<String>,
    key_data: Option<String>,
    set_active: Option<bool>,
    test_now: Option<bool>,
) -> Result<Value, String> {
    let sup = require_rhel_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = host {
        args.insert("host".into(), json!(v));
    }
    if let Some(v) = username {
        args.insert("username".into(), json!(v));
    }
    if let Some(v) = alias {
        args.insert("alias".into(), json!(v));
    }
    if let Some(v) = port {
        args.insert("port".into(), json!(v));
    }
    if let Some(v) = password {
        args.insert("password".into(), json!(v));
    }
    if let Some(v) = key_path {
        args.insert("key_path".into(), json!(v));
    }
    if let Some(v) = key_data {
        args.insert("key_data".into(), json!(v));
    }
    if let Some(v) = set_active {
        args.insert("set_active".into(), json!(v));
    }
    if let Some(v) = test_now {
        args.insert("test_now".into(), json!(v));
    }
    sup.call_tool("rhel_save_credentials", Value::Object(args)).await
}

#[tauri::command]
pub async fn rhel_disconnect(
    state: State<'_, AppState>,
    alias: Option<String>,
) -> Result<Value, String> {
    state.rhel_pty.close_for_alias(alias.as_deref()).await;
    let sup = require_rhel_engine(&state).await?;
    let args = match alias {
        Some(a) => json!({ "alias": a }),
        None => json!({}),
    };
    sup.call_tool("rhel_disconnect", args).await
}

// ---- Native interactive SSH PTY commands (MobaXterm-style terminal) ----

#[tauri::command]
pub async fn rhel_pty_open(
    app: tauri::AppHandle,
    state: State<'_, AppState>,
    alias: Option<String>,
    cols: u16,
    rows: u16,
) -> Result<String, String> {
    state.rhel_pty.open_session(app, alias, cols, rows).await
}

#[tauri::command]
pub async fn rhel_pty_write(
    state: State<'_, AppState>,
    session_id: String,
    data_b64: String,
) -> Result<(), String> {
    state.rhel_pty.write(&session_id, &data_b64).await
}

#[tauri::command]
pub async fn rhel_pty_resize(
    state: State<'_, AppState>,
    session_id: String,
    cols: u16,
    rows: u16,
) -> Result<(), String> {
    state.rhel_pty.resize(&session_id, cols, rows).await
}

#[tauri::command]
pub async fn rhel_pty_close(
    state: State<'_, AppState>,
    session_id: String,
) -> Result<(), String> {
    state.rhel_pty.close(&session_id).await
}

// ---- Remote file read/write for MobaXterm-style view & edit ----

#[tauri::command]
pub async fn rhel_read_file(
    alias: Option<String>,
    path: String,
    max_bytes: Option<u64>,
) -> Result<crate::rhel_pty::files::RemoteFileContent, String> {
    crate::rhel_pty::files::read_remote_file(alias, path, max_bytes).await
}

#[tauri::command]
pub async fn rhel_write_file(
    alias: Option<String>,
    path: String,
    content: String,
) -> Result<u64, String> {
    crate::rhel_pty::files::write_remote_file(alias, path, content).await
}

// ---------------------------------------------------------------------------
// DB (db-connector) managed engine (FEAT-003) — a FOURTH, FULLY INDEPENDENT
// engine.
//
// Every command below locks ONLY `state.db_supervisor`. None of them touch
// `state.supervisor` (code-context) or `state.rhel_supervisor` (RHEL), so the
// engines can be enabled independently or together.
// ---------------------------------------------------------------------------

/// Resolve the (exe, args, env) needed to launch the db-connector MCP server.
///
/// Bundled-first: when the frozen `db_connector_server.exe` is present (the
/// normal installed-build path) it is self-contained — NOT python — so it is
/// launched with EMPTY args and only `PYTHONUNBUFFERED=1`. Otherwise we fall
/// back to a resolved python interpreter launched as `python -m <module>` (dev
/// path), also with `PYTHONUNBUFFERED=1`.
fn db_launch(
    settings: &Settings,
) -> Result<(std::path::PathBuf, Vec<String>, Vec<(String, String)>), String> {
    let (exe, is_frozen) = crate::engine::locate_db::resolve_db_launch(
        settings.db.python_path.as_deref(),
        settings.db.project_dir.as_deref(),
    )
    .ok_or_else(|| {
        "db-connector MCP server not found. The bundled server is missing and no \
         python interpreter resolved. Set the db-connector project directory (or \
         a python path) in Settings, or make `python` available on PATH."
            .to_string()
    })?;
    let env = vec![("PYTHONUNBUFFERED".into(), "1".into())];
    let args = if is_frozen {
        // Frozen self-contained server: no module args.
        Vec::new()
    } else {
        // Python interpreter: run the module.
        let module = settings
            .db
            .module
            .clone()
            .unwrap_or_else(|| "db_connector.server".into());
        vec!["-m".into(), module]
    };
    Ok((exe, args, env))
}

#[tauri::command]
pub async fn db_status(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let sup = state.db_supervisor.lock().await;
    Ok(sup.status())
}

#[tauri::command]
pub async fn db_start(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = db_launch(&settings)?;
    let mut sup = state.db_supervisor.lock().await;
    sup.start_with(exe, args, env).await
}

#[tauri::command]
pub async fn db_stop(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let mut sup = state.db_supervisor.lock().await;
    Ok(sup.stop().await)
}

#[tauri::command]
pub async fn db_restart(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = db_launch(&settings)?;
    let mut sup = state.db_supervisor.lock().await;
    sup.stop().await;
    sup.start_with(exe, args, env).await
}

// ---- DB passthrough tool commands (lock db_supervisor only) ----

/// Lock the DB supervisor and ensure the DB engine is running.
async fn require_db_engine<'a>(
    state: &'a State<'_, AppState>,
) -> Result<tokio::sync::MutexGuard<'a, crate::engine::Supervisor>, String> {
    let sup = state.db_supervisor.lock().await;
    if sup.is_running() {
        Ok(sup)
    } else {
        Err("DB engine not running".into())
    }
}

#[tauri::command]
pub async fn db_list_connections(state: State<'_, AppState>) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    sup.call_tool("db_list_connections", json!({})).await
}

#[tauri::command]
pub async fn db_set_active_connection(
    state: State<'_, AppState>,
    name: String,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    sup.call_tool("db_set_active_connection", json!({ "name": name }))
        .await
}

#[tauri::command]
pub async fn db_remove_connection(
    state: State<'_, AppState>,
    name: String,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    sup.call_tool("db_remove_connection", json!({ "name": name }))
        .await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn db_test_connection(
    state: State<'_, AppState>,
    name: Option<String>,
    host: Option<String>,
    service_name: Option<String>,
    username: Option<String>,
    password: Option<String>,
    port: Option<u64>,
    db_type: Option<String>,
    connection_uri: Option<String>,
    auth_source: Option<String>,
    tls: Option<bool>,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = host {
        args.insert("host".into(), json!(v));
    }
    if let Some(v) = service_name {
        args.insert("service_name".into(), json!(v));
    }
    if let Some(v) = username {
        args.insert("username".into(), json!(v));
    }
    if let Some(v) = password {
        args.insert("password".into(), json!(v));
    }
    if let Some(v) = port {
        args.insert("port".into(), json!(v));
    }
    if let Some(v) = db_type {
        args.insert("db_type".into(), json!(v));
    }
    if let Some(v) = connection_uri {
        args.insert("connection_uri".into(), json!(v));
    }
    if let Some(v) = auth_source {
        args.insert("auth_source".into(), json!(v));
    }
    if let Some(v) = tls {
        args.insert("tls".into(), json!(v));
    }
    sup.call_tool("db_test_connection", Value::Object(args)).await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn db_save_connection(
    state: State<'_, AppState>,
    name: Option<String>,
    host: Option<String>,
    service_name: Option<String>,
    username: Option<String>,
    password: Option<String>,
    port: Option<u64>,
    set_active: Option<bool>,
    test_now: Option<bool>,
    db_type: Option<String>,
    connection_uri: Option<String>,
    auth_source: Option<String>,
    tls: Option<bool>,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = host {
        args.insert("host".into(), json!(v));
    }
    if let Some(v) = service_name {
        args.insert("service_name".into(), json!(v));
    }
    if let Some(v) = username {
        args.insert("username".into(), json!(v));
    }
    if let Some(v) = password {
        args.insert("password".into(), json!(v));
    }
    if let Some(v) = port {
        args.insert("port".into(), json!(v));
    }
    if let Some(v) = set_active {
        args.insert("set_active".into(), json!(v));
    }
    if let Some(v) = test_now {
        args.insert("test_now".into(), json!(v));
    }
    if let Some(v) = db_type {
        args.insert("db_type".into(), json!(v));
    }
    if let Some(v) = connection_uri {
        args.insert("connection_uri".into(), json!(v));
    }
    if let Some(v) = auth_source {
        args.insert("auth_source".into(), json!(v));
    }
    if let Some(v) = tls {
        args.insert("tls".into(), json!(v));
    }
    sup.call_tool("db_save_connection", Value::Object(args)).await
}

#[tauri::command]
pub async fn db_run_query(
    state: State<'_, AppState>,
    sql: String,
    name: Option<String>,
    limit: Option<u64>,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("sql".into(), json!(sql));
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = limit {
        args.insert("limit".into(), json!(v));
    }
    sup.call_tool("db_run_query", Value::Object(args)).await
}

#[tauri::command]
pub async fn db_list_tables(
    state: State<'_, AppState>,
    name: Option<String>,
    owner: Option<String>,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = owner {
        args.insert("owner".into(), json!(v));
    }
    sup.call_tool("db_list_tables", Value::Object(args)).await
}

#[tauri::command]
pub async fn db_describe_table(
    state: State<'_, AppState>,
    table: String,
    name: Option<String>,
    owner: Option<String>,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("table".into(), json!(table));
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = owner {
        args.insert("owner".into(), json!(v));
    }
    sup.call_tool("db_describe_table", Value::Object(args)).await
}

#[tauri::command]
pub async fn db_list_schemas(
    state: State<'_, AppState>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_db_engine(&state).await?;
    let args = match name {
        Some(n) => json!({ "name": n }),
        None => json!({}),
    };
    sup.call_tool("db_list_schemas", args).await
}

// ---------------------------------------------------------------------------
// Windows Server (winserver-connector) managed engine (FEAT-004) — a FIFTH,
// FULLY INDEPENDENT engine.
//
// Every command below locks ONLY `state.win_supervisor`. None of them touch
// `state.supervisor` (code-context), `state.rhel_supervisor` (RHEL), or
// `state.db_supervisor` (DB), so the engines can be enabled independently or
// together.
//
// Capability posture: FULL CONTROL. Inspection tools run freely; the mutating
// tools pass a `confirm` flag straight through to the Python server, which gates
// every state change behind `confirm=true` and returns a `requires_confirmation`
// payload otherwise. The UI surfaces the same confirm reminder before calling.
// ---------------------------------------------------------------------------

/// Resolve the (exe, args, env) needed to launch the winserver-connector MCP
/// server.
///
/// Bundled-first: when the frozen `winserver_connector_server.exe` is present
/// (the normal installed-build path) it is self-contained — NOT python — so it
/// is launched with EMPTY args and only `PYTHONUNBUFFERED=1`. Otherwise we fall
/// back to a resolved python interpreter launched as `python -m <module>` (dev
/// path), also with `PYTHONUNBUFFERED=1`.
fn win_launch(
    settings: &Settings,
) -> Result<(std::path::PathBuf, Vec<String>, Vec<(String, String)>), String> {
    let (exe, is_frozen) = crate::engine::locate_win::resolve_win_launch(
        settings.win.python_path.as_deref(),
        settings.win.project_dir.as_deref(),
    )
    .ok_or_else(|| {
        "winserver-connector MCP server not found. The bundled server is missing \
         and no python interpreter resolved. Set the winserver-connector project \
         directory (or a python path) in Settings, or make `python` available on \
         PATH."
            .to_string()
    })?;
    let env = vec![("PYTHONUNBUFFERED".into(), "1".into())];
    let args = if is_frozen {
        // Frozen self-contained server: no module args.
        Vec::new()
    } else {
        // Python interpreter: run the module.
        let module = settings
            .win
            .module
            .clone()
            .unwrap_or_else(|| "winserver_connector.server".into());
        vec!["-m".into(), module]
    };
    Ok((exe, args, env))
}

#[tauri::command]
pub async fn win_status(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let sup = state.win_supervisor.lock().await;
    Ok(sup.status())
}

#[tauri::command]
pub async fn win_start(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = win_launch(&settings)?;
    let mut sup = state.win_supervisor.lock().await;
    sup.start_with(exe, args, env).await
}

#[tauri::command]
pub async fn win_stop(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let mut sup = state.win_supervisor.lock().await;
    Ok(sup.stop().await)
}

#[tauri::command]
pub async fn win_restart(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = win_launch(&settings)?;
    let mut sup = state.win_supervisor.lock().await;
    sup.stop().await;
    sup.start_with(exe, args, env).await
}

// ---- Windows passthrough tool commands (lock win_supervisor only) ----

/// Lock the Windows supervisor and ensure the Windows engine is running.
async fn require_win_engine<'a>(
    state: &'a State<'_, AppState>,
) -> Result<tokio::sync::MutexGuard<'a, crate::engine::Supervisor>, String> {
    let sup = state.win_supervisor.lock().await;
    if sup.is_running() {
        Ok(sup)
    } else {
        Err("Windows engine not running".into())
    }
}

#[tauri::command]
pub async fn win_list_connections(state: State<'_, AppState>) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    sup.call_tool("win_list_connections", json!({})).await
}

#[tauri::command]
pub async fn win_set_active_connection(
    state: State<'_, AppState>,
    name: String,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    sup.call_tool("win_set_active_connection", json!({ "name": name }))
        .await
}

#[tauri::command]
pub async fn win_remove_connection(
    state: State<'_, AppState>,
    name: String,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    sup.call_tool("win_remove_connection", json!({ "name": name }))
        .await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn win_test_connection(
    state: State<'_, AppState>,
    name: Option<String>,
    host: Option<String>,
    username: Option<String>,
    password: Option<String>,
    port: Option<u64>,
    transport: Option<String>,
    use_https: Option<bool>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = host {
        args.insert("host".into(), json!(v));
    }
    if let Some(v) = username {
        args.insert("username".into(), json!(v));
    }
    if let Some(v) = password {
        args.insert("password".into(), json!(v));
    }
    if let Some(v) = port {
        args.insert("port".into(), json!(v));
    }
    if let Some(v) = transport {
        args.insert("transport".into(), json!(v));
    }
    if let Some(v) = use_https {
        args.insert("use_https".into(), json!(v));
    }
    sup.call_tool("win_test_connection", Value::Object(args)).await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn win_save_connection(
    state: State<'_, AppState>,
    name: Option<String>,
    host: Option<String>,
    username: Option<String>,
    password: Option<String>,
    port: Option<u64>,
    transport: Option<String>,
    use_https: Option<bool>,
    set_active: Option<bool>,
    test_now: Option<bool>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = host {
        args.insert("host".into(), json!(v));
    }
    if let Some(v) = username {
        args.insert("username".into(), json!(v));
    }
    if let Some(v) = password {
        args.insert("password".into(), json!(v));
    }
    if let Some(v) = port {
        args.insert("port".into(), json!(v));
    }
    if let Some(v) = transport {
        args.insert("transport".into(), json!(v));
    }
    if let Some(v) = use_https {
        args.insert("use_https".into(), json!(v));
    }
    if let Some(v) = set_active {
        args.insert("set_active".into(), json!(v));
    }
    if let Some(v) = test_now {
        args.insert("test_now".into(), json!(v));
    }
    sup.call_tool("win_save_connection", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_disconnect(
    state: State<'_, AppState>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let args = match name {
        Some(n) => json!({ "name": n }),
        None => json!({}),
    };
    sup.call_tool("win_disconnect", args).await
}

/// Launch native Windows Remote Desktop Connection (`mstsc.exe`) for a saved host.
/// Writes a minimal `.rdp` profile in the OS temp dir with host and optional username
/// only (never writes plaintext passwords; Windows prompts / uses Credential Manager).
#[tauri::command]
pub async fn win_open_rdp(
    host: String,
    username: Option<String>,
    port: Option<u16>,
) -> Result<(), String> {
    let host = host.trim();
    if host.is_empty()
        || !host
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_' | ':' | '[' | ']'))
    {
        return Err("Invalid host address for RDP.".into());
    }

    #[cfg(not(windows))]
    {
        let _ = (username, port);
        return Err("Native RDP launcher (mstsc.exe) is only available on Windows.".into());
    }

    #[cfg(windows)]
    {
        let addr = match port {
            Some(p) if p > 0 && p != 3389 => format!("{host}:{p}"),
            _ => host.to_string(),
        };

        let mut lines = vec![
            format!("full address:s:{addr}"),
            "prompt for credentials:i:1".to_string(),
            "enablecredsspsupport:i:1".to_string(),
            "authentication level:i:2".to_string(),
            "screen mode id:i:2".to_string(),
            "redirectclipboard:i:1".to_string(),
            "autoreconnection enabled:i:1".to_string(),
        ];

        if let Some(u) = username {
            let u = u.trim();
            if !u.is_empty() && !u.chars().any(|c| c == '\r' || c == '\n' || c == '\0') {
                lines.push(format!("username:s:{u}"));
            }
        }

        let safe_name: String = host
            .chars()
            .map(|c| if c.is_ascii_alphanumeric() || c == '.' || c == '-' { c } else { '_' })
            .collect();
        let rdp_path = std::env::temp_dir().join(format!("ai-dev-hub-{safe_name}.rdp"));
        let content = lines.join("\r\n") + "\r\n";
        std::fs::write(&rdp_path, content)
            .map_err(|e| format!("Failed to write temp RDP profile: {e}"))?;

        std::process::Command::new("mstsc.exe")
            .arg(&rdp_path)
            .spawn()
            .map_err(|e| format!("Failed to launch mstsc.exe: {e}"))?;

        Ok(())
    }
}

// ---- Windows inspection (read-only) ----

#[tauri::command]
pub async fn win_system_info(
    state: State<'_, AppState>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let args = match name {
        Some(n) => json!({ "name": n }),
        None => json!({}),
    };
    sup.call_tool("win_system_info", args).await
}

#[tauri::command]
pub async fn win_iis_sites(
    state: State<'_, AppState>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let args = match name {
        Some(n) => json!({ "name": n }),
        None => json!({}),
    };
    sup.call_tool("win_iis_sites", args).await
}

#[tauri::command]
pub async fn win_iis_site_status(
    state: State<'_, AppState>,
    site: String,
    name: Option<String>,
    probe_url: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("site".into(), json!(site));
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = probe_url {
        args.insert("probe_url".into(), json!(v));
    }
    sup.call_tool("win_iis_site_status", Value::Object(args)).await
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn win_event_log(
    state: State<'_, AppState>,
    log_name: Option<String>,
    level: Option<u64>,
    count: Option<u64>,
    since: Option<String>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = log_name {
        args.insert("log_name".into(), json!(v));
    }
    if let Some(v) = level {
        args.insert("level".into(), json!(v));
    }
    if let Some(v) = count {
        args.insert("count".into(), json!(v));
    }
    if let Some(v) = since {
        args.insert("since".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_event_log", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_service_status(
    state: State<'_, AppState>,
    service: Option<String>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    if let Some(v) = service {
        args.insert("service".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_service_status", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_read_log(
    state: State<'_, AppState>,
    path: String,
    tail: Option<u64>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("path".into(), json!(path));
    if let Some(v) = tail {
        args.insert("tail".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_read_log", Value::Object(args)).await
}

// ---- Windows state-changing tools (confirm passed straight through) ----

#[tauri::command]
pub async fn win_run_powershell(
    state: State<'_, AppState>,
    script: String,
    confirm: Option<bool>,
    name: Option<String>,
    timeout: Option<u64>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("script".into(), json!(script));
    if let Some(v) = confirm {
        args.insert("confirm".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    if let Some(v) = timeout {
        args.insert("timeout".into(), json!(v));
    }
    sup.call_tool("win_run_powershell", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_restart_service(
    state: State<'_, AppState>,
    service: String,
    confirm: Option<bool>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("service".into(), json!(service));
    if let Some(v) = confirm {
        args.insert("confirm".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_restart_service", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_set_service(
    state: State<'_, AppState>,
    service: String,
    action: Option<String>,
    confirm: Option<bool>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("service".into(), json!(service));
    if let Some(v) = action {
        args.insert("action".into(), json!(v));
    }
    if let Some(v) = confirm {
        args.insert("confirm".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_set_service", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_recycle_app_pool(
    state: State<'_, AppState>,
    pool: String,
    confirm: Option<bool>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("pool".into(), json!(pool));
    if let Some(v) = confirm {
        args.insert("confirm".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_recycle_app_pool", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_set_app_pool(
    state: State<'_, AppState>,
    pool: String,
    action: Option<String>,
    confirm: Option<bool>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("pool".into(), json!(pool));
    if let Some(v) = action {
        args.insert("action".into(), json!(v));
    }
    if let Some(v) = confirm {
        args.insert("confirm".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_set_app_pool", Value::Object(args)).await
}

#[tauri::command]
pub async fn win_restart_iis_site(
    state: State<'_, AppState>,
    site: String,
    action: Option<String>,
    confirm: Option<bool>,
    name: Option<String>,
) -> Result<Value, String> {
    let sup = require_win_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("site".into(), json!(site));
    if let Some(v) = action {
        args.insert("action".into(), json!(v));
    }
    if let Some(v) = confirm {
        args.insert("confirm".into(), json!(v));
    }
    if let Some(v) = name {
        args.insert("name".into(), json!(v));
    }
    sup.call_tool("win_restart_iis_site", Value::Object(args)).await
}

// ---------------------------------------------------------------------------
// Memory (mcp-memory) managed engine control
// ---------------------------------------------------------------------------

fn memory_launch(
    settings: &Settings,
) -> Result<(std::path::PathBuf, Vec<String>, Vec<(String, String)>), String> {
    let (exe, is_frozen) = crate::engine::locate_memory::resolve_memory_launch(
        settings.memory.python_path.as_deref(),
        settings.memory.project_dir.as_deref(),
    )
    .ok_or_else(|| {
        "mcp-memory MCP server not found. The bundled server is missing and no python interpreter resolved. Set the mcp-memory project directory (or a python path) in Settings, or make python available on PATH.".to_string()
    })?;
    let env = vec![("PYTHONUNBUFFERED".into(), "1".into())];
    let args = if is_frozen {
        Vec::new()
    } else {
        let module = settings
            .memory
            .module
            .clone()
            .unwrap_or_else(|| "mcp_memory.server".into());
        vec!["-m".into(), module]
    };
    Ok((exe, args, env))
}

#[tauri::command]
pub async fn memory_status(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let sup = state.memory_supervisor.lock().await;
    Ok(sup.status())
}

#[tauri::command]
pub async fn memory_start(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = memory_launch(&settings)?;
    let mut sup = state.memory_supervisor.lock().await;
    sup.start_with(exe, args, env).await
}

#[tauri::command]
pub async fn memory_stop(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let mut sup = state.memory_supervisor.lock().await;
    Ok(sup.stop().await)
}

#[tauri::command]
pub async fn memory_restart(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = memory_launch(&settings)?;
    let mut sup = state.memory_supervisor.lock().await;
    sup.stop().await;
    sup.start_with(exe, args, env).await
}

async fn require_memory_engine<'a>(
    state: &'a State<'_, AppState>,
) -> Result<tokio::sync::MutexGuard<'a, crate::engine::Supervisor>, String> {
    let sup = state.memory_supervisor.lock().await;
    if sup.is_running() {
        Ok(sup)
    } else {
        Err("Memory engine not running".into())
    }
}

fn extract_tool_text(val: &Value) -> String {
    if let Some(s) = val.as_str() {
        return s.to_string();
    }
    if let Some(t) = val.get("text").and_then(|t| t.as_str()) {
        return t.to_string();
    }
    if val.is_object() || val.is_array() {
        return serde_json::to_string_pretty(val).unwrap_or_else(|_| val.to_string());
    }
    val.to_string()
}

#[tauri::command]
pub async fn memory_recall(
    state: State<'_, AppState>,
    query: String,
    project_name: Option<String>,
    limit: Option<u64>,
) -> Result<String, String> {
    let sup = require_memory_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("query".into(), json!(query));
    if let Some(p) = project_name {
        args.insert("project_name".into(), json!(p));
    }
    if let Some(l) = limit {
        args.insert("limit".into(), json!(l));
    }
    let res = sup.call_tool("recall_memories", Value::Object(args)).await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn memory_get_style_profile(state: State<'_, AppState>) -> Result<String, String> {
    let sup = require_memory_engine(&state).await?;
    let res = sup.call_tool("get_user_style_profile", json!({})).await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn memory_list_projects(state: State<'_, AppState>) -> Result<String, String> {
    let sup = require_memory_engine(&state).await?;
    let res = sup.call_tool("list_known_projects", json!({})).await?;
    Ok(extract_tool_text(&res))
}

// ---------------------------------------------------------------------------
// Log Reader (mcp-log-reader) managed engine control — a SIXTH, FULLY
// INDEPENDENT engine.
//
// Every command below locks ONLY `state.logreader_supervisor`. None of them
// touch any other engine's supervisor.
// ---------------------------------------------------------------------------

fn logreader_launch(
    settings: &Settings,
) -> Result<(std::path::PathBuf, Vec<String>, Vec<(String, String)>), String> {
    let (exe, is_frozen) = crate::engine::locate_logreader::resolve_logreader_launch(
        settings.logreader.python_path.as_deref(),
        settings.logreader.project_dir.as_deref(),
    )
    .ok_or_else(|| {
        "mcp-log-reader MCP server not found. The bundled server is missing and no python interpreter resolved. Set the mcp-log-reader project directory (or a python path) in Settings, or make python available on PATH.".to_string()
    })?;
    let env = vec![("PYTHONUNBUFFERED".into(), "1".into())];
    let args = if is_frozen {
        Vec::new()
    } else {
        let module = settings
            .logreader
            .module
            .clone()
            .unwrap_or_else(|| "mcp_log_reader.server".into());
        vec!["-m".into(), module]
    };
    Ok((exe, args, env))
}

#[tauri::command]
pub async fn logreader_status(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let sup = state.logreader_supervisor.lock().await;
    Ok(sup.status())
}

#[tauri::command]
pub async fn logreader_start(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = logreader_launch(&settings)?;
    let mut sup = state.logreader_supervisor.lock().await;
    sup.start_with(exe, args, env).await
}

#[tauri::command]
pub async fn logreader_stop(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let mut sup = state.logreader_supervisor.lock().await;
    Ok(sup.stop().await)
}

#[tauri::command]
pub async fn logreader_restart(state: State<'_, AppState>) -> Result<EngineStatus, String> {
    let settings = store::load_settings();
    let (exe, args, env) = logreader_launch(&settings)?;
    let mut sup = state.logreader_supervisor.lock().await;
    sup.stop().await;
    sup.start_with(exe, args, env).await
}

async fn require_logreader_engine<'a>(
    state: &'a State<'_, AppState>,
) -> Result<tokio::sync::MutexGuard<'a, crate::engine::Supervisor>, String> {
    let sup = state.logreader_supervisor.lock().await;
    if sup.is_running() {
        Ok(sup)
    } else {
        Err("Log Reader engine not running".into())
    }
}

#[tauri::command]
pub async fn logreader_open_bundle(
    state: State<'_, AppState>,
    path: String,
    force_reindex: Option<bool>,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("path".into(), json!(path));
    if let Some(v) = force_reindex {
        args.insert("force_reindex".into(), json!(v));
    }
    let res = sup
        .call_tool("open_incident_bundle", Value::Object(args))
        .await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn logreader_triage_errors(
    state: State<'_, AppState>,
    bundle_id: String,
    limit: Option<u64>,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("bundle_id".into(), json!(bundle_id));
    if let Some(v) = limit {
        args.insert("limit".into(), json!(v));
    }
    let res = sup.call_tool("triage_errors", Value::Object(args)).await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn logreader_get_error_details(
    state: State<'_, AppState>,
    bundle_id: String,
    signature_id: String,
    context_lines: Option<u64>,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("bundle_id".into(), json!(bundle_id));
    args.insert("signature_id".into(), json!(signature_id));
    if let Some(v) = context_lines {
        args.insert("context_lines".into(), json!(v));
    }
    let res = sup
        .call_tool("get_error_details", Value::Object(args))
        .await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn logreader_search_trace(
    state: State<'_, AppState>,
    bundle_id: String,
    query: String,
    is_regex: Option<bool>,
    case_sensitive: Option<bool>,
    limit: Option<u64>,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("bundle_id".into(), json!(bundle_id));
    args.insert("query".into(), json!(query));
    if let Some(v) = is_regex {
        args.insert("is_regex".into(), json!(v));
    }
    if let Some(v) = case_sensitive {
        args.insert("case_sensitive".into(), json!(v));
    }
    if let Some(v) = limit {
        args.insert("limit".into(), json!(v));
    }
    let res = sup.call_tool("search_trace", Value::Object(args)).await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn logreader_get_incident_window(
    state: State<'_, AppState>,
    bundle_id: String,
    target_time: String,
    span_minutes: Option<u64>,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("bundle_id".into(), json!(bundle_id));
    args.insert("target_time".into(), json!(target_time));
    if let Some(v) = span_minutes {
        args.insert("span_minutes".into(), json!(v));
    }
    let res = sup
        .call_tool("get_incident_window", Value::Object(args))
        .await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn logreader_tail_log(
    state: State<'_, AppState>,
    bundle_id: String,
    relative_file: String,
    lines: Option<u64>,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let mut args = serde_json::Map::new();
    args.insert("bundle_id".into(), json!(bundle_id));
    args.insert("relative_file".into(), json!(relative_file));
    if let Some(v) = lines {
        args.insert("lines".into(), json!(v));
    }
    let res = sup.call_tool("tail_log", Value::Object(args)).await?;
    Ok(extract_tool_text(&res))
}

#[tauri::command]
pub async fn logreader_list_bundle_files(
    state: State<'_, AppState>,
    bundle_id: String,
) -> Result<String, String> {
    let sup = require_logreader_engine(&state).await?;
    let res = sup
        .call_tool("list_bundle_files", json!({ "bundle_id": bundle_id }))
        .await?;
    Ok(extract_tool_text(&res))
}


#[cfg(test)]
mod gitlab_match_tests {
    use super::normalize_repo_key;

    #[test]
    fn ssh_https_and_bare_paths_normalize_equal() {
        let key = "group/sub/proj";
        assert_eq!(normalize_repo_key("git@gitlab.co:group/sub/proj.git"), key);
        assert_eq!(normalize_repo_key("https://gitlab.co/group/sub/proj.git"), key);
        assert_eq!(normalize_repo_key("https://gitlab.co/group/sub/proj"), key);
        assert_eq!(normalize_repo_key("group/sub/proj"), key);
        assert_eq!(normalize_repo_key("GROUP/Sub/Proj"), key);
    }

    #[test]
    fn different_projects_differ() {
        assert_ne!(
            normalize_repo_key("git@gitlab.co:group/a.git"),
            normalize_repo_key("git@gitlab.co:group/b.git")
        );
    }
}
