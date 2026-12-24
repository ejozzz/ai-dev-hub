//! Minimal MCP client over stdio (newline-delimited JSON-RPC 2.0).
//!
//! Spawns a managed MCP server (e.g. `cc_serve`, or `python -m rhel_mcp.server`),
//! performs the `initialize` handshake, and supports `tools/call`. Only the tiny
//! surface the hub needs is implemented. Port-free: communication is entirely over
//! the child's stdin/stdout pipes.

use std::collections::HashMap;
use std::path::Path;
use std::process::Stdio;
use std::sync::atomic::{AtomicI64, Ordering};
use std::sync::Arc;

use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, ChildStdin, Command};
use tokio::sync::{oneshot, Mutex};

const PROTOCOL_VERSION: &str = "2025-06-18";

#[derive(Debug, thiserror::Error)]
pub enum McpError {
    #[error("spawn failed: {0}")]
    Spawn(String),
    #[error("io error: {0}")]
    Io(String),
    #[error("rpc error: {0}")]
    Rpc(String),
    #[error("timeout waiting for response")]
    Timeout,
    #[error("engine not running")]
    NotRunning,
}

type Pending = Arc<Mutex<HashMap<i64, oneshot::Sender<Result<Value, String>>>>>;

/// A live MCP client bound to a spawned `cc_serve` child.
pub struct McpClient {
    child: Child,
    stdin: Arc<Mutex<ChildStdin>>,
    pending: Pending,
    next_id: AtomicI64,
}

impl McpClient {
    /// Spawn the MCP server with the given args + env and perform the initialize
    /// handshake. `env` entries are set on the child process before spawning.
    pub async fn start(
        exe: &Path,
        args: &[String],
        env: &[(String, String)],
    ) -> Result<Self, McpError> {
        let mut cmd = Command::new(exe);
        cmd.args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null()) // engine logs to its own files; ignore stderr noise
            .kill_on_drop(true);
        for (k, v) in env {
            cmd.env(k, v);
        }

        // The engine is a console (stdio) exe; without this flag Windows pops a
        // console window when we spawn it. CREATE_NO_WINDOW hides it while keeping
        // the stdin/stdout pipes intact.
        #[cfg(windows)]
        {
            // tokio's Command exposes creation_flags() directly; the std trait import
            // is not required here. Suppress the unused-import lint defensively.
            #[allow(unused_imports)]
            use std::os::windows::process::CommandExt as _;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let mut child = cmd.spawn().map_err(|e| McpError::Spawn(e.to_string()))?;
        let stdin = child.stdin.take().ok_or_else(|| McpError::Spawn("no stdin".into()))?;
        let stdout = child.stdout.take().ok_or_else(|| McpError::Spawn("no stdout".into()))?;

        let pending: Pending = Arc::new(Mutex::new(HashMap::new()));

        // reader task: dispatch responses to waiting callers by id
        {
            let pending = pending.clone();
            tokio::spawn(async move {
                let mut lines = BufReader::new(stdout).lines();
                while let Ok(Some(line)) = lines.next_line().await {
                    let line = line.trim();
                    if line.is_empty() {
                        continue;
                    }
                    let Ok(msg) = serde_json::from_str::<Value>(line) else { continue };
                    // only responses (have an id) are routed; notifications ignored
                    if let Some(id) = msg.get("id").and_then(|v| v.as_i64()) {
                        let mut map = pending.lock().await;
                        if let Some(tx) = map.remove(&id) {
                            if let Some(err) = msg.get("error") {
                                let _ = tx.send(Err(err.to_string()));
                            } else {
                                let _ = tx.send(Ok(msg.get("result").cloned().unwrap_or(Value::Null)));
                            }
                        }
                    }
                }
            });
        }

        let client = McpClient {
            child,
            stdin: Arc::new(Mutex::new(stdin)),
            pending,
            next_id: AtomicI64::new(1),
        };

        client.initialize().await?;
        Ok(client)
    }

