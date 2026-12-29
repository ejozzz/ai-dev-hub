import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Search,
  Home,
  Cpu,
  GitBranch,
  Server,
  Database,
  Monitor,
  Brain,
  FileSearch,
  Settings,
  Play,
  Square,
  RotateCw,
  Sun,
  Moon,
  CornerDownLeft,
} from "lucide-react";
import type { EngineStatusMap, ManagedEngineKey, View } from "../../App";
import type { SettingsTab } from "../SettingsScreen";
import type { Theme } from "../../theme";
import { StatusDot } from "./primitives";

interface PaletteAction {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: React.ReactNode;
  run: () => void;
}

export function CommandPalette({
  open,
  onClose,
  onNavigate,
  engineStatuses,
  onEngineAction,
  theme,
  onToggleTheme,
}: {
  open: boolean;
  onClose: () => void;
  onNavigate: (v: View, tab?: SettingsTab) => void;
  engineStatuses: EngineStatusMap;
  onEngineAction: (key: ManagedEngineKey, action: "start" | "stop" | "restart") => void;
  theme: Theme;
  onToggleTheme: () => void;
}) {
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIdx(0);
      window.setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  const actions = useMemo<PaletteAction[]>(() => {
    const nav: PaletteAction[] = [
      { id: "nav-home", group: "Navigate", label: "Home", hint: "Mission control", icon: <Home size={14} />, run: () => onNavigate("dashboard") },
      { id: "nav-engine", group: "Navigate", label: "Hub Engine", hint: "Repos & index", icon: <Cpu size={14} />, run: () => onNavigate("engine") },
      { id: "nav-gitlab", group: "Navigate", label: "GitLab", hint: "MRs, compare, audit", icon: <GitBranch size={14} />, run: () => onNavigate("gitlab") },
      { id: "nav-rhel", group: "Navigate", label: "RHEL Server", hint: "SSH console", icon: <Server size={14} />, run: () => onNavigate("rhel") },
      { id: "nav-db", group: "Navigate", label: "Database", hint: "Oracle & MongoDB workbench", icon: <Database size={14} />, run: () => onNavigate("db") },
      { id: "nav-win", group: "Navigate", label: "Windows Server", hint: "WinRM / IIS", icon: <Monitor size={14} />, run: () => onNavigate("win") },
      { id: "nav-memory", group: "Navigate", label: "Memory Engine", hint: "Recall & style", icon: <Brain size={14} />, run: () => onNavigate("memory") },
      { id: "nav-logs", group: "Navigate", label: "Log Reader", hint: "Incident archives", icon: <FileSearch size={14} />, run: () => onNavigate("logreader") },
      { id: "nav-settings", group: "Navigate", label: "Settings", hint: "Connections & prefs", icon: <Settings size={14} />, run: () => onNavigate("settings", "connection") },
      { id: "nav-mcp", group: "Navigate", label: "MCP Config Generator", hint: "Copy IDE config", icon: <Settings size={14} />, run: () => onNavigate("settings", "mcp-config") },
    ];

    const engines: { key: ManagedEngineKey; name: string }[] = [
      { key: "engine", name: "Hub Engine" },
      { key: "rhel", name: "RHEL Server" },
      { key: "db", name: "Database" },
      { key: "win", name: "Windows Server" },
      { key: "memory", name: "Memory Engine" },
      { key: "logreader", name: "Log Reader" },
    ];

    const engActions: PaletteAction[] = engines.flatMap((e) => {
      const running = engineStatuses[e.key].status === "running";
      return running
        ? [
            {
              id: `eng-restart-${e.key}`,
              group: "Engines",
              label: `Restart ${e.name}`,
              icon: <RotateCw size={13} />,
              run: () => onEngineAction(e.key, "restart"),
            },
            {
              id: `eng-stop-${e.key}`,
              group: "Engines",
              label: `Stop ${e.name}`,
              icon: <Square size={12} />,
              run: () => onEngineAction(e.key, "stop"),
            },
          ]
        : [
            {
              id: `eng-start-${e.key}`,
              group: "Engines",
              label: `Start ${e.name}`,
              icon: <Play size={13} />,
              run: () => onEngineAction(e.key, "start"),
            },
          ];
    });

    const prefs: PaletteAction[] = [
      {
        id: "pref-theme",
        group: "Preferences",
        label: theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode",
        icon: theme === "dark" ? <Sun size={14} /> : <Moon size={14} />,
        run: onToggleTheme,
      },
    ];

    return [...nav, ...engActions, ...prefs];
  }, [engineStatuses, onEngineAction, onNavigate, onToggleTheme, theme]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.group.toLowerCase().includes(q) ||
        (a.hint && a.hint.toLowerCase().includes(q))
    );
  }, [actions, query]);

  useEffect(() => {
    setActiveIdx(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((i) => (filtered.length ? (i + 1) % filtered.length : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((i) => (filtered.length ? (i - 1 + filtered.length) % filtered.length : 0));
      } else if (e.key === "Enter" && filtered[activeIdx]) {
        e.preventDefault();
        filtered[activeIdx].run();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, filtered, activeIdx, onClose]);

  if (!open) return null;

  let lastGroup = "";

  return (
    <div
      className="fixed inset-0 z-[920] flex items-start justify-center pt-[14vh] px-4"
      style={{ background: "var(--overlay-backdrop)" }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="animate-modal flex w-full max-w-[540px] flex-col overflow-hidden rounded-[8px] border"
        style={{
          background: "var(--bg-elevated)",
          borderColor: "var(--border-strong)",
          boxShadow: "var(--shadow-float)",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex h-[44px] items-center gap-2.5 border-b px-3.5"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <Search size={14} style={{ color: "var(--text-muted)" }} />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to screen, start engine, or toggle theme…"
            className="w-full bg-transparent text-[13px] outline-none placeholder:text-[var(--text-muted)]"
          />
          <button
            type="button"
            onClick={onClose}
            className="font-mono rounded border px-1.5 py-0.5 text-[10px] cursor-pointer"
            style={{ borderColor: "var(--border-hairline)", color: "var(--text-muted)" }}
          >
            ESC
          </button>
        </div>

        <div className="max-h-[340px] overflow-y-auto p-1.5">
          {filtered.length === 0 ? (
            <div className="px-3 py-8 text-center text-[12px]" style={{ color: "var(--text-muted)" }}>
              No commands match “{query}”.
            </div>
          ) : (
            filtered.map((a, idx) => {
              const showGroup = a.group !== lastGroup;
              lastGroup = a.group;
              const active = idx === activeIdx;
              const isEngine = a.id.startsWith("eng-");
              const engKey = isEngine ? (a.id.split("-")[2] as ManagedEngineKey) : null;
              return (
                <React.Fragment key={a.id}>
                  {showGroup && (
                    <div
                      className="px-2.5 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-[0.06em]"
                      style={{ color: "var(--text-muted)" }}
                    >
                      {a.group}
                    </div>
                  )}
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={() => {
                      a.run();
                      onClose();
                    }}
                    className="flex h-[32px] w-full items-center gap-2.5 rounded-[5px] px-2.5 text-left text-[12.5px] cursor-pointer"
                    style={{
                      background: active ? "var(--bg-active)" : "transparent",
                      color: active ? "var(--text-primary)" : "var(--text-secondary)",
                    }}
                  >
                    <span className="shrink-0 opacity-80">{a.icon}</span>
                    <span className="min-w-0 flex-1 truncate font-medium" style={{ color: "var(--text-primary)" }}>
                      {a.label}
                    </span>
                    {engKey && (
                      <StatusDot
                        state={
                          engineStatuses[engKey].status === "running"
                            ? "running"
                            : engineStatuses[engKey].status === "error"
                            ? "error"
                            : "stopped"
                        }
                      />
                    )}
                    {a.hint && (
                      <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                        {a.hint}
                      </span>
                    )}
                    {active && <CornerDownLeft size={12} style={{ color: "var(--text-muted)" }} />}
                  </button>
                </React.Fragment>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
