//! Locate the Log Reader (mcp-log-reader) MCP server executable / python interpreter.
//!
//! The mcp-log-reader server ships bundled with the installed app as a frozen,
//! self-contained PyInstaller one-folder exe (mirroring how `cc_serve`, the RHEL,
//! DB, Windows, and Memory servers are bundled). An installed build therefore
//! needs NO Python on the target machine. For development (`cargo run` without
//! the bundled resource) we fall back to launching `python -m
//! mcp_log_reader.server` from an interpreter resolved out of settings.
//!
//! Resolution order (see `resolve_logreader_launch`):
//! 1. the frozen `mcp_log_reader.exe` BUNDLED with the app (Tauri resource) —
//!    the normal path for an installed build. Launched with EMPTY args.
//! 2. explicit `python_path` from settings, if it exists — a direct override.
//! 3. the venv python derived from a configured mcp-log-reader `project_dir`.
//! 4. `python` / `python3` found on PATH.

use std::path::PathBuf;
use std::sync::OnceLock;

/// The frozen Log Reader exe path resolved via Tauri's resource resolver at
/// startup. Independent of every other engine's bundled path.
static BUNDLED_LOGREADER: OnceLock<Option<PathBuf>> = OnceLock::new();

/// Record the resource-resolved Log Reader exe path. Called once from Tauri setup.
pub fn set_bundled_logreader(path: Option<PathBuf>) {
    let _ = BUNDLED_LOGREADER.set(path);
}

/// Resolve how to launch the Log Reader MCP server. The bundled frozen exe wins
/// first; otherwise fall back to a resolved python interpreter. Returns
/// `(exe, is_frozen)`:
/// - `is_frozen == true`  -> `exe` is the self-contained frozen server; launch
///   it with EMPTY args.
/// - `is_frozen == false` -> `exe` is a python interpreter; launch it with
///   `-m <module>`.
pub fn resolve_logreader_launch(
    python_path: Option<&str>,
    project_dir: Option<&str>,
) -> Option<(PathBuf, bool)> {
    // 1. bundled frozen exe — the installed-build path, no Python required.
    if let Some(p) = bundled_logreader() {
        return Some((p, true));
    }
    // 2-4. dev/python fallback (explicit override -> project venv -> PATH).
    resolve_logreader_python(python_path, project_dir).map(|p| (p, false))
}

fn bundled_logreader() -> Option<PathBuf> {
    // 1. authoritative: the path Tauri's resource resolver gave us at startup.
    if let Some(Some(p)) = BUNDLED_LOGREADER.get() {
        if p.is_file() {
            return Some(p.clone());
        }
    }
    // 2. fallback: guess relative to the app exe.
    let exe = std::env::current_exe().ok()?;
    let exe_dir = exe.parent()?;
    let name = if cfg!(windows) {
        "mcp_log_reader.exe"
    } else {
        "mcp_log_reader"
    };
    let candidates = [
        exe_dir.join("resources").join("mcp_log_reader").join(name),
        exe_dir.join("mcp_log_reader").join(name),
    ];
    for c in candidates {
        if c.is_file() {
            return Some(c);
        }
    }
    None
}

/// Resolve the python interpreter for the Log Reader MCP server (dev fallback).
pub fn resolve_logreader_python(
    python_path: Option<&str>,
    project_dir: Option<&str>,
) -> Option<PathBuf> {
    // 1. explicit interpreter override.
    if let Some(p) = python_path {
        let pb = PathBuf::from(p);
        if pb.is_file() {
            return Some(pb);
        }
    }
    // 2. venv python derived from the configured project directory.
    if let Some(dir) = project_dir {
        if let Some(p) = venv_python_in(dir) {
            return Some(p);
        }
    }
    // 3. python on PATH.
    python_on_path()
}

fn venv_python_in(project_dir: &str) -> Option<PathBuf> {
    let base = PathBuf::from(project_dir);
    let rel = if cfg!(windows) {
        [".venv", "Scripts", "python.exe"]
    } else {
        [".venv", "bin", "python"]
    };
    let candidate = rel.iter().fold(base, |p, seg| p.join(seg));
    candidate.is_file().then_some(candidate)
}

fn python_on_path() -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    let exe_names: Vec<String> = if cfg!(windows) {
        vec!["python.exe".into(), "python3.exe".into(), "python".into()]
    } else {
        vec!["python3".into(), "python".into()]
    };
    for dir in std::env::split_paths(&path_var) {
        for exe in &exe_names {
            let candidate = dir.join(exe);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolve_logreader_launch_falls_back_to_python_override() {
        let me = std::env::current_exe().expect("current_exe");
        let path_str = me.to_string_lossy().to_string();
        let (exe, is_frozen) = resolve_logreader_launch(Some(&path_str), None)
            .expect("explicit python_path should resolve");
        assert!(!is_frozen);
        assert_eq!(exe, me);
    }

    #[test]
    fn resolve_logreader_python_prefers_explicit_override() {
        let me = std::env::current_exe().expect("current_exe");
        let path_str = me.to_string_lossy().to_string();
        let resolved =
            resolve_logreader_python(Some(&path_str), None).expect("override resolves");
        assert_eq!(resolved, me);
    }
}
