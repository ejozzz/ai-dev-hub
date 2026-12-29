import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Home,
  Cpu,
  GitBranch,
  Server,
  Database,
  Monitor,
  Brain,
  FileSearch,
  Settings,
  Search,
  Sun,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import pkg from "../package.json";
import brandMark from "./assets/ai_dev_hub_mark.png";
import { Dashboard } from "./components/Dashboard";
import { EngineScreen } from "./components/EngineScreen";
import { GitlabScreen } from "./components/GitlabScreen";
import { RhelScreen } from "./components/RhelScreen";
import { DbScreen } from "./components/DbScreen";
import { WinScreen } from "./components/WinScreen";
import { MemoryScreen } from "./components/MemoryScreen";
import { LogReaderScreen } from "./components/LogReaderScreen";
import { SettingsScreen, type SettingsTab } from "./components/SettingsScreen";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { OverlayProvider, useOverlay } from "./components/ui/Overlay";
import { CommandPalette } from "./components/ui/CommandPalette";
import { StatusDot, cn, Kbd } from "./components/ui/primitives";
import { WindowControls } from "./components/ui/WindowControls";
import {
  type EngineStatus,
  dbRestart,
  dbStart,
  dbStatus,
  dbStop,
  engineRestart,
  engineStart,
  engineStatus,
  engineStop,
  logreaderRestart,
  logreaderStart,
  logreaderStatus,
  logreaderStop,
  memoryRestart,
  memoryStart,
  memoryStatus,
  memoryStop,
  rhelRestart,
  rhelStart,
  rhelStatus,
  rhelStop,
  winRestart,
  winStart,
  winStatus,
  winStop,
} from "./api/backend";
import { useIndexJobs } from "./hooks/useIndexJobs";
import { useGitlabProject } from "./store/gitlabProject";
import { useTheme } from "./theme";

export type View =
  | "dashboard"
  | "engine"
  | "gitlab"
  | "rhel"
  | "db"
  | "win"
  | "memory"
  | "logreader"
  | "settings";

export type ManagedEngineKey = "engine" | "rhel" | "db" | "win" | "memory" | "logreader";
export type EngineStatusMap = Record<ManagedEngineKey, EngineStatus>;

const ENGINE_API: Record<
  ManagedEngineKey,
  {
    status: () => Promise<EngineStatus>;
    start: () => Promise<EngineStatus>;
    stop: () => Promise<EngineStatus>;
    restart: () => Promise<EngineStatus>;
  }
> = {
  engine: { status: engineStatus, start: engineStart, stop: engineStop, restart: engineRestart },
  rhel: { status: rhelStatus, start: rhelStart, stop: rhelStop, restart: rhelRestart },
  db: { status: dbStatus, start: dbStart, stop: dbStop, restart: dbRestart },
  win: { status: winStatus, start: winStart, stop: winStop, restart: winRestart },
  memory: { status: memoryStatus, start: memoryStart, stop: memoryStop, restart: memoryRestart },
  logreader: {
    status: logreaderStatus,
    start: logreaderStart,
    stop: logreaderStop,
    restart: logreaderRestart,
  },
};

const INITIAL_STATUSES: EngineStatusMap = {
  engine: { status: "stopped" },
  rhel: { status: "stopped" },
  db: { status: "stopped" },
  win: { status: "stopped" },
  memory: { status: "stopped" },
  logreader: { status: "stopped" },
};

const VIEW_LABELS: Record<View, string> = {
  dashboard: "Home",
  engine: "Hub Engine",
  gitlab: "GitLab",
  rhel: "RHEL Server",
  db: "Database",
  win: "Windows Server",
  memory: "Memory Engine",
  logreader: "Log Reader",
  settings: "Settings",
};

function BrandGlyph() {
  return (
    <img
      src={brandMark}
      alt=""
      aria-hidden="true"
      draggable={false}
      className="h-[24px] w-[24px] shrink-0 object-contain select-none"
    />
  );
}

