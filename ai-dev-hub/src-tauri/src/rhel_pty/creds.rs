//! Read and decrypt saved host profiles from `~/.rhel_mcp/hosts.json`.
//!
//! Mirrors `RHEL-MCP/rhel_mcp/credential_store.py` so the native SSH PTY
//! manager reuses the exact same saved hosts without needing Python or passing
//! plaintext secrets over IPC.

use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;

use fernet::Fernet;
use serde::Deserialize;

#[derive(Debug, Clone)]
pub struct HostProfile {
    pub alias: String,
    pub host: String,
    pub port: u16,
    pub username: String,
    pub password: Option<String>,
    pub key_path: Option<String>,
    pub key_data: Option<String>,
    pub passphrase: Option<String>,
}

#[derive(Debug, Deserialize)]
struct RawHostEntry {
    alias: String,
    host: String,
    #[serde(default = "default_port")]
    port: u16,
    username: String,
    #[serde(default)]
    enc_password: Option<String>,
    #[serde(default)]
    key_path: Option<String>,
    #[serde(default)]
    enc_key_data: Option<String>,
    #[serde(default)]
    enc_passphrase: Option<String>,
    #[serde(default)]
    is_active: bool,
}

fn default_port() -> u16 {
    22
}

/// Resolve the RHEL-MCP config directory, matching `CredentialStore.__init__`.
fn config_dir() -> Result<PathBuf, String> {
    if let Ok(env_dir) = std::env::var("RHEL_MCP_CONFIG_DIR") {
        let trimmed = env_dir.trim();
        if !trimmed.is_empty() {
            return Ok(expand_tilde(trimmed));
        }
    }
    let home = directories::BaseDirs::new()
        .map(|d| d.home_dir().to_path_buf())
        .or_else(|| std::env::var_os("USERPROFILE").map(PathBuf::from))
        .or_else(|| std::env::var_os("HOME").map(PathBuf::from))
        .ok_or_else(|| "Could not determine user home directory".to_string())?;
    Ok(home.join(".rhel_mcp"))
}

/// Expand leading `~/` or `~\\` to the user home directory.
pub fn expand_tilde(raw: &str) -> PathBuf {
    let trimmed = raw.trim();
    if trimmed == "~" {
        if let Some(home) = directories::BaseDirs::new() {
            return home.home_dir().to_path_buf();
        }
    } else if let Some(rest) = trimmed
        .strip_prefix("~/")
        .or_else(|| trimmed.strip_prefix("~\\"))
    {
        if let Some(home) = directories::BaseDirs::new() {
            return home.home_dir().join(rest);
        }
    }
    PathBuf::from(trimmed)
}

fn decrypt_opt(fernet: Option<&Fernet>, token: Option<&str>) -> Option<String> {
    let tok = token?.trim();
    if tok.is_empty() {
        return None;
    }
    let f = fernet?;
    let bytes = f.decrypt(tok).ok()?;
    String::from_utf8(bytes).ok()
}

/// Load a decrypted `HostProfile` by alias (or the active host if `alias` is `None`).
pub fn load_host(alias: Option<&str>) -> Result<HostProfile, String> {
    let dir = config_dir()?;
    let hosts_path = dir.join("hosts.json");
    if !hosts_path.is_file() {
        return Err(format!(
            "No saved RHEL hosts found at {}",
            hosts_path.display()
        ));
    }

    let raw_json = fs::read_to_string(&hosts_path)
        .map_err(|e| format!("Failed to read {}: {}", hosts_path.display(), e))?;
    let map: HashMap<String, RawHostEntry> = serde_json::from_str(&raw_json)
        .map_err(|e| format!("Failed to parse {}: {}", hosts_path.display(), e))?;

    if map.is_empty() {
        return Err("No saved RHEL hosts configured.".into());
    }

    let target = if let Some(a) = alias.map(str::trim).filter(|s| !s.is_empty()) {
        map.get(a)
            .ok_or_else(|| format!("RHEL host alias '{}' not found.", a))?
    } else {
        map.values()
            .find(|e| e.is_active)
            .or_else(|| map.values().next())
            .ok_or_else(|| "No saved RHEL hosts configured.".to_string())?
    };

    let key_path = dir.join(".secret.key");
    let fernet = if key_path.is_file() {
        let key_str = fs::read_to_string(&key_path)
            .map_err(|e| format!("Failed to read {}: {}", key_path.display(), e))?;
        Some(
            Fernet::new(key_str.trim())
                .ok_or_else(|| "Invalid Fernet key in .secret.key".to_string())?,
        )
    } else {
        None
    };

    Ok(HostProfile {
        alias: target.alias.clone(),
        host: target.host.clone(),
        port: target.port,
        username: target.username.clone(),
        password: decrypt_opt(fernet.as_ref(), target.enc_password.as_deref()),
        key_path: target.key_path.clone(),
        key_data: decrypt_opt(fernet.as_ref(), target.enc_key_data.as_deref()),
        passphrase: decrypt_opt(fernet.as_ref(), target.enc_passphrase.as_deref()),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fernet_roundtrip_matches_python_spec() {
        let key = Fernet::generate_key();
        let f = Fernet::new(&key).expect("fernet key");
        let enc = f.encrypt(b"s3cr3t-pass!");
        assert_eq!(decrypt_opt(Some(&f), Some(&enc)).as_deref(), Some("s3cr3t-pass!"));
        assert_eq!(decrypt_opt(Some(&f), None), None);
        assert_eq!(decrypt_opt(None, Some(&enc)), None);
    }
}
