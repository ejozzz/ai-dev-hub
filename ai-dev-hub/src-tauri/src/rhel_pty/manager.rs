//! Async SSH PTY session manager powered by `russh`.
//!
//! Each open terminal tab gets an independent SSH connection + `xterm-256color`
//! PTY shell channel. Output bytes stream over Tauri events (`rhel-pty-data`)
//! as base64; closure notifies `rhel-pty-closed`.

use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use russh::client::{self, KeyboardInteractiveAuthResponse};
use russh::keys::{decode_secret_key, load_secret_key, PrivateKeyWithHashAlg, PublicKeyOrCertificate};
use russh::{ChannelMsg, Disconnect};
use serde::Serialize;
use tauri::{AppHandle, Emitter};
use tokio::sync::{mpsc, Mutex};

use crate::rhel_pty::creds::{expand_tilde, load_host, HostProfile};

pub const EVENT_PTY_DATA: &str = "rhel-pty-data";
pub const EVENT_PTY_CLOSED: &str = "rhel-pty-closed";

#[derive(Debug, Clone, Serialize)]
pub struct PtyDataPayload {
    pub session_id: String,
    pub data: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct PtyClosedPayload {
    pub session_id: String,
    pub exit_code: Option<u32>,
    pub reason: String,
}

enum PtyCmd {
    Input(Vec<u8>),
    Resize { cols: u32, rows: u32 },
    Close,
}

struct SessionEntry {
    alias: String,
    tx: mpsc::Sender<PtyCmd>,
}

struct SshClientHandler;

impl client::Handler for SshClientHandler {
    type Error = russh::Error;

    async fn check_server_key(
        &mut self,
        _server_public_key: &PublicKeyOrCertificate,
    ) -> Result<bool, Self::Error> {
        // Matches Paramiko AutoAddPolicy() used by RHEL-MCP.
        Ok(true)
    }
}

/// Manages concurrent interactive SSH PTY sessions.
pub struct PtyManager {
    seq: AtomicU64,
    sessions: Arc<Mutex<HashMap<String, SessionEntry>>>,
}

impl Default for PtyManager {
    fn default() -> Self {
        Self::new()
    }
}

impl PtyManager {
    pub fn new() -> Self {
        Self {
            seq: AtomicU64::new(1),
            sessions: Arc::new(Mutex::new(HashMap::new())),
        }
    }

