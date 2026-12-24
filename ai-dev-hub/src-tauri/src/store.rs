//! Persisted hub settings (per-OS data dir). Minimal for the skeleton; expands per
//! docs/05-data-model.md. Atomic writes (temp -> rename). Never stores secrets in
//! plaintext (GitLab token handling is opt-in via OS keychain, added later).

use std::fs;
use std::io::Write;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};

const APP_DIR: &str = "AIDevHub";
const SETTINGS_FILE: &str = "settings.json";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EngineSettings {
    /// "installed" | "bundled"
    pub mode: String,
    pub cc_serve_path: Option<String>,
    pub cc_index_path: Option<String>,
    pub cc_refresh_path: Option<String>,
    pub config_yaml_path: Option<String>,
}

impl Default for EngineSettings {
    fn default() -> Self {
        Self {
            mode: "installed".into(),
            cc_serve_path: None,
            cc_index_path: None,
            cc_refresh_path: None,
            config_yaml_path: None,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AutoSyncSettings {
    pub global_enabled: bool,
    pub debounce_ms: u64,
}

impl Default for AutoSyncSettings {
    fn default() -> Self {
        Self { global_enabled: true, debounce_ms: 1500 }
    }
}

/// GitLab module settings. The token is NEVER stored here — only the non-secret
/// base URL. The token lives in the OS keychain (see gitlab::auth). `has_token`
/// is a transient hint the backend fills in for the UI; it is not persisted.
/// The persisted active GitLab project (a GitLab project linked to a local repo
/// checkout). All GitLab sub-views operate on this; it survives restarts.
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ActiveProject {
    /// GitLab numeric project id.
    pub id: u64,
    /// GitLab full path, e.g. "group/subgroup/project".
    pub path_with_namespace: String,
    /// GitLab project web URL (for remote-matching + links).
    #[serde(default)]
    pub web_url: Option<String>,
    /// Linked local repo checkout path (for compare / cherry-pick / semantic diff).
    /// May be None if no local repo matched.
    #[serde(default)]
    pub local_repo: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GitlabSettings {
    /// Self-hosted GitLab base URL, e.g. "https://gitlab.mycompany.com".
    pub base_url: Option<String>,
    /// Where the active token came from: "keychain" | "env" | "mcp" | "none".
    /// Not persisted meaningfully; recomputed at runtime.
    #[serde(default = "default_token_source")]
    pub token_source: String,
    /// The active project selected in Settings (shared across GitLab views).
    #[serde(default)]
    pub active_project: Option<ActiveProject>,
}

fn default_token_source() -> String {
    "none".into()
}

impl Default for GitlabSettings {
    fn default() -> Self {
        Self {
            base_url: None,
            token_source: default_token_source(),
            active_project: None,
        }
    }
}

/// RHEL managed-engine settings. The RHEL MCP server lives outside this repo and
/// is launched as `python -m rhel_mcp.server`. There is NO hardcoded machine
/// path: the interpreter is resolved (see engine::locate_rhel) from
/// `python_path` (an explicit interpreter override) -> `project_dir` (the
/// RHEL-MCP checkout, whose `.venv` python is derived) -> `python` on PATH.
/// `module` overrides the `-m` module (defaults to `rhel_mcp.server`). Fully
/// independent of the code-context engine settings. All fields are
/// `#[serde(default)]` so a partial `rhel` object still deserializes.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RhelSettings {
    /// Explicit python interpreter path (highest priority override).
    #[serde(default)]
    pub python_path: Option<String>,
    /// RHEL-MCP project directory; its `.venv` python is derived when set.
    #[serde(default)]
    pub project_dir: Option<String>,
    /// Module launched via `python -m <module>` (defaults to `rhel_mcp.server`).
    #[serde(default)]
    pub module: Option<String>,
}

impl Default for RhelSettings {
    fn default() -> Self {
        Self {
            python_path: None,
            project_dir: None,
            module: Some("rhel_mcp.server".into()),
        }
    }
}

/// DB (db-connector) managed-engine settings. The db-connector MCP server lives
/// outside this repo and is launched as `python -m db_connector.server`. There
/// is NO hardcoded machine path: the interpreter is resolved (see
/// engine::locate_db) from `python_path` (an explicit interpreter override) ->
/// `project_dir` (the db-connector checkout, whose `.venv` python is derived) ->
/// `python` on PATH. `module` overrides the `-m` module (defaults to
/// `db_connector.server`). Fully independent of the code-context and RHEL engine
/// settings. All fields are `#[serde(default)]` so a partial `db` object still
/// deserializes.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DbSettings {
    /// Explicit python interpreter path (highest priority override).
    #[serde(default)]
    pub python_path: Option<String>,
    /// db-connector project directory; its `.venv` python is derived when set.
    #[serde(default)]
    pub project_dir: Option<String>,
    /// Module launched via `python -m <module>` (defaults to
    /// `db_connector.server`).
    #[serde(default)]
    pub module: Option<String>,
}

impl Default for DbSettings {
    fn default() -> Self {
        Self {
            python_path: None,
            project_dir: None,
            module: Some("db_connector.server".into()),
        }
    }
}

/// Windows Server (winserver-connector) managed-engine settings. The
/// winserver-connector MCP server lives outside this repo and is launched as
/// `python -m winserver_connector.server`. There is NO hardcoded machine path:
/// the interpreter is resolved (see engine::locate_win) from `python_path` (an
/// explicit interpreter override) -> `project_dir` (the winserver-connector
/// checkout, whose `.venv` python is derived) -> `python` on PATH. `module`
/// overrides the `-m` module (defaults to `winserver_connector.server`). Fully
/// independent of the code-context, RHEL, and DB engine settings. All fields are
/// `#[serde(default)]` so a partial `win` object still deserializes.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WinSettings {
    /// Explicit python interpreter path (highest priority override).
    #[serde(default)]
    pub python_path: Option<String>,
    /// winserver-connector project directory; its `.venv` python is derived when
    /// set.
    #[serde(default)]
    pub project_dir: Option<String>,
    /// Module launched via `python -m <module>` (defaults to
    /// `winserver_connector.server`).
    #[serde(default)]
    pub module: Option<String>,
}

impl Default for WinSettings {
    fn default() -> Self {
        Self {
            python_path: None,
            project_dir: None,
            module: Some("winserver_connector.server".into()),
        }
    }
}

/// MCP-Memory managed-engine settings.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MemorySettings {
    /// Explicit python interpreter path (highest priority override).
    #[serde(default)]
    pub python_path: Option<String>,
    /// mcp-memory project directory; its `.venv` python is derived when set.
    #[serde(default)]
    pub project_dir: Option<String>,
    /// Module launched via `python -m <module>` (defaults to `mcp_memory.server`).
    #[serde(default)]
    pub module: Option<String>,
}

