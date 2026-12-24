//! Locate the cc_serve engine executable: explicit settings path first, then PATH.

use std::path::PathBuf;
use std::sync::OnceLock;

/// The engine path resolved via Tauri's resource resolver at startup
/// (BaseDirectory::Resource). Set once in `run()`'s setup hook; this is the
/// authoritative location of the bundled engine in an installed build.
static BUNDLED_ENGINE: OnceLock<Option<PathBuf>> = OnceLock::new();

/// Record the resource-resolved engine path. Called once from Tauri setup.
pub fn set_bundled_engine(path: Option<PathBuf>) {
    let _ = BUNDLED_ENGINE.set(path);
}

/// Resolve the cc_serve path. Priority:
/// 1. explicit path from settings (if it exists) — lets users override
/// 2. the engine BUNDLED with the app (PyInstaller folder shipped as a Tauri
///    resource next to the app exe) — the normal path for an installed build
/// 3. `cc_serve` / `cc_serve.exe` found on PATH
/// 4. common sibling venv locations relative to the running exe (dev convenience)
pub fn resolve_cc_serve(settings_path: Option<&str>) -> Option<PathBuf> {
    if let Some(p) = settings_path {
        let pb = PathBuf::from(p);
        if pb.is_file() {
            return Some(pb);
        }
    }
    if let Some(p) = bundled_engine() {
        return Some(p);
    }
    if let Some(p) = which_on_path("cc_serve") {
        return Some(p);
    }
    sibling_venv_guess()
}

/// Look for the engine bundled as a Tauri resource. Tauri places `resources/`
/// next to the app executable on Windows (NSIS/MSI install layout), so the
/// frozen PyInstaller folder lands at `<exe_dir>/resources/cc_serve/cc_serve.exe`.
/// We also check a couple of nearby layouts for robustness.
fn bundled_engine() -> Option<PathBuf> {
    // 1. authoritative: the path Tauri's resource resolver gave us at startup.
    if let Some(Some(p)) = BUNDLED_ENGINE.get() {
        if p.is_file() {
            return Some(p.clone());
        }
    }
    // 2. fallback: guess relative to the app exe (covers cases where setup
    //    hasn't run yet, or non-Tauri invocation during tests).
    let exe = std::env::current_exe().ok()?;
    let exe_dir = exe.parent()?;
    let name = if cfg!(windows) { "cc_serve.exe" } else { "cc_serve" };
    let candidates = [
        exe_dir.join("resources").join("cc_serve").join(name),
        exe_dir.join("cc_serve").join(name),
    ];
    for c in candidates {
        if c.is_file() {
            return Some(c);
        }
    }
    None
}

/// Best-effort: look for a `code-context/.venv/Scripts/cc_serve(.exe)` near the app.
/// Walks up from the current exe dir looking for a sibling `code-context` project.
/// This is only a convenience fallback; the real path is set in Settings.
fn sibling_venv_guess() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let rel = if cfg!(windows) {
        "code-context/.venv/Scripts/cc_serve.exe"
    } else {
        "code-context/.venv/bin/cc_serve"
    };
    let mut dir = exe.parent()?.to_path_buf();
    for _ in 0..8 {
        let candidate = dir.join(rel);
        if candidate.is_file() {
            return Some(candidate);
        }
        match dir.parent() {
            Some(p) => dir = p.to_path_buf(),
            None => break,
        }
    }
    None
}

fn which_on_path(name: &str) -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    let exe_names: Vec<String> = if cfg!(windows) {
        vec![format!("{name}.exe"), format!("{name}.cmd"), name.to_string()]
    } else {
        vec![name.to_string()]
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
