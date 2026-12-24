//! Engine supervisor: owns the hub's cc_serve MCP client lifecycle.
//!
//! Controls the HUB's own engine (for the dashboard). IDEs spawn their own engine
//! from generated config — this does not touch those.

use std::path::PathBuf;

use serde::Serialize;
use serde_json::Value;

use super::locate::resolve_cc_serve;
use super::mcp_client::{McpClient, McpError};

#[derive(Debug, Clone, Serialize)]
#[serde(tag = "status", rename_all = "lowercase")]
pub enum EngineStatus {
    Stopped,
    Running { pid: u32, engine_path: String },
    Error { message: String },
}

pub struct Supervisor {
    client: Option<McpClient>,
    engine_path: Option<PathBuf>,
    last_error: Option<String>,
}

impl Default for Supervisor {
    fn default() -> Self {
        Self { client: None, engine_path: None, last_error: None }
    }
}

impl Supervisor {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn status(&self) -> EngineStatus {
        if let Some(err) = &self.last_error {
            if self.client.is_none() {
                return EngineStatus::Error { message: err.clone() };
            }
        }
        match &self.engine_path {
            Some(p) if self.client.is_some() => EngineStatus::Running {
                pid: 0, // pid tracking is best-effort; child pid not surfaced by tokio easily
                engine_path: p.display().to_string(),
            },
            _ => EngineStatus::Stopped,
        }
    }

    pub fn is_running(&self) -> bool {
        self.client.is_some()
    }

    /// Start the engine. `settings_path` is the configured cc_serve path (optional);
    /// `repos` are `--repo` args (empty = auto-attach persisted repos).
    pub async fn start(
        &mut self,
        settings_path: Option<&str>,
        repos: &[String],
    ) -> Result<EngineStatus, String> {
        if self.client.is_some() {
            return Ok(self.status());
        }
        let exe = resolve_cc_serve(settings_path).ok_or_else(|| {
            "cc_serve not found. Set the engine path in Settings or add it to PATH."
                .to_string()
        })?;

        let mut args: Vec<String> = Vec::new();
        for r in repos {
            args.push("--repo".into());
            args.push(r.clone());
        }

        self.start_with(exe, args, Vec::new()).await
    }

    /// Generic start: spawn an arbitrary MCP server with the given executable,
    /// args, and env. Keeps the same already-running guard and client/engine_path/
    /// last_error bookkeeping as `start`. Used by both the code-context engine
    /// (via `start`) and the RHEL engine.
    pub async fn start_with(
        &mut self,
        exe: PathBuf,
        args: Vec<String>,
        env: Vec<(String, String)>,
    ) -> Result<EngineStatus, String> {
        if self.client.is_some() {
            return Ok(self.status());
        }

        match McpClient::start(&exe, &args, &env).await {
            Ok(client) => {
                self.client = Some(client);
                self.engine_path = Some(exe);
                self.last_error = None;
                Ok(self.status())
            }
            Err(e) => {
                let msg = format!("failed to start engine: {e}");
                self.last_error = Some(msg.clone());
                Err(msg)
            }
        }
    }

    pub async fn stop(&mut self) -> EngineStatus {
        if let Some(client) = self.client.take() {
            client.stop().await;
        }
        self.engine_path = None;
        EngineStatus::Stopped
    }

    pub async fn restart(
        &mut self,
        settings_path: Option<&str>,
        repos: &[String],
    ) -> Result<EngineStatus, String> {
        self.stop().await;
        self.start(settings_path, repos).await
    }

    /// Call a tool on the running engine.
    pub async fn call_tool(&self, name: &str, arguments: Value) -> Result<Value, String> {
        let client = self.client.as_ref().ok_or_else(|| "engine not running".to_string())?;
        client.call_tool(name, arguments).await.map_err(|e: McpError| e.to_string())
    }

    /// Health check: returns true if the engine responds to tools/list.
    pub async fn ping(&self) -> bool {
        match &self.client {
            Some(c) => c.ping().await.is_ok(),
            None => false,
        }
    }
}