impl Default for MemorySettings {
    fn default() -> Self {
        Self {
            python_path: None,
            project_dir: None,
            module: Some("mcp_memory.server".into()),
        }
    }
}

/// Log Reader (mcp-log-reader) managed-engine settings. The mcp-log-reader MCP
/// server lives outside this repo and is launched as `python -m
/// mcp_log_reader.server`. There is NO hardcoded machine path: the interpreter
/// is resolved (see engine::locate_logreader) from `python_path` (an explicit
/// interpreter override) -> `project_dir` (the mcp-log-reader checkout, whose
/// `.venv` python is derived) -> `python` on PATH. `module` overrides the `-m`
/// module (defaults to `mcp_log_reader.server`). Fully independent of every
/// other engine's settings. All fields are `#[serde(default)]` so a partial
/// `logreader` object still deserializes.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LogReaderSettings {
    /// Explicit python interpreter path (highest priority override).
    #[serde(default)]
    pub python_path: Option<String>,
    /// mcp-log-reader project directory; its `.venv` python is derived when set.
    #[serde(default)]
    pub project_dir: Option<String>,
    /// Module launched via `python -m <module>` (defaults to
    /// `mcp_log_reader.server`).
    #[serde(default)]
    pub module: Option<String>,
}

impl Default for LogReaderSettings {
    fn default() -> Self {
        Self {
            python_path: None,
            project_dir: None,
            module: Some("mcp_log_reader.server".into()),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Settings {
    pub schema_version: u32,
    pub engine: EngineSettings,
    pub autosync: AutoSyncSettings,
    pub poll_interval_ms: u64,
    #[serde(default)]
    pub gitlab: GitlabSettings,
    #[serde(default)]
    pub rhel: RhelSettings,
    #[serde(default)]
    pub db: DbSettings,
    #[serde(default)]
    pub win: WinSettings,
    #[serde(default)]
    pub memory: MemorySettings,
    #[serde(default)]
    pub logreader: LogReaderSettings,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            schema_version: 1,
            engine: EngineSettings::default(),
            autosync: AutoSyncSettings::default(),
            poll_interval_ms: 1500,
            gitlab: GitlabSettings::default(),
            rhel: RhelSettings::default(),
            db: DbSettings::default(),
            win: WinSettings::default(),
            memory: MemorySettings::default(),
            logreader: LogReaderSettings::default(),
        }
    }
}

pub fn data_dir() -> PathBuf {
    if let Some(dirs) = directories::ProjectDirs::from("com", "ejozzz", APP_DIR) {
        return dirs.data_dir().to_path_buf();
    }
    // fallback: current dir
    std::env::temp_dir().join(APP_DIR)
}

fn settings_path() -> PathBuf {
    data_dir().join(SETTINGS_FILE)
}

pub fn load_settings() -> Settings {
    let path = settings_path();
    match fs::read_to_string(&path) {
        Ok(text) => serde_json::from_str::<Settings>(&text).unwrap_or_default(),
        Err(_) => Settings::default(),
    }
}

pub fn save_settings(settings: &Settings) -> Result<(), String> {
    let dir = data_dir();
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let path = settings_path();
    let tmp = path.with_extension("json.tmp");
    let json = serde_json::to_string_pretty(settings).map_err(|e| e.to_string())?;
    {
        let mut f = fs::File::create(&tmp).map_err(|e| e.to_string())?;
        f.write_all(json.as_bytes()).map_err(|e| e.to_string())?;
        f.flush().map_err(|e| e.to_string())?;
    }
    fs::rename(&tmp, &path).map_err(|e| e.to_string())?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_are_sane() {
        let s = Settings::default();
        assert_eq!(s.schema_version, 1);
        assert!(s.autosync.global_enabled);
        assert_eq!(s.engine.mode, "installed");
    }

    #[test]
    fn roundtrip_serde() {
        let s = Settings::default();
        let text = serde_json::to_string(&s).unwrap();
        let back: Settings = serde_json::from_str(&text).unwrap();
        assert_eq!(back.schema_version, s.schema_version);
    }

    #[test]
    fn settings_without_rhel_key_still_deserializes() {
        // An old settings.json (written before the RHEL engine existed) has no
        // `rhel` key; it must still load and yield the default module.
        let text = r#"{
            "schema_version": 1,
            "engine": { "mode": "installed", "cc_serve_path": null,
                "cc_index_path": null, "cc_refresh_path": null, "config_yaml_path": null },
            "autosync": { "global_enabled": true, "debounce_ms": 1500 },
            "poll_interval_ms": 1500
        }"#;
        let s: Settings = serde_json::from_str(text).unwrap();
        assert_eq!(s.rhel.module.as_deref(), Some("rhel_mcp.server"));
        assert!(s.rhel.python_path.is_none());
    }