function Shell() {
  const { toast } = useOverlay();
  const [theme, setTheme] = useTheme();
  const [view, setView] = useState<View>("dashboard");
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("connection");
  const [visited, setVisited] = useState<Set<View>>(() => new Set<View>(["dashboard"]));
  const [statuses, setStatuses] = useState<EngineStatusMap>(INITIAL_STATUSES);
  const [busyEngines, setBusyEngines] = useState<Partial<Record<ManagedEngineKey, boolean>>>({});
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth < 900 : false
  );
  const wasNarrowRef = useRef(
    typeof window !== "undefined" ? window.innerWidth < 900 : false
  );

  // Global Ctrl+K / Cmd+K palette and Ctrl+B / Cmd+B sidebar toggle shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        setCollapsed((c) => !c);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Auto-collapse on narrow resize without fighting manual toggles
  useEffect(() => {
    const onResize = () => {
      const narrow = window.innerWidth < 900;
      if (narrow !== wasNarrowRef.current) {
        wasNarrowRef.current = narrow;
        setCollapsed(narrow);
      }
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const navigate = useCallback((nextView: View, targetSettingsTab?: SettingsTab) => {
    if (nextView === "settings" && targetSettingsTab) {
      setSettingsTab(targetSettingsTab);
    }
    setView(nextView);
    setVisited((prev) => {
      if (prev.has(nextView)) return prev;
      const next = new Set(prev);
      next.add(nextView);
      return next;
    });
  }, []);

  const updateOneStatus = useCallback((key: ManagedEngineKey, s: EngineStatus) => {
    setStatuses((prev) => {
      const cur = prev[key];
      const same =
        cur.status === s.status &&
        (cur.status !== "running" ||
          (s.status === "running" && cur.pid === s.pid && cur.engine_path === s.engine_path)) &&
        (cur.status !== "error" || (s.status === "error" && cur.message === s.message));
      return same ? prev : { ...prev, [key]: s };
    });
  }, []);

  const refreshAllEngines = useCallback(async () => {
    const keys = Object.keys(ENGINE_API) as ManagedEngineKey[];
    const results = await Promise.allSettled(keys.map((k) => ENGINE_API[k].status()));
    setStatuses((prev) => {
      let changed = false;
      const next: EngineStatusMap = { ...prev };
      results.forEach((res, i) => {
        const key = keys[i];
        const s: EngineStatus =
          res.status === "fulfilled"
            ? res.value
            : { status: "error", message: String(res.reason) };
        const cur = prev[key];
        const same =
          cur.status === s.status &&
          (cur.status !== "running" ||
            (s.status === "running" && cur.pid === s.pid && cur.engine_path === s.engine_path)) &&
          (cur.status !== "error" || (s.status === "error" && cur.message === s.message));
        if (!same) {
          next[key] = s;
          changed = true;
        }
      });
      return changed ? next : prev;
    });
  }, []);

  useEffect(() => {
    refreshAllEngines();
    const t = window.setInterval(refreshAllEngines, 4500);
    return () => window.clearInterval(t);
  }, [refreshAllEngines]);

  const runEngineAction = useCallback(
    async (key: ManagedEngineKey, action: "start" | "stop" | "restart") => {
      setBusyEngines((b) => ({ ...b, [key]: true }));
      try {
        const s = await ENGINE_API[key][action]();
        updateOneStatus(key, s);
        if (s.status === "error") {
          toast.error(`${VIEW_LABELS[key]}: ${s.message}`);
        }
      } catch (e) {
        updateOneStatus(key, { status: "error", message: String(e) });
        toast.error(`${VIEW_LABELS[key]}: ${String(e)}`);
        throw e;
      } finally {
        setBusyEngines((b) => ({ ...b, [key]: false }));
      }
    },
    [toast, updateOneStatus]
  );

  // Hydrate persisted active GitLab project
  const hydrateProject = useGitlabProject((s) => s.hydrate);
  const activeProject = useGitlabProject((s) => s.active);
  useEffect(() => {
    hydrateProject();
  }, [hydrateProject]);

  const engineRunning = statuses.engine.status === "running";
  const { jobsByRepo, activeCount, pollError, poll: pollJobs } = useIndexJobs(engineRunning);

  const shortProject = activeProject?.path_with_namespace.split("/").pop() ?? null;

  const NavItem = ({
    id,
    label,
    icon,
    engineKey,
    right,
  }: {
    id: View;
    label: string;
    icon: React.ReactNode;
    engineKey?: ManagedEngineKey;
    right?: React.ReactNode;
  }) => {
    const active = view === id;
    const led = engineKey ? statuses[engineKey] : null;
    return (
      <button
        type="button"
        onClick={() => navigate(id)}
        title={collapsed ? label : undefined}
        aria-current={active ? "page" : undefined}
        className="wb-ease group flex h-[28px] w-full items-center gap-2.5 rounded-[5px] px-2 text-left text-[12.5px] cursor-pointer overflow-hidden whitespace-nowrap"
        style={{
          background: active ? "var(--bg-active)" : "transparent",
          color: active ? "var(--text-primary)" : "var(--text-secondary)",
          fontWeight: active ? 500 : 400,
        }}
      >
        <span
          className="shrink-0 relative inline-flex w-[16px] items-center justify-center"
          style={{ color: active ? "var(--text-primary)" : "var(--text-muted)" }}
        >
          {icon}
          <span
            aria-hidden="true"
            className="wb-ease absolute -right-1 -top-1 h-[5px] w-[5px] rounded-full"
            style={{
              background: "var(--led-green)",
              opacity: collapsed && led && led.status === "running" ? 1 : 0,
            }}
          />
        </span>
        <span
          className="flex min-w-0 flex-1 items-center gap-2 overflow-hidden"
          style={{
            opacity: collapsed ? 0 : 1,
            transition: "opacity 160ms cubic-bezier(0.22, 1, 0.36, 1)",
          }}
        >
          <span className="min-w-0 flex-1 truncate">{label}</span>
          {right}
          {led && (
            <StatusDot
              state={
                busyEngines[engineKey!]
                  ? "busy"
                  : led.status === "running"
                  ? "running"
                  : led.status === "error"
                  ? "error"
                  : "stopped"
              }
            />
          )}
        </span>
      </button>
    );
  };

  const GroupHeader = ({ label }: { label: string }) => (
    <div className="relative h-[24px] shrink-0 overflow-hidden">
      <div
        className="px-2 pt-2.5 text-[10px] font-semibold uppercase tracking-[0.06em] whitespace-nowrap"
        style={{
          color: "var(--text-muted)",
          opacity: collapsed ? 0 : 1,
          transition: "opacity 140ms cubic-bezier(0.22, 1, 0.36, 1)",
        }}
      >
        {label}
      </div>
      <div
        className="absolute left-2 right-2 top-1/2 h-px"
        style={{
          background: "var(--border-hairline)",
          opacity: collapsed ? 1 : 0,
          transition: "opacity 140ms cubic-bezier(0.22, 1, 0.36, 1)",
        }}
      />
    </div>
  );

  return (
    <div className="flex h-screen w-screen overflow-hidden" style={{ background: "var(--bg-canvas)" }}>
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      <div className="sr-only" aria-live="polite">
        Navigated to {VIEW_LABELS[view]}
      </div>

      {/* Left Sidebar Rail — fixed-width inner content glides smoothly under clipped width */}
      <aside
        aria-label="Primary navigation"
        className="flex h-full shrink-0 flex-col overflow-hidden border-r select-none"
        style={{
          width: collapsed ? 48 : 216,
          background: "var(--bg-rail)",
          borderColor: "var(--border-hairline)",
          transition: "width 220ms cubic-bezier(0.22, 1, 0.36, 1)",
        }}
      >
        <div className="flex h-full w-[216px] shrink-0 flex-col">
          {/* Brand + top Expand/Collapse toggle (always in the top-left spot) */}
          <div
            data-tauri-drag-region
            className="flex h-[44px] shrink-0 items-center justify-between border-b px-3"
            style={{ borderColor: "var(--border-hairline)" }}
          >
            <button
              type="button"
              onClick={() => collapsed && setCollapsed(false)}
              title={collapsed ? "Expand sidebar (Ctrl+B)" : undefined}
              className={cn(
                "flex items-center gap-2 min-w-0",
                collapsed ? "cursor-pointer" : "cursor-default"
              )}
            >
              <BrandGlyph />
              <span
                data-tauri-drag-region
                className="truncate text-[13px] font-semibold tracking-[-0.015em] whitespace-nowrap"
                style={{
                  opacity: collapsed ? 0 : 1,
                  transition: "opacity 150ms cubic-bezier(0.22, 1, 0.36, 1)",
                }}
              >
                AI Dev Hub
              </span>
            </button>
            <button
              type="button"
              aria-label="Collapse sidebar"
              title="Collapse sidebar (Ctrl+B)"
              onClick={() => setCollapsed(true)}
              className="wb-ease inline-flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[4px] cursor-pointer hover:bg-[var(--bg-hover)]"
              style={{
                color: "var(--text-muted)",
                opacity: collapsed ? 0 : 1,
                pointerEvents: collapsed ? "none" : "auto",
              }}
            >
              <PanelLeftClose size={13} />
            </button>
          </div>

          {/* Visible Expand button right at top when collapsed */}
          {collapsed && (
            <div className="shrink-0 px-2 pt-2">
              <button
                type="button"
                aria-label="Expand sidebar"
                title="Expand sidebar (Ctrl+B)"
                onClick={() => setCollapsed(false)}
                className="wb-ease flex h-[28px] w-[32px] items-center justify-center rounded-[5px] border cursor-pointer hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                style={{
                  background: "var(--bg-elevated)",
                  borderColor: "var(--border-hairline)",
                  color: "var(--text-secondary)",
                }}
              >
                <PanelLeftOpen size={13} />
              </button>
            </div>
          )}

          {/* Ctrl+K trigger */}
          <div className="shrink-0 px-2 pt-2">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              aria-label="Open command palette"
              title={collapsed ? "Search (Ctrl+K)" : undefined}
              className="wb-ease flex h-[28px] items-center gap-2 rounded-[5px] border px-2 text-[11.5px] cursor-pointer hover:border-[var(--border-strong)] overflow-hidden whitespace-nowrap"
              style={{
                width: collapsed ? 32 : "100%",
                background: "var(--bg-elevated)",
                borderColor: "var(--border-hairline)",
                color: "var(--text-muted)",
                transition:
                  "width 220ms cubic-bezier(0.22, 1, 0.36, 1), border-color 120ms cubic-bezier(0.2, 0, 0, 1)",
              }}
            >
              <Search size={12} className="shrink-0" />
              <span
                className="flex flex-1 items-center justify-between gap-2 overflow-hidden"
                style={{
                  opacity: collapsed ? 0 : 1,
                  transition: "opacity 140ms cubic-bezier(0.22, 1, 0.36, 1)",
                }}
              >
                <span>Search…</span>
                <Kbd>Ctrl K</Kbd>
              </span>
            </button>
          </div>

          {/* Nav items */}
          <nav className="flex-1 overflow-y-auto overflow-x-hidden px-2 py-2 flex flex-col gap-0.5 min-h-0">
            <NavItem id="dashboard" label="Home" icon={<Home size={14} />} />

            <GroupHeader label="Workspace" />
            <NavItem
              id="engine"
              label="Hub Engine"
              icon={<Cpu size={14} />}
              engineKey="engine"
              right={
                activeCount > 0 ? (
                  <span
                    className="font-mono tabular-nums rounded px-1 text-[10px] font-semibold"
                    style={{ background: "var(--accent-soft)", color: "var(--accent)" }}
                  >
                    {activeCount}
                  </span>
                ) : undefined
              }
            />
            <NavItem
              id="gitlab"
              label="GitLab"
              icon={<GitBranch size={14} />}
              right={
                shortProject ? (
                  <span
                    className="font-mono truncate max-w-[66px] text-[10.5px]"
                    style={{ color: "var(--text-muted)" }}
                    title={activeProject?.path_with_namespace}
                  >
                    {shortProject}
                  </span>
                ) : undefined
              }
            />

            <GroupHeader label="Connectors" />
            <NavItem id="rhel" label="RHEL" icon={<Server size={14} />} engineKey="rhel" />
            <NavItem id="db" label="Database" icon={<Database size={14} />} engineKey="db" />
            <NavItem id="win" label="Windows" icon={<Monitor size={14} />} engineKey="win" />

            <GroupHeader label="Diagnostics" />
            <NavItem id="memory" label="Memory" icon={<Brain size={14} />} engineKey="memory" />
            <NavItem
              id="logreader"
              label="Log Reader"
              icon={<FileSearch size={14} />}
              engineKey="logreader"
            />

            <div className="mt-auto pt-2">
              <div className="mb-1.5 h-px mx-0.5" style={{ background: "var(--border-hairline)" }} />
              <NavItem id="settings" label="Settings" icon={<Settings size={14} />} />
            </div>
          </nav>

          {/* Compact footer */}
          <div
            className="flex h-[34px] shrink-0 items-center justify-between border-t px-3 text-[11px] overflow-hidden whitespace-nowrap"
            style={{ borderColor: "var(--border-hairline)", color: "var(--text-muted)" }}
          >
            {collapsed ? (
              <button
                type="button"
                aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
                className="wb-ease inline-flex h-[22px] w-[24px] items-center justify-center rounded-[4px] cursor-pointer hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              >
                {theme === "dark" ? <Sun size={12} /> : <Moon size={12} />}
              </button>
            ) : (
              <>
                <span className="font-mono tabular-nums">v{pkg.version}</span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                    title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                    onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
                    className="wb-ease inline-flex h-[22px] w-[22px] items-center justify-center rounded-[4px] cursor-pointer hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                  >
                    {theme === "dark" ? <Sun size={12} /> : <Moon size={12} />}
                  </button>
                  <span className="text-[10.5px]">local</span>
                </div>
              </>
            )}
          </div>
        </div>
      </aside>

      {/* Main Full-Bleed Workspace Canvas */}
      <main id="main-content" className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
        <div className={cn("flex-1 min-h-0 flex flex-col", view !== "dashboard" && "hidden")}>
          <ErrorBoundary key="dashboard">
            <Dashboard
              engineStatuses={statuses}
              busyEngines={busyEngines}
              jobsByRepo={jobsByRepo}
              activeCount={activeCount}
              onEngineAction={runEngineAction}
              onNavigate={navigate}
              onOpenPalette={() => setPaletteOpen(true)}
            />
          </ErrorBoundary>
        </div>

        {visited.has("engine") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "engine" && "hidden")}>
            <ErrorBoundary key="engine">
              <EngineScreen
                status={statuses.engine}
                jobsByRepo={jobsByRepo}
                activeCount={activeCount}
                pollError={pollError}
                onPollJobs={pollJobs}
                onStart={() => runEngineAction("engine", "start")}
                onStop={() => runEngineAction("engine", "stop")}
                onRestart={() => runEngineAction("engine", "restart")}
              />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("gitlab") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "gitlab" && "hidden")}>
            <ErrorBoundary key="gitlab">
              <GitlabScreen onNavigate={navigate} />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("rhel") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "rhel" && "hidden")}>
            <ErrorBoundary key="rhel">
              <RhelScreen
                status={statuses.rhel}
                onStart={() => runEngineAction("rhel", "start")}
                onStop={() => runEngineAction("rhel", "stop")}
                onRestart={() => runEngineAction("rhel", "restart")}
              />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("db") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "db" && "hidden")}>
            <ErrorBoundary key="db">
              <DbScreen
                status={statuses.db}
                onStart={() => runEngineAction("db", "start")}
                onStop={() => runEngineAction("db", "stop")}
                onRestart={() => runEngineAction("db", "restart")}
              />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("win") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "win" && "hidden")}>
            <ErrorBoundary key="win">
              <WinScreen
                status={statuses.win}
                onStart={() => runEngineAction("win", "start")}
                onStop={() => runEngineAction("win", "stop")}
                onRestart={() => runEngineAction("win", "restart")}
              />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("memory") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "memory" && "hidden")}>
            <ErrorBoundary key="memory">
              <MemoryScreen
                status={statuses.memory}
                onStart={() => runEngineAction("memory", "start")}
                onStop={() => runEngineAction("memory", "stop")}
                onRestart={() => runEngineAction("memory", "restart")}
              />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("logreader") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "logreader" && "hidden")}>
            <ErrorBoundary key="logreader">
              <LogReaderScreen
                status={statuses.logreader}
                onStart={() => runEngineAction("logreader", "start")}
                onStop={() => runEngineAction("logreader", "stop")}
                onRestart={() => runEngineAction("logreader", "restart")}
              />
            </ErrorBoundary>
          </div>
        )}

        {visited.has("settings") && (
          <div className={cn("flex-1 min-h-0 flex flex-col", view !== "settings" && "hidden")}>
            <ErrorBoundary key="settings">
              <SettingsScreen activeTab={settingsTab} onTabChange={setSettingsTab} />
            </ErrorBoundary>
          </div>
        )}
      </main>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNavigate={navigate}
        engineStatuses={statuses}
        onEngineAction={(k, a) => {
          runEngineAction(k, a).catch(() => {});
        }}
        theme={theme}
        onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
      />

      <WindowControls />
    </div>
  );
}

export default function App() {
  return (
    <OverlayProvider>
      <Shell />
    </OverlayProvider>
  );
}