    /// Open a new interactive SSH shell with an `xterm-256color` PTY.
    pub async fn open_session(
        &self,
        app: AppHandle,
        alias: Option<String>,
        cols: u16,
        rows: u16,
    ) -> Result<String, String> {
        let profile = load_host(alias.as_deref())?;
        let cols = cols.max(20) as u32;
        let rows = rows.max(5) as u32;

        let mut config = client::Config::default();
        config.inactivity_timeout = None;
        config.keepalive_interval = Some(Duration::from_secs(30));
        config.keepalive_max = 3;
        let config = Arc::new(config);

        let addr = (profile.host.as_str(), profile.port);
        let mut handle = tokio::time::timeout(
            Duration::from_secs(15),
            client::connect(config, addr, SshClientHandler),
        )
        .await
        .map_err(|_| {
            format!(
                "SSH connection to {}:{} timed out after 15s",
                profile.host, profile.port
            )
        })?
        .map_err(|e| format!("SSH connect failed ({}:{}): {}", profile.host, profile.port, e))?;

        authenticate(&mut handle, &profile).await?;

        let channel = handle
            .channel_open_session()
            .await
            .map_err(|e| format!("Failed to open SSH session channel: {}", e))?;

        channel
            .request_pty(false, "xterm-256color", cols, rows, 0, 0, &[])
            .await
            .map_err(|e| format!("Failed to allocate PTY: {}", e))?;

        channel
            .request_shell(false)
            .await
            .map_err(|e| format!("Failed to start remote shell: {}", e))?;

        let session_id = format!("pty-{}", self.seq.fetch_add(1, Ordering::Relaxed));
        let (tx, mut rx) = mpsc::channel::<PtyCmd>(128);

        {
            let mut map = self.sessions.lock().await;
            map.insert(
                session_id.clone(),
                SessionEntry {
                    alias: profile.alias.clone(),
                    tx,
                },
            );
        }

        let sessions_ref = Arc::clone(&self.sessions);
        let sid = session_id.clone();

        tokio::spawn(async move {
            let (mut read_half, write_half) = channel.split();
            let mut exit_code: Option<u32> = None;
            let reason;

            loop {
                tokio::select! {
                    maybe_cmd = rx.recv() => {
                        match maybe_cmd {
                            Some(PtyCmd::Input(bytes)) => {
                                if write_half.data(&bytes[..]).await.is_err() {
                                    reason = "write failed".into();
                                    break;
                                }
                            }
                            Some(PtyCmd::Resize { cols, rows }) => {
                                let _ = write_half.window_change(cols, rows, 0, 0).await;
                            }
                            Some(PtyCmd::Close) | None => {
                                reason = "disconnected".into();
                                let _ = write_half.eof().await;
                                let _ = write_half.close().await;
                                break;
                            }
                        }
                    }
                    msg = read_half.wait() => {
                        match msg {
                            Some(ChannelMsg::Data { data }) => {
                                let _ = app.emit(
                                    EVENT_PTY_DATA,
                                    PtyDataPayload {
                                        session_id: sid.clone(),
                                        data: B64.encode(data.as_ref()),
                                    },
                                );
                            }
                            Some(ChannelMsg::ExtendedData { data, .. }) => {
                                let _ = app.emit(
                                    EVENT_PTY_DATA,
                                    PtyDataPayload {
                                        session_id: sid.clone(),
                                        data: B64.encode(data.as_ref()),
                                    },
                                );
                            }
                            Some(ChannelMsg::ExitStatus { exit_status }) => {
                                exit_code = Some(exit_status);
                            }
                            Some(ChannelMsg::Eof) | Some(ChannelMsg::Close) => {
                                reason = "remote closed".into();
                                break;
                            }
                            None => {
                                reason = "stream ended".into();
                                break;
                            }
                            _ => {}
                        }
                    }
                }
            }

            let _ = handle
                .disconnect(Disconnect::ByApplication, "closed", "en")
                .await;

            {
                let mut map = sessions_ref.lock().await;
                map.remove(&sid);
            }

            let _ = app.emit(
                EVENT_PTY_CLOSED,
                PtyClosedPayload {
                    session_id: sid,
                    exit_code,
                    reason,
                },
            );
        });

        Ok(session_id)
    }

    /// Write raw bytes (decoded from base64) to an active PTY session.
    pub async fn write(&self, session_id: &str, data_b64: &str) -> Result<(), String> {
        let bytes = B64
            .decode(data_b64)
            .map_err(|e| format!("Invalid base64 input: {}", e))?;
        let tx = {
            let map = self.sessions.lock().await;
            map.get(session_id)
                .map(|s| s.tx.clone())
                .ok_or_else(|| format!("PTY session '{}' not found or closed", session_id))?
        };
        tx.send(PtyCmd::Input(bytes))
            .await
            .map_err(|_| "PTY session is already closed".to_string())
    }

    /// Notify the remote PTY of a terminal resize.
    pub async fn resize(&self, session_id: &str, cols: u16, rows: u16) -> Result<(), String> {
        let tx = {
            let map = self.sessions.lock().await;
            map.get(session_id)
                .map(|s| s.tx.clone())
                .ok_or_else(|| format!("PTY session '{}' not found or closed", session_id))?
        };
        tx.send(PtyCmd::Resize {
            cols: cols.max(20) as u32,
            rows: rows.max(5) as u32,
        })
        .await
        .map_err(|_| "PTY session is already closed".to_string())
    }

    /// Close a specific PTY session cleanly.
    pub async fn close(&self, session_id: &str) -> Result<(), String> {
        let tx = {
            let mut map = self.sessions.lock().await;
            map.remove(session_id).map(|s| s.tx)
        };
        if let Some(tx) = tx {
            let _ = tx.send(PtyCmd::Close).await;
        }
        Ok(())
    }

