//! Native interactive SSH + PTY terminal manager for RHEL hosts.
//!
//! Reads the same encrypted `~/.rhel_mcp/hosts.json` credential store used by
//! the `RHEL-MCP` engine (Fernet via `.secret.key`) and opens real `russh`
//! interactive shell channels with `xterm-256color` PTYs, streaming output
//! losslessly as base64 Tauri events (`rhel-pty-data` / `rhel-pty-closed`).

pub mod creds;
pub mod files;
pub mod manager;

pub use manager::PtyManager;
