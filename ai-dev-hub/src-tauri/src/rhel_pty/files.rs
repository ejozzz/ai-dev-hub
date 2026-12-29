//! Binary-safe remote file read/write helpers over `russh` exec channels.
//!
//! Uses direct stdin/stdout streaming (never shell-interpolating file contents)
//! and preserves existing inode/permissions/SELinux labels when overwriting.

use std::sync::Arc;
use std::time::Duration;

use russh::client;
use russh::keys::PublicKeyOrCertificate;
use russh::{ChannelMsg, Disconnect};
use serde::Serialize;

use crate::rhel_pty::creds::load_host;
use crate::rhel_pty::manager::authenticate;

const DEFAULT_MAX_BYTES: u64 = 2 * 1024 * 1024; // 2 MiB
const HARD_MAX_BYTES: u64 = 10 * 1024 * 1024; // 10 MiB

#[derive(Debug, Clone, Serialize)]
pub struct RemoteFileContent {
    pub path: String,
    pub content: String,
    pub size: u64,
    pub truncated: bool,
    pub tail_mode: bool,
    pub is_binary: bool,
    pub permissions: String,
    pub owner: String,
}

struct ExecHandler;

impl client::Handler for ExecHandler {
    type Error = russh::Error;

    async fn check_server_key(
        &mut self,
        _server_public_key: &PublicKeyOrCertificate,
    ) -> Result<bool, Self::Error> {
        Ok(true)
    }
}

fn shell_quote(s: &str) -> String {
    format!("'{}'", s.replace('\'', "'\\''"))
}

fn validate_path(path: &str) -> Result<String, String> {
    let trimmed = path.trim();
    if trimmed.is_empty() {
        return Err("File path is empty.".into());
    }
    if trimmed.contains('\0') || trimmed.contains('\r') || trimmed.contains('\n') {
        return Err("File path contains invalid control characters.".into());
    }
    Ok(trimmed.to_string())
}

