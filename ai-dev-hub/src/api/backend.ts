// Thin typed wrappers over Tauri invoke(). Keeps components free of invoke details.
import { invoke } from "@tauri-apps/api/core";

/**
 * Unwrap FastMCP's `{ result: <payload> }` envelope so callers always receive
 * the real tool output regardless of whether the Rust client unwrapped it yet.
 */
function unwrapResult<T>(val: T): T {
  let cur: unknown = val;
  for (let i = 0; i < 2; i++) {
    if (
      cur &&
      typeof cur === "object" &&
      !Array.isArray(cur) &&
      "result" in cur &&
      Object.keys(cur as Record<string, unknown>).length === 1
    ) {
      cur = (cur as { result: unknown }).result;
      continue;
    }
    break;
  }
  return cur as T;
}

function invokeUnwrapped<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  return invoke<T>(cmd, args).then(unwrapResult);
}

export type Ide = "kiro" | "claudecode" | "qoder" | "vscode";

export interface GeneratedConfig {
  ide: string;
  placement_note: string;
  code_context: string | null;
  rhel: string | null;
  db: string | null;
  win: string | null;
  memory: string | null;
  logreader: string | null;
  gitlab: string | null;
  note: string;
}

export interface EngineSettings {
  mode: string;
  cc_serve_path: string | null;
  cc_index_path: string | null;
  cc_refresh_path: string | null;
  config_yaml_path: string | null;
}

export interface RhelSettings {
  python_path: string | null;
  project_dir: string | null;
  module: string | null;
}

export interface DbSettings {
  python_path: string | null;
  project_dir: string | null;
  module: string | null;
}

export interface WinSettings {
  python_path: string | null;
  project_dir: string | null;
  module: string | null;
}

export interface MemorySettings {
  python_path: string | null;
  project_dir: string | null;
  module: string | null;
}

export interface LogReaderSettings {
  python_path: string | null;
  project_dir: string | null;
  module: string | null;
}

export interface Settings {
  schema_version: number;
  engine: EngineSettings;
  autosync: { global_enabled: boolean; debounce_ms: number };
  poll_interval_ms: number;
  rhel: RhelSettings;
  db: DbSettings;
  win: WinSettings;
  memory: MemorySettings;
  logreader: LogReaderSettings;
}

export function generateConfig(params: {
  ide: Ide;
  ccServePath: string;
  repos: string[];
  includeCodeContext?: boolean;
  includeRhel?: boolean;
  includeDb?: boolean;
  includeWin?: boolean;
  includeMemory?: boolean;
  includeLogreader?: boolean;
  includeGitlab?: boolean;
  gitlabCommand?: string;
  gitlabUrl?: string;
}): Promise<GeneratedConfig> {
  return invoke("generate_config", {
    ide: params.ide,
    ccServePath: params.ccServePath,
    repos: params.repos,
    includeCodeContext: params.includeCodeContext ?? true,
    includeRhel: params.includeRhel ?? false,
    includeDb: params.includeDb ?? false,
    includeWin: params.includeWin ?? false,
    includeMemory: params.includeMemory ?? false,
    includeLogreader: params.includeLogreader ?? false,
    includeGitlab: params.includeGitlab ?? false,
    gitlabCommand: params.gitlabCommand ?? null,
    gitlabUrl: params.gitlabUrl ?? null,
  });
}

/** Resolved cc_serve path (setting -> PATH -> sibling guess); "" if not found. */
export function resolveEnginePath(): Promise<string> {
  return invoke("resolve_engine_path");
}

export function getSettings(): Promise<Settings> {
  return invoke("get_settings");
}

export function setSettings(settings: Settings): Promise<void> {
  return invoke("set_settings", { settings });
}

// ---- GitLab module (G0: auth + connection) ----
export interface GitlabSettingsView {
  base_url: string | null;
  has_token: boolean;
  token_source: string; // "keychain" | "env" | "mcp" | "none"
}

export interface GitlabConnection {
  username: string;
  name: string;
  token_source: string;
}