    async fn initialize(&self) -> Result<(), McpError> {
        let params = json!({
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": { "name": "ai-dev-hub", "version": "0.1.0" }
        });
        self.request("initialize", params).await?;
        // notify initialized (no response expected)
        self.notify("notifications/initialized", json!({})).await?;
        Ok(())
    }

    async fn send_line(&self, msg: &Value) -> Result<(), McpError> {
        let mut line = serde_json::to_string(msg).map_err(|e| McpError::Io(e.to_string()))?;
        line.push('\n');
        let mut stdin = self.stdin.lock().await;
        stdin
            .write_all(line.as_bytes())
            .await
            .map_err(|e| McpError::Io(e.to_string()))?;
        stdin.flush().await.map_err(|e| McpError::Io(e.to_string()))?;
        Ok(())
    }

    async fn notify(&self, method: &str, params: Value) -> Result<(), McpError> {
        let msg = json!({ "jsonrpc": "2.0", "method": method, "params": params });
        self.send_line(&msg).await
    }

    /// Send a JSON-RPC request and await its response (30s timeout).
    async fn request(&self, method: &str, params: Value) -> Result<Value, McpError> {
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        let (tx, rx) = oneshot::channel();
        self.pending.lock().await.insert(id, tx);

        let msg = json!({ "jsonrpc": "2.0", "id": id, "method": method, "params": params });
        self.send_line(&msg).await?;

        match tokio::time::timeout(std::time::Duration::from_secs(30), rx).await {
            Ok(Ok(Ok(v))) => Ok(v),
            Ok(Ok(Err(e))) => Err(McpError::Rpc(e)),
            Ok(Err(_)) => Err(McpError::Rpc("channel closed".into())),
            Err(_) => {
                self.pending.lock().await.remove(&id);
                Err(McpError::Timeout)
            }
        }
    }

    /// Call an MCP tool and return the structured result payload.
    ///
    /// fastmcp returns tool output in `result.structuredContent` (and mirrors a text
    /// form in `result.content`). We prefer structuredContent, falling back to
    /// parsing the first text content block as JSON.
    pub async fn call_tool(&self, name: &str, arguments: Value) -> Result<Value, McpError> {
        let params = json!({ "name": name, "arguments": arguments });
        let result = self.request("tools/call", params).await?;

        if let Some(sc) = result.get("structuredContent") {
            if !sc.is_null() {
                // FastMCP wraps return values in `{ "result": <payload> }` with
                // `_meta.fastmcp.wrap_result = true`; unwrap it so callers get
                // the real payload directly.
                let is_wrapped = result
                    .get("_meta")
                    .and_then(|m| m.get("fastmcp"))
                    .and_then(|f| f.get("wrap_result"))
                    .and_then(|w| w.as_bool())
                    .unwrap_or(false);
                if is_wrapped || (sc.is_object() && sc.as_object().map(|o| o.len() == 1 && o.contains_key("result")).unwrap_or(false)) {
                    if let Some(inner) = sc.get("result") {
                        return Ok(inner.clone());
                    }
                }
                return Ok(sc.clone());
            }
        }
        // fallback: content[0].text as JSON
        if let Some(text) = result
            .get("content")
            .and_then(|c| c.as_array())
            .and_then(|arr| arr.first())
            .and_then(|item| item.get("text"))
            .and_then(|t| t.as_str())
        {
            if let Ok(v) = serde_json::from_str::<Value>(text) {
                return Ok(v);
            }
            return Ok(json!({ "text": text }));
        }
        Ok(result)
    }

    /// Quick health check: list tools. Returns Ok if the engine responds.
    pub async fn ping(&self) -> Result<(), McpError> {
        self.request("tools/list", json!({})).await.map(|_| ())
    }

    /// Whether the child is still alive.
    pub fn is_alive(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    /// Gracefully stop the engine: close stdin, then kill if still alive.
    pub async fn stop(mut self) {
        // dropping stdin closes it; give the process a moment, then ensure killed
        {
            let _ = self.stdin.lock().await;
        }
        let _ = self.child.start_kill();
        let _ = self.child.wait().await;
    }
}
