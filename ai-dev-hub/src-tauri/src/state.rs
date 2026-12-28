//! Shared application state, managed by Tauri and accessed from commands.

use tokio::sync::Mutex;

use crate::engine::Supervisor;
use crate::rhel_pty::PtyManager;

pub struct AppState {
    pub supervisor: Mutex<Supervisor>,
    /// Fully independent RHEL managed-engine supervisor. Owns its own child
    /// process; no rhel_* command locks `supervisor` and vice versa.
    pub rhel_supervisor: Mutex<Supervisor>,
    /// Fully independent DB (db-connector) managed-engine supervisor. Owns its
    /// own child process; no db_* command locks `supervisor` or
    /// `rhel_supervisor` and vice versa.
    pub db_supervisor: Mutex<Supervisor>,
    /// Fully independent Windows Server (winserver-connector) managed-engine
    /// supervisor. Owns its own child process; EVERY `win_*` command locks ONLY
    /// `win_supervisor` and no other engine's command ever touches it. No
    /// `win_*` command locks `supervisor`, `rhel_supervisor`, or `db_supervisor`
    /// and vice versa.
    pub win_supervisor: Mutex<Supervisor>,
    /// Fully independent Memory (mcp-memory) managed-engine supervisor. Owns
    /// its own child process; no memory_* command locks other supervisors.
    pub memory_supervisor: Mutex<Supervisor>,
    /// Fully independent Log Reader (mcp-log-reader) managed-engine supervisor.
    /// Owns its own child process; no logreader_* command locks other
    /// supervisors.
    pub logreader_supervisor: Mutex<Supervisor>,
    /// Native interactive SSH PTY session manager for MobaXterm-style RHEL tabs.
    pub rhel_pty: PtyManager,
}

impl AppState {
    pub fn new() -> Self {
        Self {
            supervisor: Mutex::new(Supervisor::new()),
            rhel_supervisor: Mutex::new(Supervisor::new()),
            db_supervisor: Mutex::new(Supervisor::new()),
            win_supervisor: Mutex::new(Supervisor::new()),
            memory_supervisor: Mutex::new(Supervisor::new()),
            logreader_supervisor: Mutex::new(Supervisor::new()),
            rhel_pty: PtyManager::new(),
        }
    }
}

impl Default for AppState {
    fn default() -> Self {
        Self::new()
    }
}