export function gitlabGetSettings(): Promise<GitlabSettingsView> {
  return invoke("gitlab_get_settings");
}
export function gitlabSetBaseUrl(baseUrl: string | null): Promise<void> {
  return invoke("gitlab_set_base_url", { baseUrl });
}
export function gitlabSetToken(token: string): Promise<void> {
  return invoke("gitlab_set_token", { token });
}
export function gitlabClearToken(): Promise<void> {
  return invoke("gitlab_clear_token");
}
export function gitlabTestConnection(baseUrl?: string): Promise<GitlabConnection> {
  return invoke("gitlab_test_connection", { baseUrl: baseUrl ?? null });
}

// ---- GitLab G1: MR browsing (read-only) ----
export interface GitlabProject {
  id: number;
  name: string;
  path_with_namespace: string;
  description: string | null;
  default_branch: string | null;
  web_url: string | null;
  last_activity_at: string | null;
}

export interface GitlabAuthor {
  username: string;
  name: string;
  avatar_url: string | null;
}

export interface GitlabMR {
  iid: number;
  title: string;
  description: string | null;
  state: string; // opened | closed | merged | locked
  source_branch: string;
  target_branch: string;
  author: GitlabAuthor | null;
  web_url: string | null;
  updated_at: string | null;
  created_at: string | null;
  draft: boolean;
  has_conflicts: boolean;
  user_notes_count: number;
}

export interface GitlabDiffFile {
  old_path: string;
  new_path: string;
  new_file: boolean;
  renamed_file: boolean;
  deleted_file: boolean;
  diff: string;
}

export interface GitlabMrChanges {
  iid: number;
  title: string;
  description: string | null;
  state: string;
  source_branch: string;
  target_branch: string;
  author: GitlabAuthor | null;
  web_url: string | null;
  changes: GitlabDiffFile[];
}

export function gitlabListProjects(search?: string): Promise<GitlabProject[]> {
  return invoke("gitlab_list_projects", { search: search ?? null });
}
export function gitlabListMrs(projectId: number, state?: string): Promise<GitlabMR[]> {
  return invoke("gitlab_list_mrs", { projectId, state: state ?? null });
}
export function gitlabGetMr(projectId: number, iid: number): Promise<GitlabMR> {
  return invoke("gitlab_get_mr", { projectId, iid });
}
export function gitlabGetMrDiffs(projectId: number, iid: number): Promise<GitlabMrChanges> {
  return invoke("gitlab_get_mr_diffs", { projectId, iid });
}

// ---- branches / commits / compare (Compare workbench) ----
export interface GitlabCommit {
  id: string;
  short_id: string;
  title: string;
  author_name: string;
  authored_date: string | null;
  committed_date: string | null;
  web_url: string | null;
}

export interface GitlabBranch {
  name: string;
  merged: boolean;
  default: boolean;
  commit: GitlabCommit | null;
}

export interface GitlabCompareResult {
  commits: GitlabCommit[];
  diffs: GitlabDiffFile[];
  compare_timeout: boolean;
}

export function gitlabListBranches(projectId: number, search?: string): Promise<GitlabBranch[]> {
  return invoke("gitlab_list_branches", { projectId, search: search ?? null });
}
export function gitlabListCommits(
  projectId: number,
  refName: string,
  perPage?: number
): Promise<GitlabCommit[]> {
  return invoke("gitlab_list_commits", { projectId, refName, perPage: perPage ?? null });
}
export function gitlabCompareRefs(
  projectId: number,
  from: string,
  to: string
): Promise<GitlabCompareResult> {
  return invoke("gitlab_compare_refs", { projectId, from, to });
}

// ---- active project (persisted, shared across GitLab views) ----
export interface ActiveProject {
  id: number;
  path_with_namespace: string;
  web_url: string | null;
  local_repo: string | null;
}

export function gitlabGetActiveProject(): Promise<ActiveProject | null> {
  return invoke("gitlab_get_active_project");
}
export function gitlabSetActiveProject(project: ActiveProject | null): Promise<void> {
  return invoke("gitlab_set_active_project", { project });
}
/** Auto-match a GitLab project path to a local repo among the given candidate paths. */
export function gitlabMatchLocalRepo(
  projectPath: string,
  candidates: string[]
): Promise<string | null> {
  return invoke("gitlab_match_local_repo", { projectPath, candidates });
}

