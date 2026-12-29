import { useEffect, useState } from "react";
import {
  Cpu,
  Server,
  Database,
  Monitor,
  Brain,
  FileSearch,
  GitBranch,
  RotateCw,
  ArrowRight,
  Play,
  Command,
} from "lucide-react";
import type { EngineStatusMap, ManagedEngineKey, View } from "../App";
import type { SettingsTab } from "./SettingsScreen";
import {
  IndexJob,
  RepoStatus,
  gitlabGetSettings,
  listRepos,
  refreshRepo,
  repoStatus,
} from "../api/backend";
import { useGitlabProject } from "../store/gitlabProject";
import {
  Button,
  InlineAlert,
  SectionLabel,
  StatusDot,
  Tag,
  ToggleSwitch,
} from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

const ENGINE_META: {
  key: ManagedEngineKey;
  label: string;
  desc: string;
  icon: React.ReactNode;
}[] = [
  { key: "engine", label: "Hub Engine", desc: "Code-context & repo index", icon: <Cpu size={14} /> },
  { key: "rhel", label: "RHEL Server", desc: "Remote Linux over SSH", icon: <Server size={14} /> },
  { key: "db", label: "Database", desc: "Read-only Oracle & MongoDB queries", icon: <Database size={14} /> },
  { key: "win", label: "Windows Server", desc: "WinRM / IIS / services", icon: <Monitor size={14} /> },
  { key: "memory", label: "Memory Engine", desc: "Style & mistake recall", icon: <Brain size={14} /> },
  { key: "logreader", label: "Log Reader", desc: "Multi-zip incident triage", icon: <FileSearch size={14} /> },
];

type GitlabState = "loading" | "connected" | "disconnected" | "error";

/**
 * OrbStack-style Mission Control home screen:
 * NO 4-KPI-card row, NO duplicate health boxes. Pure hairline rows with instant
 * inline Start/Stop switches, active indexing progress strip, and repo table.
 */