async fn connect_and_auth(alias: Option<&str>) -> Result<client::Handle<ExecHandler>, String> {
    let profile = load_host(alias)?;
    let mut config = client::Config::default();
    config.inactivity_timeout = Some(Duration::from_secs(30));
    let config = Arc::new(config);

    let addr = (profile.host.as_str(), profile.port);
    let mut handle = tokio::time::timeout(
        Duration::from_secs(15),
        client::connect(config, addr, ExecHandler),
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
    Ok(handle)
}

async fn run_exec(
    handle: &client::Handle<ExecHandler>,
    cmd: &str,
    stdin_bytes: Option<&[u8]>,
    timeout_secs: u64,
) -> Result<(Option<u32>, Vec<u8>, Vec<u8>), String> {
    let mut channel = handle
        .channel_open_session()
        .await
        .map_err(|e| format!("Failed to open SSH channel: {}", e))?;

    channel
        .exec(true, cmd)
        .await
        .map_err(|e| format!("Failed to execute remote command: {}", e))?;

    if let Some(data) = stdin_bytes {
        // Stream in 32 KiB chunks to stay well under SSH packet limits.
        for chunk in data.chunks(32 * 1024) {
            channel
                .data(chunk)
                .await
                .map_err(|e| format!("Failed to send file data: {}", e))?;
        }
        channel
            .eof()
            .await
            .map_err(|e| format!("Failed to send EOF: {}", e))?;
    }

    let mut stdout = Vec::new();
    let mut stderr = Vec::new();
    let mut exit_code = None;

    let read_fut = async {
        while let Some(msg) = channel.wait().await {
            match msg {
                ChannelMsg::Data { data } => stdout.extend_from_slice(data.as_ref()),
                ChannelMsg::ExtendedData { data, ext } => {
                    if ext == 1 {
                        stderr.extend_from_slice(data.as_ref());
                    }
                }
                ChannelMsg::ExitStatus { exit_status } => exit_code = Some(exit_status),
                ChannelMsg::Close => break,
                _ => {}
            }
        }
    };

    tokio::time::timeout(Duration::from_secs(timeout_secs), read_fut)
        .await
        .map_err(|_| format!("Remote file operation timed out after {}s", timeout_secs))?;

    Ok((exit_code, stdout, stderr))
}

/// Read a remote file over SSH. If the file exceeds `max_bytes`, automatically
/// switches to `tail_mode` and returns the last `tail_bytes` (200 KiB) read-only.
pub async fn read_remote_file(
    alias: Option<String>,
    path: String,
    max_bytes: Option<u64>,
) -> Result<RemoteFileContent, String> {
    let path = validate_path(&path)?;
    let limit = max_bytes.unwrap_or(DEFAULT_MAX_BYTES).clamp(1024, HARD_MAX_BYTES);
    let qpath = shell_quote(&path);

    let handle = connect_and_auth(alias.as_deref()).await?;

    let result = async {
        // Fetch metadata (size, mode, owner:group) and verify it is a readable file.
        let stat_cmd = format!(
            "if [ -d {q} ]; then echo __IS_DIR__; exit 2; fi; stat -Lc '%s\t%a\t%U:%G' -- {q}",
            q = qpath
        );
        let (code, stat_out, stat_err) = run_exec(&handle, &stat_cmd, None, 15).await?;
        let stat_str = String::from_utf8_lossy(&stat_out).trim().to_string();
        if stat_str == "__IS_DIR__" {
            return Err(format!("'{}' is a directory.", path));
        }
        if code != Some(0) {
            let err = String::from_utf8_lossy(&stat_err).trim().to_string();
            return Err(if err.is_empty() {
                format!("Cannot stat '{}'", path)
            } else {
                err
            });
        }

        let parts: Vec<&str> = stat_str.split('\t').collect();
        let size = parts.first().and_then(|s| s.parse::<u64>().ok()).unwrap_or(0);
        let permissions = parts.get(1).copied().unwrap_or("").to_string();
        let owner = parts.get(2).copied().unwrap_or("").to_string();

        let (tail_mode, truncated, read_cmd) = if size > limit {
            let tail_cap = 200 * 1024u64; // last 200 KiB for large logs
            (true, true, format!("tail -c {} -- {}", tail_cap, qpath))
        } else {
            (false, false, format!("cat -- {}", qpath))
        };

        let (rc, data, err_bytes) = run_exec(&handle, &read_cmd, None, 30).await?;
        if rc != Some(0) {
            let err = String::from_utf8_lossy(&err_bytes).trim().to_string();
            return Err(if err.is_empty() {
                format!("Failed to read '{}' (exit {:?})", path, rc)
            } else {
                err
            });
        }

        // Detect binary files by inspecting for NUL bytes in the first 8 KiB.
        let sample = &data[..data.len().min(8192)];
        let is_binary = sample.contains(&0u8);
        let content = if is_binary {
            String::new()
        } else {
            String::from_utf8_lossy(&data).into_owned()
        };

        Ok(RemoteFileContent {
            path,
            content,
            size,
            truncated,
            tail_mode,
            is_binary,
            permissions,
            owner,
        })
    }
    .await;

    let _ = handle
        .disconnect(Disconnect::ByApplication, "done", "en")
        .await;

    result
}

/// Write UTF-8 text content back to a remote file over SSH via stdin.
/// Uses `cat > '<path>'` so existing inode, mode, owner, and SELinux context
/// are preserved on RHEL.
pub async fn write_remote_file(
    alias: Option<String>,
    path: String,
    content: String,
) -> Result<u64, String> {
    let path = validate_path(&path)?;
    let bytes = content.as_bytes();
    if bytes.len() as u64 > HARD_MAX_BYTES {
        return Err(format!(
            "File is too large to save ({} bytes; max {} bytes).",
            bytes.len(),
            HARD_MAX_BYTES
        ));
    }
    let qpath = shell_quote(&path);

    let handle = connect_and_auth(alias.as_deref()).await?;
    let cmd = format!("cat > {}", qpath);
    let res = run_exec(&handle, &cmd, Some(bytes), 30).await;

    let _ = handle
        .disconnect(Disconnect::ByApplication, "done", "en")
        .await;

    let (rc, _out, err_bytes) = res?;
    if rc != Some(0) {
        let err = String::from_utf8_lossy(&err_bytes).trim().to_string();
        return Err(if err.is_empty() {
            format!("Failed to save '{}' (exit {:?})", path, rc)
        } else {
            err
        });
    }

    Ok(bytes.len() as u64)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shell_quote_escapes_single_quotes() {
        assert_eq!(shell_quote("/tmp/a'b c.txt"), "'/tmp/a'\\''b c.txt'");
    }

    #[test]
    fn validate_path_rejects_control_chars() {
        assert!(validate_path("").is_err());
        assert!(validate_path("/tmp/a\nb").is_err());
        assert!(validate_path("/tmp/a\0b").is_err());
        assert_eq!(validate_path("/etc/hosts").unwrap(), "/etc/hosts");
    }
}
