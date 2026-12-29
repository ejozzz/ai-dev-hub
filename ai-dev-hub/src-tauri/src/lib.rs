//! AI Dev Hub — Tauri backend library.
//!
//! Local-first, port-free: this app opens NO listening TCP socket. UI<->backend is
//! Tauri IPC; the engine (cc_serve) is spoken to over stdio.

pub mod commands;
pub mod configtpl;
pub mod engine;
pub mod gitlab;
pub mod rhel_pty;
pub mod state;
pub mod store;

use state::AppState;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(AppState::new())
        .setup(|app| {
            // Resolve the bundled engine via Tauri's resource resolver (the
            // reliable cross-install-layout way) and record it for locate.rs.
            use tauri::Manager;
            let resolved = app
                .path()
                .resolve("cc_serve/cc_serve.exe", tauri::path::BaseDirectory::Resource)
                .ok()
                .filter(|p| p.is_file());
            engine::locate::set_bundled_engine(resolved);
            // Same for the independent RHEL engine: resolve the frozen RHEL MCP
            // server bundled as a Tauri resource and record it for locate_rhel.rs.
            let resolved_rhel = app
                .path()
                .resolve(
                    "rhel_mcp/rhel_mcp_server.exe",
                    tauri::path::BaseDirectory::Resource,
                )
                .ok()
                .filter(|p| p.is_file());
            engine::locate_rhel::set_bundled_rhel(resolved_rhel);
            // Same for the independent DB (db-connector) engine: resolve the
            // frozen db-connector MCP server bundled as a Tauri resource and
            // record it for locate_db.rs.
            let resolved_db = app
                .path()
                .resolve(
                    "db_connector/db_connector_server.exe",
                    tauri::path::BaseDirectory::Resource,
                )
                .ok()
                .filter(|p| p.is_file());
            engine::locate_db::set_bundled_db(resolved_db);
            // Same for the independent Windows Server (winserver-connector)
            // engine: resolve the frozen winserver-connector MCP server bundled
            // as a Tauri resource and record it for locate_win.rs.
            let resolved_win = app
                .path()
                .resolve(
                    "winserver_connector/winserver_connector_server.exe",
                    tauri::path::BaseDirectory::Resource,
                )
                .ok()
                .filter(|p| p.is_file());
            engine::locate_win::set_bundled_win(resolved_win);
            // Same for the independent Memory (mcp-memory) engine: resolve the
            // frozen mcp-memory MCP server bundled as a Tauri resource.
            let resolved_memory = app
                .path()
                .resolve(
                    "mcp_memory/mcp_memory.exe",
                    tauri::path::BaseDirectory::Resource,
                )
                .ok()
                .filter(|p| p.is_file());
            engine::locate_memory::set_bundled_memory(resolved_memory);
            // Same for the independent Log Reader (mcp-log-reader) engine:
            // resolve the frozen mcp-log-reader MCP server bundled as a Tauri
            // resource and record it for locate_logreader.rs.
            let resolved_logreader = app
                .path()
                .resolve(
                    "mcp_log_reader/mcp_log_reader.exe",
                    tauri::path::BaseDirectory::Resource,
                )
                .ok()
                .filter(|p| p.is_file());
            engine::locate_logreader::set_bundled_logreader(resolved_logreader);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::generate_config,
            commands::resolve_engine_path,
            commands::get_settings,
            commands::set_settings,
            commands::engine_status,
            commands::engine_start,
            commands::engine_stop,
            commands::engine_restart,
            commands::list_repos,
            commands::repo_status,
            commands::index_repo,
            commands::ingest_docs,
            commands::entity_graph,
            commands::refresh_repo,
            commands::remove_repo,
            commands::index_status,
            commands::discover_repos,
            commands::gitlab_get_settings,
            commands::gitlab_set_base_url,
            commands::gitlab_set_token,
            commands::gitlab_clear_token,
            commands::gitlab_test_connection,
            commands::gitlab_list_projects,
            commands::gitlab_list_mrs,
            commands::gitlab_get_mr,
            commands::gitlab_get_mr_diffs,
            commands::gitlab_get_active_project,
            commands::gitlab_set_active_project,
            commands::gitlab_match_local_repo,
            commands::gitlab_list_branches,
            commands::gitlab_list_commits,
            commands::gitlab_compare_refs,
            commands::gitlab_release_audit,
            commands::gitlab_list_repo_branches,
            commands::rhel_status,
            commands::rhel_start,
            commands::rhel_stop,
            commands::rhel_restart,
            commands::rhel_list_hosts,
            commands::rhel_test_connection,
            commands::rhel_run_command,
            commands::rhel_get_system_info,
            commands::rhel_set_active_host,
            commands::rhel_remove_credentials,
            commands::rhel_save_credentials,
            commands::rhel_disconnect,
            commands::rhel_pty_open,
            commands::rhel_pty_write,
            commands::rhel_pty_resize,
            commands::rhel_pty_close,
            commands::rhel_read_file,
            commands::rhel_write_file,
            commands::db_status,
            commands::db_start,
            commands::db_stop,
            commands::db_restart,
            commands::db_list_connections,
            commands::db_set_active_connection,
            commands::db_remove_connection,
            commands::db_test_connection,
            commands::db_save_connection,
            commands::db_run_query,
            commands::db_list_tables,
            commands::db_describe_table,
            commands::db_list_schemas,
            commands::win_status,
            commands::win_start,
            commands::win_stop,
            commands::win_restart,
            commands::win_list_connections,
            commands::win_set_active_connection,
            commands::win_remove_connection,
            commands::win_test_connection,
            commands::win_save_connection,
            commands::win_disconnect,
            commands::win_open_rdp,
            commands::win_system_info,
            commands::win_iis_sites,
            commands::win_iis_site_status,
            commands::win_event_log,
            commands::win_service_status,
            commands::win_read_log,
            commands::win_run_powershell,
            commands::win_restart_service,
            commands::win_set_service,
            commands::win_recycle_app_pool,
            commands::win_set_app_pool,
            commands::win_restart_iis_site,
            commands::memory_status,
            commands::memory_start,
            commands::memory_stop,
            commands::memory_restart,
            commands::memory_recall,
            commands::memory_get_style_profile,
            commands::memory_list_projects,
            commands::logreader_status,
            commands::logreader_start,
            commands::logreader_stop,
            commands::logreader_restart,
            commands::logreader_open_bundle,
            commands::logreader_triage_errors,
            commands::logreader_get_error_details,
            commands::logreader_search_trace,
            commands::logreader_get_incident_window,
            commands::logreader_tail_log,
            commands::logreader_list_bundle_files,
        ])
        .run(tauri::generate_context!())
        .expect("error while running AI Dev Hub");
}