export function Dashboard({
  engineStatuses,
  busyEngines,
  jobsByRepo,
  activeCount,
  onEngineAction,
  onNavigate,
  onOpenPalette,
}: {
  engineStatuses: EngineStatusMap;
  busyEngines: Partial<Record<ManagedEngineKey, boolean>>;
  jobsByRepo: Record<string, IndexJob>;
  activeCount: number;
  onEngineAction: (key: ManagedEngineKey, action: "start" | "stop" | "restart") => Promise<void>;
  onNavigate: (v: View, settingsTab?: SettingsTab) => void;
  onOpenPalette: () => void;
}) {
  const { toast } = useOverlay();
  const activeProject = useGitlabProject((s) => s.active);
  const engineRunning = engineStatuses.engine.status === "running";

  const [repos, setRepos] = useState<RepoStatus[]>([]);
  const [reposError, setReposError] = useState<string | null>(null);
  const [refreshingRepo, setRefreshingRepo] = useState<string | null>(null);
  const [gitlabState, setGitlabState] = useState<GitlabState>("loading");
  const [gitlabError, setGitlabError] = useState<string | null>(null);
  const [startingAll, setStartingAll] = useState(false);

  useEffect(() => {
    gitlabGetSettings()
      .then((s) => {
        setGitlabState(s.has_token && !!s.base_url ? "connected" : "disconnected");
        setGitlabError(null);
      })
      .catch((e) => {
        setGitlabState("error");
        setGitlabError(String(e));
      });
  }, []);

  useEffect(() => {
    if (!engineRunning) {
      setRepos([]);
      setReposError(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const list = await listRepos();
        const results = await Promise.all(
          list.repos.map((r) => repoStatus(r.name).catch(() => null))
        );
        if (!cancelled) {
          setRepos(results.filter((s): s is RepoStatus => s !== null));
          setReposError(null);
        }
      } catch (e) {
        if (!cancelled) setReposError(String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [engineRunning, activeCount]);

  const runningCount = ENGINE_META.filter(
    (e) => engineStatuses[e.key].status === "running"
  ).length;
  const staleCount = repos.filter((r) => r.stale === true).length;
  const activeJobs = Object.values(jobsByRepo).filter(
    (j) => j.status === "queued" || j.status === "running"
  );

  async function handleStartAll() {
    setStartingAll(true);
    const stopped = ENGINE_META.filter((e) => engineStatuses[e.key].status !== "running");
    await Promise.allSettled(stopped.map((e) => onEngineAction(e.key, "start")));
    setStartingAll(false);
  }

  async function handleQuickRefresh(repoName: string) {
    setRefreshingRepo(repoName);
    try {
      const res = await refreshRepo(repoName, true);
      if (res && (res as { error?: string }).error) {
        toast.error(String((res as { error?: string }).error));
      } else {
        toast.success(`Refreshing ${repoName}`);
      }
    } catch (e) {
      toast.error(String(e));
    } finally {
      setRefreshingRepo(null);
    }
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 44px Header */}
      <header
        data-tauri-drag-region
        className="flex h-[44px] shrink-0 items-center justify-between border-b pl-5 pr-[136px] select-none"
        style={{ borderColor: "var(--border-hairline)" }}
      >
        <div data-tauri-drag-region className="flex items-center gap-3">
          <h1 data-tauri-drag-region className="text-[14px] font-semibold tracking-[-0.015em]">Home</h1>
          <span
            className="font-mono tabular-nums text-[11.5px]"
            style={{ color: runningCount > 0 ? "var(--led-green)" : "var(--text-muted)" }}
          >
            {runningCount}/{ENGINE_META.length} running
          </span>
        </div>
        <div className="flex items-center gap-2">
          {runningCount < ENGINE_META.length && (
            <Button
              size="xs"
              variant="default"
              icon={<Play size={10} />}
              loading={startingAll}
              onClick={handleStartAll}
            >
              Start all
            </Button>
          )}
          <Button
            size="xs"
            variant="ghost"
            icon={<Command size={11} />}
            onClick={onOpenPalette}
          >
            Palette
          </Button>
        </div>
      </header>

      {/* Hairline scrollable mission control */}
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[960px]">
          {/* Active indexing strip (only visible when jobs are active) */}
          {activeJobs.length > 0 && (
            <section
              className="border-b px-5 py-3"
              style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
            >
              <div className="mb-2 flex items-center justify-between">
                <SectionLabel>Indexing now</SectionLabel>
                <button
                  type="button"
                  onClick={() => onNavigate("engine")}
                  className="inline-flex items-center gap-1 text-[11px] cursor-pointer hover:underline"
                  style={{ color: "var(--accent)" }}
                >
                  Open Hub Engine <ArrowRight size={11} />
                </button>
              </div>
              <div className="flex flex-col gap-2">
                {activeJobs.map((j) => {
                  const pct = typeof j.percent === "number" && j.percent > 0 ? j.percent : 0;
                  return (
                    <div key={j.repo} className="flex items-center gap-3 text-[12px]">
                      <StatusDot state="busy" />
                      <span className="font-mono w-[180px] truncate font-medium">{j.repo}</span>
                      <div
                        className="h-[3px] flex-1 overflow-hidden rounded-full"
                        style={{ background: "var(--border-hairline)" }}
                      >
                        <div
                          className="h-full rounded-full wb-ease"
                          style={{
                            width: pct > 0 ? `${pct}%` : "28%",
                            background: "var(--accent)",
                          }}
                        />
                      </div>
                      <span
                        className="font-mono tabular-nums w-[140px] text-right text-[11px]"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {pct > 0 ? `${pct}%` : "working…"}
                        {j.eta ? ` · ~${j.eta}` : ""}
                      </span>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* Engines daemon list */}
          <section className="border-b" style={{ borderColor: "var(--border-hairline)" }}>
            <div
              className="flex h-[34px] items-center justify-between border-b px-5"
              style={{ borderColor: "var(--border-hairline)" }}
            >
              <SectionLabel>Engines</SectionLabel>
              <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                Toggle to start / stop locally
              </span>
            </div>
            <div>
              {ENGINE_META.map((e, i) => {
                const st = engineStatuses[e.key];
                const running = st.status === "running";
                const isErr = st.status === "error";
                const busy = Boolean(busyEngines[e.key]);
                return (
                  <div
                    key={e.key}
                    onClick={() => onNavigate(e.key)}
                    className="wb-ease flex h-[44px] items-center gap-3 px-5 cursor-pointer hover:bg-[var(--bg-hover)]"
                    style={{
                      borderTop: i > 0 ? "1px solid var(--border-hairline)" : undefined,
                    }}
                  >
                    <StatusDot state={busy ? "busy" : running ? "running" : isErr ? "error" : "stopped"} />
                    <span className="shrink-0" style={{ color: running ? "var(--text-primary)" : "var(--text-muted)" }}>
                      {e.icon}
                    </span>
                    <div className="min-w-0 flex-1 flex items-baseline gap-2.5">
                      <span className="text-[12.5px] font-medium truncate">{e.label}</span>
                      <span className="hidden sm:inline text-[11.5px] truncate" style={{ color: "var(--text-muted)" }}>
                        {isErr ? st.message : e.desc}
                      </span>
                    </div>
                    <span
                      className="hidden md:inline font-mono tabular-nums text-[11px] shrink-0"
                      style={{
                        color: isErr ? "var(--led-red)" : running ? "var(--text-secondary)" : "var(--text-muted)",
                      }}
                    >
                      {running ? `PID ${st.pid}` : isErr ? "error" : "stopped"}
                    </span>
                    <div
                      className="flex items-center gap-2 shrink-0"
                      onClick={(ev) => ev.stopPropagation()}
                    >
                      {running && (
                        <Button
                          variant="ghost"
                          size="xs"
                          icon={<RotateCw size={11} />}
                          aria-label={`Restart ${e.label}`}
                          disabled={busy}
                          onClick={() => onEngineAction(e.key, "restart").catch(() => {})}
                        />
                      )}
                      <ToggleSwitch
                        checked={running}
                        loading={busy}
                        label={`${running ? "Stop" : "Start"} ${e.label}`}
                        onChange={(next) =>
                          onEngineAction(e.key, next ? "start" : "stop").catch(() => {})
                        }
                      />
                    </div>
                    <ArrowRight size={12} style={{ color: "var(--text-muted)" }} className="shrink-0" />
                  </div>
                );
              })}
            </div>
          </section>

          {/* Repositories compact list */}
          <section className="border-b" style={{ borderColor: "var(--border-hairline)" }}>
            <div
              className="flex h-[34px] items-center justify-between border-b px-5"
              style={{ borderColor: "var(--border-hairline)" }}
            >
              <div className="flex items-center gap-2.5">
                <SectionLabel>Repositories</SectionLabel>
                {engineRunning && repos.length > 0 && (
                  <span className="font-mono tabular-nums text-[11px]" style={{ color: "var(--text-secondary)" }}>
                    {repos.length - staleCount}/{repos.length} in sync
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => onNavigate("engine")}
                className="inline-flex items-center gap-1 text-[11px] cursor-pointer hover:text-[var(--text-primary)]"
                style={{ color: "var(--text-secondary)" }}
              >
                Manage <ArrowRight size={11} />
              </button>
            </div>

            {reposError && (
              <div className="px-5 py-3">
                <InlineAlert tone="error" title="Could not load repositories" description={reposError} />
              </div>
            )}

            {!engineRunning ? (
              <div className="px-5 py-6 text-[12px]" style={{ color: "var(--text-muted)" }}>
                Start Hub Engine above to view indexed repositories.
              </div>
            ) : repos.length === 0 && !reposError ? (
              <div className="px-5 py-6 text-[12px]" style={{ color: "var(--text-muted)" }}>
                No repositories indexed yet. Open Hub Engine to add one.
              </div>
            ) : (
              <div>
                {repos.slice(0, 8).map((r, i) => {
                  const stale = r.stale === true;
                  return (
                    <div
                      key={r.repo}
                      className="wb-ease flex h-[36px] items-center gap-3 px-5 hover:bg-[var(--bg-hover)]"
                      style={{
                        borderTop: i > 0 ? "1px solid var(--border-hairline)" : undefined,
                      }}
                    >
                      <StatusDot state={stale ? "warning" : r.stale === null ? "stopped" : "running"} />
                      <span className="font-mono text-[12px] font-medium truncate min-w-0 flex-1">
                        {r.repo}
                      </span>
                      <span
                        className="font-mono text-[11px] truncate max-w-[140px] hidden sm:inline"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {r.git?.current_branch ?? "—"}
                      </span>
                      <span
                        className="font-mono tabular-nums text-[11px] w-[72px] text-right hidden md:inline"
                        style={{ color: "var(--text-muted)" }}
                      >
                        {r.files ?? 0} files
                      </span>
                      <Tag tone={stale ? "amber" : r.stale === null ? "neutral" : "green"}>
                        {stale ? "stale" : r.stale === null ? "untracked" : "in sync"}
                      </Tag>
                      <Button
                        variant="ghost"
                        size="xs"
                        icon={<RotateCw size={11} />}
                        loading={refreshingRepo === r.repo}
                        aria-label={`Refresh ${r.repo}`}
                        onClick={() => handleQuickRefresh(r.repo)}
                      />
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* GitLab single-line status bar */}
          <section className="px-5 py-4">
            <div className="mb-2 flex items-center justify-between">
              <SectionLabel>GitLab</SectionLabel>
            </div>
            {gitlabError && (
              <InlineAlert
                tone="error"
                title="GitLab status check failed"
                description={gitlabError}
                className="mb-3"
              />
            )}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <StatusDot
                  state={
                    gitlabState === "connected"
                      ? "running"
                      : gitlabState === "error"
                      ? "error"
                      : "stopped"
                  }
                />
                <GitBranch size={14} style={{ color: "var(--text-muted)" }} />
                <span className="text-[12.5px] font-medium">
                  {gitlabState === "loading"
                    ? "Checking…"
                    : gitlabState === "connected"
                    ? "Connected"
                    : gitlabState === "error"
                    ? "Connection error"
                    : "Not connected"}
                </span>
                {activeProject && (
                  <>
                    <span style={{ color: "var(--text-muted)" }}>·</span>
                    <span className="font-mono text-[12px] truncate" style={{ color: "var(--text-secondary)" }}>
                      {activeProject.path_with_namespace}
                    </span>
                    {activeProject.local_repo && <Tag tone="green">local clone</Tag>}
                  </>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                {gitlabState === "connected" ? (
                  <>
                    <Button size="xs" onClick={() => onNavigate("gitlab")}>
                      Open GitLab
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() => onNavigate("settings", "mcp-config")}
                    >
                      MCP Config
                    </Button>
                  </>
                ) : (
                  <Button
                    size="xs"
                    variant="primary"
                    onClick={() => onNavigate("settings", "connection")}
                  >
                    Configure GitLab
                  </Button>
                )}
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