// ---- Release Audit (read-only lead's gatekeeper) ----
export interface AuditCommit {
  sha: string;
  subject: string;
  date: string;
  author: string;
  files: string[];
  flags: string[]; // "LIQUIBASE" | "BINARY"
  present: boolean;
  present_as: string | null;
}

export interface AuditTicket {
  ticket: string;
  found: boolean;
  missing_count: number;
  present_count: number;
  verdict: string; // "ready" | "partial" | "already_done" | "not_found"
  risk: string; // "none" | "liquibase" | "binary" | "liquibase+binary"
  commits: AuditCommit[];
}

export interface ReleaseAuditResult {
  source: string;
  target: string;
  merge_base: string | null;
  staleness: string[];
  tickets: AuditTicket[];
  total_missing: number;
  not_found: string[];
  gate: string; // "go" | "review" | "no_go"
  gate_reason: string;
  ready_count: number;
  partial_count: number;
  already_done_count: number;
  risk_count: number;
}

export function gitlabReleaseAudit(
  repoPath: string,
  source: string,
  target: string,
  tickets: string[]
): Promise<ReleaseAuditResult> {
  return invoke("gitlab_release_audit", { repoPath, source, target, tickets });
}

export function gitlabListRepoBranches(repoPath: string): Promise<string[]> {
  return invoke("gitlab_list_repo_branches", { repoPath });
}

// ---- Engine control ----
export type EngineStatus =
  | { status: "stopped" }
  | { status: "running"; pid: number; engine_path: string }
  | { status: "error"; message: string };

export function engineStatus(): Promise<EngineStatus> {
  return invoke("engine_status");
}
export function engineStart(): Promise<EngineStatus> {
  return invoke("engine_start");
}
export function engineStop(): Promise<EngineStatus> {
  return invoke("engine_stop");
}
export function engineRestart(): Promise<EngineStatus> {
  return invoke("engine_restart");
}

// ---- Repo queries (shapes mirror the engine's MCP tools) ----
export interface RepoListItem {
  name: string;
  root: string;
  indexed: boolean;
  files: number;
}
export interface RepoListResult {
  repos: RepoListItem[];
  default: string | null;
}

export interface SubmoduleStatus {
  path: string;
  indexed_branch: string | null;
  current_branch: string | null;
  stale: boolean;
}
export interface RepoStatus {
  repo: string;
  root?: string;
  indexed: boolean;
  files?: number;
  embeddings?: { done: number; total: number; percent: number };
  git?: {
    is_git: boolean;
    indexed_branch: string | null;
    current_branch: string | null;
    detached: boolean;
    submodules: SubmoduleStatus[];
  };
  stale: boolean | null;
  stale_submodules?: string[];
  hint?: string;
}

export function listRepos(): Promise<RepoListResult> {
  return invoke("list_repos");
}
export function repoStatus(repo?: string): Promise<RepoStatus> {
  return invoke("repo_status", { repo: repo ?? null });
}

// ---- Indexing actions (M2) ----
export interface IndexJob {
  job_id?: string;
  repo?: string;
  status?: string; // queued|running|done|error
  phase?: string;
  percent?: number;
  eta?: string;
  eta_seconds?: number;
  queryable?: boolean;
  summary?: string;
  // index_repo re-attach shape:
  attached?: boolean;
  rebuilt?: boolean;
  files?: number;
  error?: string;
  result?: Record<string, unknown>;
}

export interface IndexStatusAll {
  summary: string;
  jobs: IndexJob[];
  active: number;
  queryable: number;
}