    /// Close all active PTY sessions matching `alias`, or all sessions if `None`.
    pub async fn close_for_alias(&self, alias: Option<&str>) {
        let txs: Vec<mpsc::Sender<PtyCmd>> = {
            let mut map = self.sessions.lock().await;
            let keys: Vec<String> = match alias {
                Some(a) => map
                    .iter()
                    .filter(|(_, s)| s.alias == a)
                    .map(|(k, _)| k.clone())
                    .collect(),
                None => map.keys().cloned().collect(),
            };
            keys.into_iter()
                .filter_map(|k| map.remove(&k).map(|s| s.tx))
                .collect()
        };
        for tx in txs {
            let _ = tx.send(PtyCmd::Close).await;
        }
    }
}

pub(crate) async fn authenticate<H: client::Handler>(
    handle: &mut client::Handle<H>,
    profile: &HostProfile,
) -> Result<(), String> {
    let user = profile.username.clone();
    let pass = profile.passphrase.as_deref();

    // 1. Private key auth (raw key_data or key_path)
    if let Some(raw_key) = profile.key_data.as_deref().filter(|s| !s.trim().is_empty()) {
        let key = decode_secret_key(raw_key, pass)
            .map_err(|e| format!("Failed to parse private key data: {}", e))?;
        let hash_alg = if key.algorithm().is_rsa() {
            handle
                .best_supported_rsa_hash()
                .await
                .ok()
                .flatten()
                .flatten()
        } else {
            None
        };
        let res = handle
            .authenticate_publickey(user.clone(), PrivateKeyWithHashAlg::new(Arc::new(key), hash_alg))
            .await
            .map_err(|e| format!("Public key auth error: {}", e))?;
        if res.success() {
            return Ok(());
        }
        return Err(format!("Public key authentication rejected for {}", user));
    }

    if let Some(kp) = profile.key_path.as_deref().filter(|s| !s.trim().is_empty()) {
        let expanded = expand_tilde(kp);
        let key = load_secret_key(&expanded, pass)
            .map_err(|e| format!("Failed to load key {}: {}", expanded.display(), e))?;
        let hash_alg = if key.algorithm().is_rsa() {
            handle
                .best_supported_rsa_hash()
                .await
                .ok()
                .flatten()
                .flatten()
        } else {
            None
        };
        let res = handle
            .authenticate_publickey(user.clone(), PrivateKeyWithHashAlg::new(Arc::new(key), hash_alg))
            .await
            .map_err(|e| format!("Public key auth error: {}", e))?;
        if res.success() {
            return Ok(());
        }
        return Err(format!("Public key authentication rejected for {}", user));
    }

    // 2. Password auth (with PAM keyboard-interactive fallback)
    if let Some(password) = profile.password.as_deref() {
        let res = handle
            .authenticate_password(user.clone(), password.to_string())
            .await
            .map_err(|e| format!("Password auth error: {}", e))?;
        if res.success() {
            return Ok(());
        }

        // Fallback to keyboard-interactive (common on RHEL/PAM/SSSD).
        let mut ki = handle
            .authenticate_keyboard_interactive_start(user.clone(), None::<String>)
            .await
            .map_err(|e| format!("Keyboard-interactive auth error: {}", e))?;
        for _ in 0..4 {
            match ki {
                KeyboardInteractiveAuthResponse::Success => return Ok(()),
                KeyboardInteractiveAuthResponse::Failure { .. } => break,
                KeyboardInteractiveAuthResponse::InfoRequest { prompts, .. } => {
                    let responses = prompts.iter().map(|_| password.to_string()).collect();
                    ki = handle
                        .authenticate_keyboard_interactive_respond(responses)
                        .await
                        .map_err(|e| format!("Keyboard-interactive reply error: {}", e))?;
                }
            }
        }
        return Err(format!(
            "Authentication failed for {}@{} (password / keyboard-interactive rejected)",
            user, profile.host
        ));
    }

    // 3. No credentials saved — attempt `none` auth.
    let res = handle
        .authenticate_none(user.clone())
        .await
        .map_err(|e| format!("SSH auth error: {}", e))?;
    if res.success() {
        return Ok(());
    }
    Err(format!(
        "No password or SSH key configured for host '{}'",
        profile.alias
    ))
}
