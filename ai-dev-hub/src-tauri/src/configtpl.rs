//! MCP config snippet generation for supported IDEs.
//!
//! The hub GENERATES copy-paste config; it never writes into an IDE's files (v1).
//! All four IDEs use the same `mcpServers` map shape; only the file location differs.
//! See docs/03-features.md (F5).

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Ide {
    Kiro,
    ClaudeCode,
    Qoder,
    VsCode,
}

impl Ide {
    /// Human-readable "where to paste this" note for each IDE.
    pub fn placement_note(&self) -> &'static str {
        match self {
            Ide::Kiro => "Paste into .kiro/settings/mcp.json (workspace) or \
                          ~/.kiro/settings/mcp.json (user).",
            Ide::ClaudeCode => "Paste into your Claude Code MCP config \
                                (claude_desktop_config.json).",
            Ide::Qoder => "Paste into Qoder's MCP settings file.",
            Ide::VsCode => "Paste into .vscode/mcp.json (workspace) or your VS Code \
                            user MCP settings.",
        }
    }
}

/// Escape a filesystem path for embedding inside a JSON string on Windows
/// (backslashes must be doubled). On other platforms this is a no-op-ish passthrough.
pub fn json_escape_path(p: &str) -> String {
    p.replace('\\', "\\\\")
}

/// Options for the code-context MCP server snippet.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CodeContextOpts {
    /// Absolute path to the cc_serve executable.
    pub cc_serve_path: String,
    /// Repo roots to serve (each becomes a `--repo <path>` pair). Empty = auto-attach.
    pub repos: Vec<String>,
}

/// Options for the GitLab MCP server snippet (token/URL are placeholders by default).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GitlabOpts {
    pub command: String,
    pub args: Vec<String>,
    pub url: String,
    /// If None, a placeholder is emitted and the user pastes their own token.
    pub token: Option<String>,
}

/// Build the code-context `mcpServers` entry as a pretty JSON string.
pub fn code_context_snippet(opts: &CodeContextOpts) -> String {
    let mut args: Vec<String> = Vec::new();
    for r in &opts.repos {
        args.push("--repo".to_string());
        args.push(r.clone());
    }
    let server = serde_json::json!({
        "mcpServers": {
            "code-context": {
                "command": opts.cc_serve_path,
                "args": args,
                "disabled": false
            }
        }
    });
    serde_json::to_string_pretty(&server).unwrap_or_default()
}

/// Options for a python-launched engine snippet (RHEL / DB). Resolved the SAME
/// way the hub launches the engine: a bundled frozen exe launches arg-free; a
/// python interpreter launches with `-m <module>`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EngineLaunchOpts {
    /// The resolved command (frozen exe path, or a python interpreter path).
    pub command: String,
    /// Launch args: empty for a frozen exe, or `["-m", "<module>"]` for python.
    pub args: Vec<String>,
}

/// Build a generic engine `mcpServers` entry (RHEL / DB) with a fixed server
/// key. Emits `PYTHONUNBUFFERED=1` to match how the hub spawns these servers.
pub fn engine_snippet(server_key: &str, opts: &EngineLaunchOpts) -> String {
    let server = serde_json::json!({
        "mcpServers": {
            server_key: {
                "command": opts.command,
                "args": opts.args,
                "env": { "PYTHONUNBUFFERED": "1" },
                "disabled": false
            }
        }
    });
    serde_json::to_string_pretty(&server).unwrap_or_default()
}

/// Build the GitLab `mcpServers` entry.
pub fn gitlab_snippet(opts: &GitlabOpts) -> String {
    let token = opts
        .token
        .clone()
        .unwrap_or_else(|| "<PASTE_YOUR_GITLAB_TOKEN>".to_string());
    let server = serde_json::json!({
        "mcpServers": {
            "gitlab": {
                "command": opts.command,
                "args": opts.args,
                "env": {
                    "GITLAB_TOKEN": token,
                    "GITLAB_URL": opts.url
                },
                "disabled": false
            }
        }
    });
    serde_json::to_string_pretty(&server).unwrap_or_default()
}

/// The full generated result for the UI: snippet + placement note.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GeneratedConfig {
    pub ide: String,
    pub placement_note: String,
    /// Code-context snippet, present only when code-context was requested.
    pub code_context: Option<String>,
    /// RHEL engine snippet, present only when requested.
    pub rhel: Option<String>,
    /// DB (db-connector) engine snippet, present only when requested.
    pub db: Option<String>,
    /// Windows Server (winserver-connector) engine snippet, present only when
    /// requested.
    pub win: Option<String>,
    /// Memory engine snippet, present only when requested.
    pub memory: Option<String>,
    /// Log Reader (mcp-log-reader) engine snippet, present only when requested.
    pub logreader: Option<String>,
    /// GitLab snippet (legacy; normally None).
    pub gitlab: Option<String>,
    /// A short note explaining the snippets point at THIS machine's engines
    /// (bundled exe for an installed build, or the dev venv), so another machine
    /// would need the hub installed / the venv recreated.
    pub note: String,
}