export function indexRepo(path: string, background = true): Promise<IndexJob> {
  return invoke("index_repo", { path, background });
}
export function ingestDocs(
  sourcePath: string,
  repoName?: string,
  targetDir?: string,
  background = false
): Promise<Record<string, unknown>> {
  return invoke("ingest_docs", {
    sourcePath,
    repoName: repoName ?? null,
    targetDir: targetDir ?? null,
    background,
  });
}
export interface EntityGraphResult {
  entity: string;
  counts: {
    doc: number;
    ui: number;
    code: number;
    database: number;
    edges: number;
  };
  nodes: Array<{
    id: string;
    name: string;
    qualified_name: string;
    kind: string;
    category: string;
    repo: string;
    file: string;
    line: number;
    signature: string;
  }>;
  edges: Array<{
    source: string;
    target: string;
    kind: string;
    label: string;
  }>;
  mermaid: string;
  repos_searched: string[];
}
export function entityGraph(
  entity: string,
  repo?: string,
  maxHops = 2
): Promise<EntityGraphResult> {
  return invoke("entity_graph", {
    entity,
    repo: repo ?? null,
    maxHops,
  });
}
export function refreshRepo(repo: string, background = true): Promise<IndexJob> {
  return invoke("refresh_repo", { repo, background });
}
export function removeRepo(repo: string, keepIndex = false): Promise<Record<string, unknown>> {
  return invoke("remove_repo", { repo, keepIndex });
}
export function indexStatus(jobId?: string): Promise<IndexJob | IndexStatusAll> {
  return invoke("index_status", { jobId: jobId ?? null });
}
export function discoverRepos(workspacePath: string): Promise<Record<string, unknown>> {
  return invoke("discover_repos", { workspacePath });
}

// ---- RHEL engine control (independent second managed engine) ----
export function rhelStatus(): Promise<EngineStatus> {
  return invoke("rhel_status");
}
export function rhelStart(): Promise<EngineStatus> {
  return invoke("rhel_start");
}
export function rhelStop(): Promise<EngineStatus> {
  return invoke("rhel_stop");
}
export function rhelRestart(): Promise<EngineStatus> {
  return invoke("rhel_restart");
}

// ---- RHEL tool passthroughs (shapes mirror the RHEL MCP tools) ----
export function rhelListHosts(): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_list_hosts");
}
export function rhelTestConnection(args: {
  alias?: string;
  host?: string;
  username?: string;
  password?: string;
  port?: number;
  keyPath?: string;
}): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_test_connection", {
    alias: args.alias ?? null,
    host: args.host ?? null,
    username: args.username ?? null,
    password: args.password ?? null,
    port: args.port ?? null,
    keyPath: args.keyPath ?? null,
  });
}
export function rhelRunCommand(
  command: string,
  alias?: string,
  timeout?: number
): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_run_command", { command, alias: alias ?? null, timeout: timeout ?? null });
}
export function rhelGetSystemInfo(alias?: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_get_system_info", { alias: alias ?? null });
}
export function rhelSetActiveHost(alias: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_set_active_host", { alias });
}
export function rhelRemoveCredentials(alias: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_remove_credentials", { alias });
}
export function rhelSaveCredentials(args: {
  host?: string;
  username?: string;
  alias?: string;
  port?: number;
  password?: string;
  keyPath?: string;
  keyData?: string;
  setActive?: boolean;
  testNow?: boolean;
}): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_save_credentials", {
    host: args.host ?? null,
    username: args.username ?? null,
    alias: args.alias ?? null,
    port: args.port ?? null,
    password: args.password ?? null,
    keyPath: args.keyPath ?? null,
    keyData: args.keyData ?? null,
    setActive: args.setActive ?? null,
    testNow: args.testNow ?? null,
  });
}
export function rhelDisconnect(alias?: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("rhel_disconnect", { alias: alias ?? null });
}

// ---- Native interactive SSH PTY terminal (MobaXterm-style) ----
export function rhelPtyOpen(alias: string | undefined, cols: number, rows: number): Promise<string> {
  return invoke("rhel_pty_open", { alias: alias ?? null, cols, rows });
}
export function rhelPtyWrite(sessionId: string, dataB64: string): Promise<void> {
  return invoke("rhel_pty_write", { sessionId, dataB64 });
}
export function rhelPtyResize(sessionId: string, cols: number, rows: number): Promise<void> {
  return invoke("rhel_pty_resize", { sessionId, cols, rows });
}
export function rhelPtyClose(sessionId: string): Promise<void> {
  return invoke("rhel_pty_close", { sessionId });
}

export interface RemoteFileContent {
  path: string;
  content: string;
  size: number;
  truncated: boolean;
  tail_mode: boolean;
  is_binary: boolean;
  permissions: string;
  owner: string;
}
export function rhelReadFile(
  alias: string | undefined,
  path: string,
  maxBytes?: number
): Promise<RemoteFileContent> {
  return invoke("rhel_read_file", {
    alias: alias ?? null,
    path,
    maxBytes: maxBytes ?? null,
  });
}
export function rhelWriteFile(
  alias: string | undefined,
  path: string,
  content: string
): Promise<number> {
  return invoke("rhel_write_file", {
    alias: alias ?? null,
    path,
    content,
  });
}

