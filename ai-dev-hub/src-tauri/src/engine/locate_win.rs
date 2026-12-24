//! Locate the Windows Server (winserver-connector) MCP server executable /
//! python interpreter.
//!
//! The winserver-connector MCP server ships bundled with the installed app as a
//! frozen, self-contained PyInstaller one-folder exe (mirroring how `cc_serve`,
//! the RHEL server, and the db-connector server are bundled). An installed build
//! therefore needs NO Python on the target machine. For development (`cargo run`
//! without the bundled resource) we fall back to launching
//! `python -m winserver_connector.server` from an interpreter resolved out of
//! settings. This mirrors `locate_db::resolve_db_launch`'s bundled-first strategy
//! rather than embedding any machine-specific absolute path.
//!
//! Resolution order (see `resolve_win_launch`):
//! 1. the frozen `winserver_connector_server.exe` BUNDLED with the app (Tauri
//!    resource) — the normal path for an installed build. Launched with EMPTY
//!    args.
//! 2. explicit `python_path` from settings, if it exists — a direct override.
//! 3. the venv python derived from a configured winserver-connector `project_dir`
//!    (`<project_dir>/.venv/Scripts/python.exe` on Windows, `.venv/bin/python`
//!    elsewhere) — the analog of code-context's sibling-venv guess.
//! 4. `python` / `python3` found on PATH — relies on `winserver_connector` being
//!    importable from that interpreter (the analog of code-context's PATH
//!    fallback).
//!
//! The python chain (2-4) returns `None` if nothing resolves, so the caller
//! surfaces a clear "configure the Windows MCP location" error instead of
//! spawning a bogus path.

use std::path::PathBuf;
use std::sync::OnceLock;

/// The frozen Windows exe path resolved via Tauri's resource resolver at startup
/// (BaseDirectory::Resource). Set once in `run()`'s setup hook; this is the
/// authoritative location of the bundled Windows engine in an installed build.
/// Independent of `locate::BUNDLED_ENGINE` (code-context),
/// `locate_rhel::BUNDLED_RHEL` (RHEL), and `locate_db::BUNDLED_DB` (DB).
static BUNDLED_WIN: OnceLock<Option<PathBuf>> = OnceLock::new();

/// Record the resource-resolved Windows exe path. Called once from Tauri setup.
pub fn set_bundled_win(path: Option<PathBuf>) {
    let _ = BUNDLED_WIN.set(path);
}

/// Resolve how to launch the Windows MCP server. The bundled frozen exe wins
/// first; otherwise fall back to a resolved python interpreter. Returns
/// `(exe, is_frozen)`:
/// - `is_frozen == true`  -> `exe` is the self-contained frozen server; launch
///   it with EMPTY args.
/// - `is_frozen == false` -> `exe` is a python interpreter; launch it with
///   `-m <module>`.
///
/// Returns `None` only when neither the bundled exe nor any python interpreter
/// resolves, so the caller can surface a clear configuration error.
pub fn resolve_win_launch(
    python_path: Option<&str>,
    project_dir: Option<&str>,
) -> Option<(PathBuf, bool)> {
    // 1. bundled frozen exe — the installed-build path, no Python required.
    if let Some(p) = bundled_win() {
        return Some((p, true));
    }
    // 2-4. dev/python fallback (explicit override -> project venv -> PATH).
    resolve_win_python(python_path, project_dir).map(|p| (p, false))
}

/// Look for the frozen Windows server bundled as a Tauri resource. Tauri places
/// `resources/` next to the app executable on Windows (NSIS/MSI install
/// layout), so the frozen PyInstaller folder lands at
/// `<exe_dir>/resources/winserver_connector/winserver_connector_server.exe`.
/// Mirrors `locate_db::bundled_db`.
fn bundled_win() -> Option<PathBuf> {
    // 1. authoritative: the path Tauri's resource resolver gave us at startup.
    if let Some(Some(p)) = BUNDLED_WIN.get() {
        if p.is_file() {
            return Some(p.clone());
        }
    }
    // 2. fallback: guess relative to the app exe (covers cases where setup
    //    hasn't run yet, or non-Tauri invocation during tests).
    let exe = std::env::current_exe().ok()?;
    let exe_dir = exe.parent()?;
    let name = if cfg!(windows) {
        "winserver_connector_server.exe"
    } else {
        "winserver_connector_server"
    };
    let candidates = [
        exe_dir
            .join("resources")
            .join("winserver_connector")
            .join(name),
        exe_dir.join("winserver_connector").join(name),
    ];
    for c in candidates {
        if c.is_file() {
            return Some(c);
        }
    }
    None
}

/// Resolve the python interpreter for the Windows MCP server (dev fallback). See
/// module docs for the priority order. `python_path` and `project_dir` both come
/// from settings and are optional overrides.
pub fn resolve_win_python(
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
    // 2. venv python derived from the configured winserver-connector project dir.
    if let Some(dir) = project_dir {
        if let Some(p) = venv_python_in(dir) {
            return Some(p);
        }
    }
    // 3. python on PATH (winserver_connector must be importable from it).
    python_on_path()
}

/// Derive the venv interpreter under a project directory, if it exists.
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

/// Find `python` / `python3` on PATH. Mirrors `locate::which_on_path`.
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
    fn resolve_win_launch_falls_back_to_python_override() {
        // With no bundled exe resolvable in the test environment, an explicit
        // python_path that points at a real file must resolve as the (non-frozen)
        // python interpreter. We use the current test exe as a stand-in "file".
        let me = std::env::current_exe().expect("current_exe");
        let path_str = me.to_string_lossy().to_string();
        let (exe, is_frozen) = resolve_win_launch(Some(&path_str), None)
            .expect("explicit python_path should resolve");
        // The bundled exe is not present in the test tree, so the override wins
        // and it is launched as python (is_frozen == false).
        assert!(!is_frozen);
        assert_eq!(exe, me);
    }

    #[test]
    fn resolve_win_python_prefers_explicit_override() {
        let me = std::env::current_exe().expect("current_exe");
        let path_str = me.to_string_lossy().to_string();
        let resolved = resolve_win_python(Some(&path_str), None).expect("override resolves");
        assert_eq!(resolved, me);
    }
}