const MACHINE_NOTE: &str = "These snippets point at this machine's engines — \
either the hub's bundled engine exe (installed build) or the local project venv \
(dev). On another machine, install the hub (or recreate the project venv) so the \
paths resolve.";

/// Build a generated config for the selected IDE and engines. Any engine arg
/// that is `None` is omitted from the result.
pub fn generate(
    ide: Ide,
    cc: Option<&CodeContextOpts>,
    rhel: Option<&EngineLaunchOpts>,
    db: Option<&EngineLaunchOpts>,
    win: Option<&EngineLaunchOpts>,
    memory: Option<&EngineLaunchOpts>,
    logreader: Option<&EngineLaunchOpts>,
    gitlab: Option<&GitlabOpts>,
) -> GeneratedConfig {
    GeneratedConfig {
        ide: format!("{ide:?}"),
        placement_note: ide.placement_note().to_string(),
        code_context: cc.map(code_context_snippet),
        rhel: rhel.map(|o| engine_snippet("rhel-mcp", o)),
        db: db.map(|o| engine_snippet("db-connector", o)),
        win: win.map(|o| engine_snippet("winserver-connector", o)),
        memory: memory.map(|o| engine_snippet("mcp-memory", o)),
        logreader: logreader.map(|o| engine_snippet("mcp-log-reader", o)),
        gitlab: gitlab.map(gitlab_snippet),
        note: MACHINE_NOTE.to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn code_context_single_repo() {
        let s = code_context_snippet(&CodeContextOpts {
            cc_serve_path: "C:/x/cc_serve.exe".into(),
            repos: vec!["C:/work/backend".into()],
        });
        assert!(s.contains("\"code-context\""));
        assert!(s.contains("--repo"));
        assert!(s.contains("C:/work/backend"));
        assert!(s.contains("\"disabled\": false"));
    }

    #[test]
    fn code_context_multi_repo_has_two_repo_pairs() {
        let s = code_context_snippet(&CodeContextOpts {
            cc_serve_path: "cc_serve".into(),
            repos: vec!["a".into(), "b".into()],
        });
        assert_eq!(s.matches("--repo").count(), 2);
    }

    #[test]
    fn code_context_no_repos_auto_attach() {
        let s = code_context_snippet(&CodeContextOpts {
            cc_serve_path: "cc_serve".into(),
            repos: vec![],
        });
        assert!(!s.contains("--repo"));
    }

    #[test]
    fn gitlab_uses_placeholder_when_no_token() {
        let s = gitlab_snippet(&GitlabOpts {
            command: "npx".into(),
            args: vec!["gitlab-mcp".into()],
            url: "https://gitlab.example.com".into(),
            token: None,
        });
        assert!(s.contains("<PASTE_YOUR_GITLAB_TOKEN>"));
        assert!(s.contains("https://gitlab.example.com"));
    }

    #[test]
    fn placement_notes_differ_per_ide() {
        assert!(Ide::Kiro.placement_note().contains(".kiro"));
        assert!(Ide::VsCode.placement_note().contains(".vscode"));
    }

    #[test]
    fn json_escape_doubles_backslashes() {
        assert_eq!(json_escape_path("C:\\a\\b"), "C:\\\\a\\\\b");
    }

    #[test]
    fn generate_bundles_note_and_snippet() {
        let g = generate(
            Ide::Kiro,
            Some(&CodeContextOpts { cc_serve_path: "cc_serve".into(), repos: vec![] }),
            None,
            None,
            None,
            None,
            None,
            None,
        );
        assert_eq!(g.ide, "Kiro");
        assert!(g.placement_note.contains(".kiro"));
        assert!(g.code_context.is_some());
        assert!(g.rhel.is_none());
        assert!(g.db.is_none());
        assert!(g.win.is_none());
        assert!(g.memory.is_none());
        assert!(g.logreader.is_none());
        assert!(g.gitlab.is_none());
        assert!(!g.note.is_empty());
    }

    #[test]
    fn rhel_python_snippet_has_module_and_env() {
        let s = engine_snippet(
            "rhel-mcp",
            &EngineLaunchOpts {
                command: "C:/x/.venv/Scripts/python.exe".into(),
                args: vec!["-m".into(), "rhel_mcp.server".into()],
            },
        );
        assert!(s.contains("\"rhel-mcp\""));
        assert!(s.contains("\"-m\""));
        assert!(s.contains("rhel_mcp.server"));
        assert!(s.contains("PYTHONUNBUFFERED"));
    }

    #[test]
    fn db_python_snippet_has_module() {
        let s = engine_snippet(
            "db-connector",
            &EngineLaunchOpts {
                command: "C:/x/.venv/Scripts/python.exe".into(),
                args: vec!["-m".into(), "db_connector.server".into()],
            },
        );
        assert!(s.contains("\"db-connector\""));
        assert!(s.contains("db_connector.server"));
        assert!(s.contains("PYTHONUNBUFFERED"));
    }

    #[test]
    fn frozen_exe_snippet_has_empty_args() {
        let s = engine_snippet(
            "rhel-mcp",
            &EngineLaunchOpts {
                command: "C:/app/resources/rhel_mcp/rhel_mcp_server.exe".into(),
                args: vec![],
            },
        );
        assert!(s.contains("rhel_mcp_server.exe"));
        assert!(!s.contains("\"-m\""));
        assert!(s.contains("\"args\": []"));
    }

    #[test]
    fn generate_includes_only_requested_engines() {
        let rhel = EngineLaunchOpts {
            command: "py".into(),
            args: vec!["-m".into(), "rhel_mcp.server".into()],
        };
        let g = generate(Ide::Kiro, None, Some(&rhel), None, None, None, None, None);
        assert!(g.code_context.is_none());
        assert!(g.rhel.is_some());
        assert!(g.db.is_none());
        assert!(g.win.is_none());
        assert!(g.memory.is_none());
        assert!(g.logreader.is_none());
    }

    #[test]
    fn win_python_snippet_has_module() {
        let s = engine_snippet(
            "winserver-connector",
            &EngineLaunchOpts {
                command: "C:/x/.venv/Scripts/python.exe".into(),
                args: vec!["-m".into(), "winserver_connector.server".into()],
            },
        );
        assert!(s.contains("\"winserver-connector\""));
        assert!(s.contains("winserver_connector.server"));
        assert!(s.contains("PYTHONUNBUFFERED"));
    }

    #[test]
    fn generate_includes_win_engine() {
        let win = EngineLaunchOpts {
            command: "C:/app/resources/winserver_connector/winserver_connector_server.exe".into(),
            args: vec![],
        };
        let g = generate(Ide::Kiro, None, None, None, Some(&win), None, None, None);
        assert!(g.code_context.is_none());
        assert!(g.rhel.is_none());
        assert!(g.db.is_none());
        assert!(g.win.is_some());
        assert!(g.memory.is_none());
        assert!(g.logreader.is_none());
        let snippet = g.win.unwrap();
        assert!(snippet.contains("\"winserver-connector\""));
        assert!(snippet.contains("winserver_connector_server.exe"));
    }

    #[test]
    fn generate_includes_memory_engine() {
        let mem = EngineLaunchOpts {
            command: "C:/app/resources/mcp_memory/mcp_memory.exe".into(),
            args: vec![],
        };
        let g = generate(Ide::Kiro, None, None, None, None, Some(&mem), None, None);
        assert!(g.code_context.is_none());
        assert!(g.rhel.is_none());
        assert!(g.db.is_none());
        assert!(g.win.is_none());
        assert!(g.memory.is_some());
        assert!(g.logreader.is_none());
        let snippet = g.memory.unwrap();
        assert!(snippet.contains("\"mcp-memory\""));
        assert!(snippet.contains("mcp_memory.exe"));
    }

    #[test]
    fn logreader_python_snippet_has_module() {
        let s = engine_snippet(
            "mcp-log-reader",
            &EngineLaunchOpts {
                command: "C:/x/.venv/Scripts/python.exe".into(),
                args: vec!["-m".into(), "mcp_log_reader.server".into()],
            },
        );
        assert!(s.contains("\"mcp-log-reader\""));
        assert!(s.contains("mcp_log_reader.server"));
        assert!(s.contains("PYTHONUNBUFFERED"));
    }

    #[test]
    fn generate_includes_logreader_engine() {
        let lr = EngineLaunchOpts {
            command: "C:/app/resources/mcp_log_reader/mcp_log_reader.exe".into(),
            args: vec![],
        };
        let g = generate(Ide::Kiro, None, None, None, None, None, Some(&lr), None);
        assert!(g.code_context.is_none());
        assert!(g.rhel.is_none());
        assert!(g.db.is_none());
        assert!(g.win.is_none());
        assert!(g.memory.is_none());
        assert!(g.logreader.is_some());
        let snippet = g.logreader.unwrap();
        assert!(snippet.contains("\"mcp-log-reader\""));
        assert!(snippet.contains("mcp_log_reader.exe"));
    }
}