// ---- DB (db-connector) engine control (independent fourth managed engine) ----
export function dbStatus(): Promise<EngineStatus> {
  return invoke("db_status");
}
export function dbStart(): Promise<EngineStatus> {
  return invoke("db_start");
}
export function dbStop(): Promise<EngineStatus> {
  return invoke("db_stop");
}
export function dbRestart(): Promise<EngineStatus> {
  return invoke("db_restart");
}

// ---- DB tool passthroughs (shapes mirror the db-connector MCP tools) ----
/** A read-only query/metadata result from the db-connector server. */
export interface QueryResult {
  success: boolean;
  columns?: string[];
  rows?: unknown[][];
  row_count?: number;
  truncated?: boolean;
  duration_ms?: number;
  name?: string;
  error?: string;
  [key: string]: unknown;
}

export function dbListConnections(): Promise<Record<string, unknown>> {
  return invokeUnwrapped("db_list_connections");
}
export function dbSetActiveConnection(name: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("db_set_active_connection", { name });
}
export function dbRemoveConnection(name: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("db_remove_connection", { name });
}
export function dbTestConnection(args: {
  name?: string;
  host?: string;
  serviceName?: string;
  username?: string;
  password?: string;
  port?: number;
  dbType?: "oracle" | "mongodb";
  connectionUri?: string;
  authSource?: string;
  tls?: boolean;
}): Promise<Record<string, unknown>> {
  return invokeUnwrapped("db_test_connection", {
    name: args.name ?? null,
    host: args.host ?? null,
    serviceName: args.serviceName ?? null,
    username: args.username ?? null,
    password: args.password ?? null,
    port: args.port ?? null,
    dbType: args.dbType ?? null,
    connectionUri: args.connectionUri ?? null,
    authSource: args.authSource ?? null,
    tls: args.tls ?? null,
  });
}
export function dbSaveConnection(args: {
  name?: string;
  host?: string;
  serviceName?: string;
  username?: string;
  password?: string;
  port?: number;
  setActive?: boolean;
  testNow?: boolean;
  dbType?: "oracle" | "mongodb";
  connectionUri?: string;
  authSource?: string;
  tls?: boolean;
}): Promise<Record<string, unknown>> {
  return invokeUnwrapped("db_save_connection", {
    name: args.name ?? null,
    host: args.host ?? null,
    serviceName: args.serviceName ?? null,
    username: args.username ?? null,
    password: args.password ?? null,
    port: args.port ?? null,
    setActive: args.setActive ?? null,
    testNow: args.testNow ?? null,
    dbType: args.dbType ?? null,
    connectionUri: args.connectionUri ?? null,
    authSource: args.authSource ?? null,
    tls: args.tls ?? null,
  });
}
export function dbRunQuery(sql: string, name?: string, limit?: number): Promise<QueryResult> {
  return invokeUnwrapped("db_run_query", { sql, name: name ?? null, limit: limit ?? null });
}
export function dbListTables(name?: string, owner?: string): Promise<QueryResult> {
  return invokeUnwrapped("db_list_tables", { name: name ?? null, owner: owner ?? null });
}
export function dbDescribeTable(
  table: string,
  name?: string,
  owner?: string
): Promise<QueryResult> {
  return invokeUnwrapped("db_describe_table", { table, name: name ?? null, owner: owner ?? null });
}
export function dbListSchemas(name?: string): Promise<QueryResult> {
  return invokeUnwrapped("db_list_schemas", { name: name ?? null });
}

// ---- Windows Server (winserver-connector) engine control (independent fifth managed engine) ----
export function winStatus(): Promise<EngineStatus> {
  return invoke("win_status");
}
export function winStart(): Promise<EngineStatus> {
  return invoke("win_start");
}
export function winStop(): Promise<EngineStatus> {
  return invoke("win_stop");
}
export function winRestart(): Promise<EngineStatus> {
  return invoke("win_restart");
}