    #[test]
    fn settings_without_db_key_still_deserializes() {
        // An old settings.json (written before the DB engine existed) has no
        // `db` key; it must still load and yield the default module.
        let text = r#"{
            "schema_version": 1,
            "engine": { "mode": "installed", "cc_serve_path": null,
                "cc_index_path": null, "cc_refresh_path": null, "config_yaml_path": null },
            "autosync": { "global_enabled": true, "debounce_ms": 1500 },
            "poll_interval_ms": 1500
        }"#;
        let s: Settings = serde_json::from_str(text).unwrap();
        assert_eq!(s.db.module.as_deref(), Some("db_connector.server"));
        assert!(s.db.python_path.is_none());
    }

    #[test]
    fn settings_without_win_key_still_deserializes() {
        // An old settings.json (written before the Windows engine existed) has
        // no `win` key; it must still load and yield the default module.
        let text = r#"{
            "schema_version": 1,
            "engine": { "mode": "installed", "cc_serve_path": null,
                "cc_index_path": null, "cc_refresh_path": null, "config_yaml_path": null },
            "autosync": { "global_enabled": true, "debounce_ms": 1500 },
            "poll_interval_ms": 1500
        }"#;
        let s: Settings = serde_json::from_str(text).unwrap();
        assert_eq!(s.win.module.as_deref(), Some("winserver_connector.server"));
        assert!(s.win.python_path.is_none());
    }

    #[test]
    fn settings_without_logreader_key_still_deserializes() {
        // An old settings.json (written before the Log Reader engine existed)
        // has no `logreader` key; it must still load and yield the default
        // module.
        let text = r#"{
            "schema_version": 1,
            "engine": { "mode": "installed", "cc_serve_path": null,
                "cc_index_path": null, "cc_refresh_path": null, "config_yaml_path": null },
            "autosync": { "global_enabled": true, "debounce_ms": 1500 },
            "poll_interval_ms": 1500
        }"#;
        let s: Settings = serde_json::from_str(text).unwrap();
        assert_eq!(s.logreader.module.as_deref(), Some("mcp_log_reader.server"));
        assert!(s.logreader.python_path.is_none());
    }
}
