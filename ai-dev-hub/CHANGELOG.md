# Changelog

All notable changes to AI Dev Hub are documented here. This project follows
[Semantic Versioning](https://semver.org/). Bump with `npm run release:minor`
(or `:patch` / `:major`), which keeps `package.json` and `tauri.conf.json` in
sync, updates this file, commits, and tags the release.









## [0.11.0] - 2026-12-29

Added read-only MongoDB support to db-connector (encrypted URI/host connections, find/aggregate/count/distinct guard, schema sampling), added MongoDB Visual Filter & Search Bar + JSON editor mode to AI Dev Hub Database workbench, and added Go, Rust, Kotlin, PHP, Ruby, C/C++, Dart, and SQL parsers to code-context.

## [0.10.0] - 2026-12-29

Added client-side ghost-text autocomplete in RHEL terminal (seeded from remote ~/.bash_history, compgen -c, local history, and live Remote Files entries; Tab/Right/End accept with vim/sudo safety guards), native remote file viewer/editor modal (rhel_read_file/rhel_write_file preserving perms/SELinux, read-only tail for >2 MiB logs, right-click menu), frameless custom titlebar with WindowControls, and FIFO PTY write serialization with stale browseDir and continuation-prompt ('>') guards.

## [0.9.0] - 2026-12-28

Replaced the one-shot RHEL exec_command wrapper with real multi-tab interactive SSH PTY sessions powered by native Rust russh + fernet (reuses ~/.rhel_mcp/hosts.json without Python) and xterm.js + FitAddon. Added password/key/PAM keyboard-interactive auth, dynamic PTY resizing, Ctrl+Shift+C/V and right-click copy/paste, double-click Remote Files open/tail, and toggleable two-way folder sync (OSC 7 + bash title tracking).

## [0.8.0] - 2026-10-20

Added the mcp-log-reader as a sixth independent managed engine: ingest multi-zip incident archives into a local cache and run native-ripgrep (bundled rg.exe) triage, trace search, incident-window slicing, and tailing. Frozen and bundled into the installer; added to the MCP config generator.

## [0.7.0] - 2026-10-14

Added Cognitive Memory Engine (persistent developer style, mistake guardrails, cross-project recall), resolved blank-screen rendering crash, and added global ErrorBoundary.

## [0.5.0] - 2026-10-06

Added Windows Server Connector as a fifth independent managed engine (WinRM): IIS sites/app pools, Event Viewer, services, log tail, and full control via confirm-gated PowerShell/service/app-pool actions. Added to the MCP config generator. Frozen and bundled into the installer.

## [0.4.0] - 2026-10-06

Multi-engine MCP config generator (code-context, RHEL, DB Connector), moved to Settings > MCP Config. Generates the correct per-engine snippet (bundled frozen exe or dev venv -m module) so IDE configs connect without hand-editing.

## [0.3.0] - 2026-10-06

Added the read-only Oracle DB Connector as a third independent managed engine (connect, browse schema, run guarded SELECT-only queries), frozen and bundled into the installer. Added one-command version bumping (release:patch/minor/major) with CHANGELOG and git tags.

## [0.2.0] - 2026-10-05
Added the RHEL MCP server as a second, fully independent managed engine
alongside code-context, then froze and bundled it into the installer so the app
ships it with no Python required.

## [0.1.0] - 2026-10-05
Initial release: the hub manages the bundled code-context MCP engine — start/stop
the engine, index repositories, view status, and generate IDE MCP config. The
GitLab module (MR browsing, Compare workbench, Release Audit) is included.