// ---- Windows tool passthroughs (shapes mirror the winserver-connector MCP tools) ----
/** A loosely-typed result from a winserver-connector tool. Mutating tools may
 *  return `requires_confirmation: true` with a `warning` when `confirm` is falsy. */
export interface WinResult {
  success?: boolean;
  requires_confirmation?: boolean;
  warning?: string;
  status_code?: number;
  stdout?: string;
  stderr?: string;
  error?: string;
  [key: string]: unknown;
}

// -- connection management (read-only) --
export function winListConnections(): Promise<Record<string, unknown>> {
  return invokeUnwrapped("win_list_connections");
}
export function winSetActiveConnection(name: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("win_set_active_connection", { name });
}
export function winRemoveConnection(name: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("win_remove_connection", { name });
}
export function winTestConnection(args: {
  name?: string;
  host?: string;
  username?: string;
  password?: string;
  port?: number;
  transport?: string;
  useHttps?: boolean;
}): Promise<Record<string, unknown>> {
  return invokeUnwrapped("win_test_connection", {
    name: args.name ?? null,
    host: args.host ?? null,
    username: args.username ?? null,
    password: args.password ?? null,
    port: args.port ?? null,
    transport: args.transport ?? null,
    useHttps: args.useHttps ?? null,
  });
}
export function winSaveConnection(args: {
  name?: string;
  host?: string;
  username?: string;
  password?: string;
  port?: number;
  transport?: string;
  useHttps?: boolean;
  setActive?: boolean;
  testNow?: boolean;
}): Promise<Record<string, unknown>> {
  return invokeUnwrapped("win_save_connection", {
    name: args.name ?? null,
    host: args.host ?? null,
    username: args.username ?? null,
    password: args.password ?? null,
    port: args.port ?? null,
    transport: args.transport ?? null,
    useHttps: args.useHttps ?? null,
    setActive: args.setActive ?? null,
    testNow: args.testNow ?? null,
  });
}
export function winDisconnect(name?: string): Promise<Record<string, unknown>> {
  return invokeUnwrapped("win_disconnect", { name: name ?? null });
}
export function winOpenRdp(args: {
  host: string;
  username?: string;
  port?: number;
}): Promise<void> {
  return invoke("win_open_rdp", {
    host: args.host,
    username: args.username ?? null,
    port: args.port ?? null,
  });
}

// -- inspection (read-only) --
export function winSystemInfo(name?: string): Promise<WinResult> {
  return invokeUnwrapped("win_system_info", { name: name ?? null });
}
export function winIisSites(name?: string): Promise<WinResult> {
  return invokeUnwrapped("win_iis_sites", { name: name ?? null });
}
export function winIisSiteStatus(
  site: string,
  name?: string,
  probeUrl?: string
): Promise<WinResult> {
  return invokeUnwrapped("win_iis_site_status", {
    site,
    name: name ?? null,
    probeUrl: probeUrl ?? null,
  });
}
export function winEventLog(args: {
  logName?: string;
  level?: number;
  count?: number;
  since?: string;
  name?: string;
}): Promise<WinResult> {
  return invokeUnwrapped("win_event_log", {
    logName: args.logName ?? null,
    level: args.level ?? null,
    count: args.count ?? null,
    since: args.since ?? null,
    name: args.name ?? null,
  });
}
export function winServiceStatus(service?: string, name?: string): Promise<WinResult> {
  return invokeUnwrapped("win_service_status", { service: service ?? null, name: name ?? null });
}
export function winReadLog(path: string, tail?: number, name?: string): Promise<WinResult> {
  return invokeUnwrapped("win_read_log", { path, tail: tail ?? null, name: name ?? null });
}

