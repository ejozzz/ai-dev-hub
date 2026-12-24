//! GitLab token storage + auto-detection.
//!
//! The token is a secret and is NEVER written to settings.json or logs. It lives
//! in the OS keychain (Windows Credential Manager via the `keyring` crate).
//!
//! Resolution order (auto-detect), highest priority first:
//!   1. keychain — a token the user saved in this module's Settings.
//!   2. env      — GITLAB_TOKEN / GITLAB_PERSONAL_ACCESS_TOKEN in the environment.
//!   3. mcp      — a token found in the GitLab MCP config the app already knows.
//! (mcp discovery is best-effort and may be a no-op until we wire the MCP config
//!  path in; the interface is here so the UI can already say "reuse existing".)

const KEYRING_SERVICE: &str = "com.ejozzz.aidevhub.gitlab";
const KEYRING_USER: &str = "personal_access_token";

/// Where a resolved token came from — surfaced to the UI (never the token itself).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TokenSource {
    Keychain,
    Env,
    Mcp,
    None,
}

impl TokenSource {
    pub fn as_str(&self) -> &'static str {
        match self {
            TokenSource::Keychain => "keychain",
            TokenSource::Env => "env",
            TokenSource::Mcp => "mcp",
            TokenSource::None => "none",
        }
    }
}

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new(KEYRING_SERVICE, KEYRING_USER).map_err(|e| e.to_string())
}

/// Store (or overwrite) the module token in the OS keychain.
pub fn save_token(token: &str) -> Result<(), String> {
    entry()?.set_password(token).map_err(|e| e.to_string())
}

/// Remove the module token from the keychain (no error if absent).
pub fn clear_token() -> Result<(), String> {
    match entry()?.delete_password() {
        Ok(()) => Ok(()),
        Err(keyring::Error::NoEntry) => Ok(()),
        Err(e) => Err(e.to_string()),
    }
}

/// Read the token saved in the keychain, if any.
fn keychain_token() -> Option<String> {
    match entry().ok()?.get_password() {
        Ok(t) if !t.trim().is_empty() => Some(t),
        _ => None,
    }
}

/// Read a token from the environment, if set.
fn env_token() -> Option<String> {
    for key in ["GITLAB_TOKEN", "GITLAB_PERSONAL_ACCESS_TOKEN"] {
        if let Ok(v) = std::env::var(key) {
            if !v.trim().is_empty() {
                return Some(v);
            }
        }
    }
    None
}

/// Best-effort token from a known GitLab MCP config. Placeholder for G0 — returns
/// None until the MCP config path is wired in (kept so the resolution order and UI
/// messaging are already correct).
fn mcp_token() -> Option<String> {
    None
}

/// Resolve the active token and report where it came from. Never logs the value.
pub fn resolve_token() -> (Option<String>, TokenSource) {
    if let Some(t) = keychain_token() {
        return (Some(t), TokenSource::Keychain);
    }
    if let Some(t) = env_token() {
        return (Some(t), TokenSource::Env);
    }
    if let Some(t) = mcp_token() {
        return (Some(t), TokenSource::Mcp);
    }
    (None, TokenSource::None)
}

/// Whether any token is available (without exposing it).
pub fn has_token() -> bool {
    resolve_token().0.is_some()
}