// -- state-changing (confirm gate) --
export function winRunPowershell(
  script: string,
  confirm?: boolean,
  name?: string,
  timeout?: number
): Promise<WinResult> {
  return invokeUnwrapped("win_run_powershell", {
    script,
    confirm: confirm ?? null,
    name: name ?? null,
    timeout: timeout ?? null,
  });
}
export function winRestartService(
  service: string,
  confirm?: boolean,
  name?: string
): Promise<WinResult> {
  return invokeUnwrapped("win_restart_service", {
    service,
    confirm: confirm ?? null,
    name: name ?? null,
  });
}
export function winSetService(
  service: string,
  action?: string,
  confirm?: boolean,
  name?: string
): Promise<WinResult> {
  return invokeUnwrapped("win_set_service", {
    service,
    action: action ?? null,
    confirm: confirm ?? null,
    name: name ?? null,
  });
}
export function winRecycleAppPool(
  pool: string,
  confirm?: boolean,
  name?: string
): Promise<WinResult> {
  return invokeUnwrapped("win_recycle_app_pool", {
    pool,
    confirm: confirm ?? null,
    name: name ?? null,
  });
}
export function winSetAppPool(
  pool: string,
  action?: string,
  confirm?: boolean,
  name?: string
): Promise<WinResult> {
  return invokeUnwrapped("win_set_app_pool", {
    pool,
    action: action ?? null,
    confirm: confirm ?? null,
    name: name ?? null,
  });
}
export function winRestartIisSite(
  site: string,
  action?: string,
  confirm?: boolean,
  name?: string
): Promise<WinResult> {
  return invokeUnwrapped("win_restart_iis_site", {
    site,
    action: action ?? null,
    confirm: confirm ?? null,
    name: name ?? null,
  });
}

// ---- Memory engine control (independent managed engine) ----
export function memoryStatus(): Promise<EngineStatus> {
  return invoke("memory_status");
}
export function memoryStart(): Promise<EngineStatus> {
  return invoke("memory_start");
}
export function memoryStop(): Promise<EngineStatus> {
  return invoke("memory_stop");
}
export function memoryRestart(): Promise<EngineStatus> {
  return invoke("memory_restart");
}
export function memoryRecall(query: string, projectName?: string, limit?: number): Promise<string> {
  return invoke("memory_recall", { query, projectName: projectName ?? null, limit: limit ?? null });
}
export function memoryGetStyleProfile(): Promise<string> {
  return invoke("memory_get_style_profile");
}
export function memoryListProjects(): Promise<string> {
  return invoke("memory_list_projects");
}

// ---- Log Reader engine control (independent managed engine) ----
export function logreaderStatus(): Promise<EngineStatus> {
  return invoke("logreader_status");
}
export function logreaderStart(): Promise<EngineStatus> {
  return invoke("logreader_start");
}
export function logreaderStop(): Promise<EngineStatus> {
  return invoke("logreader_stop");
}
export function logreaderRestart(): Promise<EngineStatus> {
  return invoke("logreader_restart");
}

// ---- Log Reader tool passthroughs ----
export function logreaderOpenBundle(path: string, forceReindex?: boolean): Promise<string> {
  return invoke("logreader_open_bundle", { path, forceReindex: forceReindex ?? null });
}
export function logreaderTriageErrors(bundleId: string, limit?: number): Promise<string> {
  return invoke("logreader_triage_errors", { bundleId, limit: limit ?? null });
}
export function logreaderGetErrorDetails(
  bundleId: string,
  signatureId: string,
  contextLines?: number
): Promise<string> {
  return invoke("logreader_get_error_details", {
    bundleId,
    signatureId,
    contextLines: contextLines ?? null,
  });
}
export function logreaderSearchTrace(
  bundleId: string,
  query: string,
  isRegex?: boolean,
  caseSensitive?: boolean,
  limit?: number
): Promise<string> {
  return invoke("logreader_search_trace", {
    bundleId,
    query,
    isRegex: isRegex ?? null,
    caseSensitive: caseSensitive ?? null,
    limit: limit ?? null,
  });
}
export function logreaderGetIncidentWindow(
  bundleId: string,
  targetTime: string,
  spanMinutes?: number
): Promise<string> {
  return invoke("logreader_get_incident_window", {
    bundleId,
    targetTime,
    spanMinutes: spanMinutes ?? null,
  });
}
export function logreaderTailLog(
  bundleId: string,
  relativeFile: string,
  lines?: number
): Promise<string> {
  return invoke("logreader_tail_log", { bundleId, relativeFile, lines: lines ?? null });
}
export function logreaderListBundleFiles(bundleId: string): Promise<string> {
  return invoke("logreader_list_bundle_files", { bundleId });
}
