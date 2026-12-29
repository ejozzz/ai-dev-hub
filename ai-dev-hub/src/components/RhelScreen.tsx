import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Plus,
  RotateCw,
  Trash2,
  Server,
  Terminal,
  Cpu,
  Unplug,
  Folder,
  FileText,
  ArrowUp,
  Home,
  Search,
  Link2,
  X,
  FolderSync,
  Copy,
  FilePenLine,
  ScrollText,
} from "lucide-react";
import {
  EngineStatus,
  rhelDisconnect,
  rhelGetSystemInfo,
  rhelListHosts,
  rhelRemoveCredentials,
  rhelRunCommand,
  rhelSaveCredentials,
  rhelSetActiveHost,
} from "../api/backend";
import { EngineHeaderBar } from "./ui/EngineHeaderBar";
import {
  Button,
  EmptyState,
  Field,
  InlineAlert,
  Input,
  SectionLabel,
  Spinner,
  StatusDot,
  Tag,
  cn,
} from "./ui/primitives";
import { Modal, useOverlay } from "./ui/Overlay";
import { PtyConnState, RhelTerminalHandle, RhelTerminalTab } from "./RhelTerminalTab";
import { RemoteFileModal } from "./RemoteFileModal";

interface HostRow {
  alias: string;
  host?: string;
  username?: string;
  port?: number;
  active?: boolean;
}

interface RemoteEntry {
  name: string;
  isDir: boolean;
  isLink: boolean;
  size: number;
  perms: string;
  modified: string;
}

interface SshTab {
  id: string;
  alias: string;
  label: string;
  hostLabel?: string;
  state: PtyConnState;
  cwd?: string;
}

function toHostRows(result: Record<string, unknown>): HostRow[] {
  const activeAlias = result?.active_alias != null ? String(result.active_alias) : null;
  const raw = (result?.hosts ?? result?.aliases ?? []) as unknown;
  if (!Array.isArray(raw)) return [];
  return raw.map((item, i) => {
    if (typeof item === "string") return { alias: item, active: activeAlias === item };
    const obj = (item ?? {}) as Record<string, unknown>;
    const alias = String(obj.alias ?? obj.name ?? `host-${i}`);
    return {
      alias,
      host: obj.host != null ? String(obj.host) : undefined,
      username: obj.username != null ? String(obj.username) : undefined,
      port: typeof obj.port === "number" ? obj.port : undefined,
      active: activeAlias != null ? alias === activeAlias : Boolean(obj.is_active ?? obj.active),
    };
  });
}

function shellQuote(path: string): string {
  return `'${path.replace(/'/g, "'\\''")}'`;
}

function normalizePosixPath(path: string): string {
  const p = path.replace(/\\/g, "/");
  const isAbs = p.startsWith("/");
  const parts = p.split("/");
  const out: string[] = [];
  for (const part of parts) {
    if (!part || part === ".") continue;
    if (part === "..") {
      if (out.length > 0) out.pop();
    } else {
      out.push(part);
    }
  }
  return (isAbs ? "/" : "") + out.join("/") || "/";
}

function joinRemotePath(cwd: string, target: string): string {
  if (!target || target === "~") return "~";
  if (target.startsWith("/")) return normalizePosixPath(target);
  if (target.startsWith("~/")) return target;
  return normalizePosixPath(`${cwd.replace(/\/+$/, "")}/${target}`);
}

function parentPath(cwd: string): string {
  if (!cwd || cwd === "/" || cwd === "~") return "/";
  const cleaned = cwd.replace(/\/+$/, "");
  const idx = cleaned.lastIndexOf("/");
  if (idx <= 0) return "/";
  return cleaned.slice(0, idx);
}

function fmtBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} K`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} M`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} G`;
}

/** Parse POSIX `ls -la --color=never` output into structured remote entries. */
function parseLsOutput(stdout: string): RemoteEntry[] {
  const entries: RemoteEntry[] = [];
  for (const line of stdout.split(/\r?\n/)) {
    if (!line || line.startsWith("total ")) continue;
    const m = line.match(
      /^([dlbcps-][rwxstST-]{9}[.+@]?)\s+\d+\s+\S+\s+\S+\s+(\d+)\s+(\S+\s+\S+\s+\S+)\s+(.+)$/
    );
    if (!m) continue;
    const perms = m[1];
    const size = Number(m[2]) || 0;
    const modified = m[3];
    let rawName = m[4].trim();
    const isDir = perms.startsWith("d");
    const isLink = perms.startsWith("l");
    if (isLink && rawName.includes(" -> ")) {
      rawName = rawName.split(" -> ")[0].trim();
    }
    if (rawName === "." || rawName === "..") continue;
    entries.push({ name: rawName, isDir, isLink, size, perms, modified });
  }
  entries.sort((a, b) => {
    if (a.isDir !== b.isDir) return a.isDir ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
  return entries;
}

let tabSeq = 1;

function stateToDot(state: PtyConnState): "running" | "busy" | "stopped" | "error" {
  if (state === "connected") return "running";
  if (state === "connecting") return "busy";
  if (state === "error") return "error";
  return "stopped";
}

/**
 * MobaXterm-style RHEL SSH Workbench:
 * - Left rail: Saved Hosts + live Remote Folder Browser (SFTP-style)
 * - Right canvas: Real multi-tab interactive SSH PTY sessions (xterm.js over russh)
 *   supporting sudo prompts, vim/nano/top/htop, Tab completion, Ctrl+C/D/Z,
 *   tail -f, persistent shell state, and dynamic resizing.
 */
export function RhelScreen({
  status,
  onStart,
  onStop,
  onRestart,
}: {
  status: EngineStatus;
  onStart: () => Promise<void>;
  onStop: () => Promise<void>;
  onRestart: () => Promise<void>;
}) {
  const { toast, confirm } = useOverlay();
  const running = status.status === "running";

  const [hosts, setHosts] = useState<HostRow[]>([]);
  const [selectedAlias, setSelectedAlias] = useState("");
  const [loadingHosts, setLoadingHosts] = useState(false);
  const [hostError, setHostError] = useState<string | null>(null);
  const [activatingAlias, setActivatingAlias] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [view, setView] = useState<"terminal" | "sysinfo">("terminal");

  // Real multi-tab interactive SSH sessions
  const [tabs, setTabs] = useState<SshTab[]>([]);
  const [activeTabId, setActiveTabId] = useState<string>("");
  const termRefs = useRef<Map<string, RhelTerminalHandle>>(new Map());

  // Remote folder browser (MobaXterm-style)
  const [cwd, setCwd] = useState<string>("/");
  const [pathInput, setPathInput] = useState<string>("/");
  const [homeDir, setHomeDir] = useState<string>("/");
  const [entries, setEntries] = useState<RemoteEntry[]>([]);
  const [selectedEntry, setSelectedEntry] = useState<string | null>(null);
  const [followTerm, setFollowTerm] = useState(true);
  const [fsFilter, setFsFilter] = useState("");
  const [fsLoading, setFsLoading] = useState(false);
  const [fsError, setFsError] = useState<string | null>(null);
  const cwdSyncTimerRef = useRef<number | undefined>(undefined);
  const lastBrowsedRef = useRef<{ alias: string; path: string }>({ alias: "", path: "" });
  const browseSeqRef = useRef(0);

  // Sysinfo
  const [sysInfo, setSysInfo] = useState<string | null>(null);
  const [sysErr, setSysErr] = useState<string | null>(null);
  const [sysBusy, setSysBusy] = useState(false);

  // Remote file editor modal & context menu
  const [editingFile, setEditingFile] = useState<{ alias: string; path: string } | null>(null);
  const [ctxMenu, setCtxMenu] = useState<{
    x: number;
    y: number;
    entry: RemoteEntry;
    fullPath: string;
  } | null>(null);

  useEffect(() => {
    if (!ctxMenu) return;
    const close = () => setCtxMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", close);
    };
  }, [ctxMenu]);

  const selectedHost = useMemo(
    () => hosts.find((h) => h.alias === selectedAlias) ?? null,
    [hosts, selectedAlias]
  );

  const activeTab = useMemo(
    () => tabs.find((t) => t.id === activeTabId) ?? null,
    [tabs, activeTabId]
  );

  const shortDir = useMemo(() => {
    if (!cwd || cwd === "/") return "/";
    if (homeDir && cwd === homeDir) return "~";
    const parts = cwd.split("/").filter(Boolean);
    return parts[parts.length - 1] ?? "/";
  }, [cwd, homeDir]);

  const openNewTab = useCallback(
    (alias: string, hostRow?: HostRow | null) => {
      if (!alias) return;
      const h = hostRow ?? hosts.find((x) => x.alias === alias);
      const count = tabs.filter((t) => t.alias === alias).length;
      const id = `ssh-tab-${tabSeq++}`;
      const label = count === 0 ? alias : `${alias} (${count + 1})`;
      const hostLabel = h?.host ? `${h.username ? `${h.username}@` : ""}${h.host}` : undefined;
      setTabs((prev) => [...prev, { id, alias, label, hostLabel, state: "connecting" }]);
      setActiveTabId(id);
      setView("terminal");
    },
    [hosts, tabs]
  );

  const closeTab = useCallback(
    (id: string) => {
      termRefs.current.delete(id);
      setTabs((prev) => {
        const idx = prev.findIndex((t) => t.id === id);
        if (idx === -1) return prev;
        const next = prev.filter((t) => t.id !== id);
        setActiveTabId((cur) => {
          if (cur !== id) return cur;
          if (next.length === 0) return "";
          return next[Math.min(idx, next.length - 1)].id;
        });
        return next;
      });
    },
    []
  );

  const loadHosts = useCallback(async () => {
    if (!running) return;
    setLoadingHosts(true);
    setHostError(null);
    try {
      const res = await rhelListHosts();
      const rows = toHostRows(res);
      setHosts(rows);
      setSelectedAlias((prev) => {
        if (prev && rows.some((r) => r.alias === prev)) return prev;
        return rows.find((r) => r.active)?.alias ?? rows[0]?.alias ?? "";
      });
    } catch (e) {
      setHostError(String(e));
    } finally {
      setLoadingHosts(false);
    }
  }, [running]);

  useEffect(() => {
    if (running) {
      loadHosts();
    } else {
      setTabs([]);
      setActiveTabId("");
      termRefs.current.clear();
    }
  }, [running, loadHosts]);

  // Browse a remote directory via safe read-only `ls -la`
  const browseDir = useCallback(
    async (
      targetPath: string,
      aliasOverride?: string,
      opts?: { syncTerminal?: boolean }
    ) => {
      const alias = aliasOverride ?? selectedAlias;
      if (!running || !alias) return;
      if (/[\0\r\n]/.test(targetPath)) return;
      const reqId = ++browseSeqRef.current;
      setFsLoading(true);
      setFsError(null);
      try {
        const cdExpr =
          targetPath === "~"
            ? "~"
            : targetPath.startsWith("~/")
            ? `~/${shellQuote(targetPath.slice(2))}`
            : shellQuote(targetPath);
        const cmd =
          targetPath === "~"
            ? "pwd && ls -la --color=never ~"
            : `cd ${cdExpr} && pwd && ls -la --color=never`;
        const res = await rhelRunCommand(cmd, alias, 20);
        if (reqId !== browseSeqRef.current) return;
        const stdout = String(res?.stdout ?? "");
        const stderr = String(res?.stderr ?? "").trim();
        if (res && res.success === false) {
          setFsError(stderr || String(res.error ?? "Failed to list directory"));
          return;
        }
        const lines = stdout.split(/\r?\n/);
        const resolvedPwd = lines[0]?.trim().startsWith("/") ? lines[0].trim() : targetPath;
        const lsBody = lines.slice(lines[0]?.trim().startsWith("/") ? 1 : 0).join("\n");
        lastBrowsedRef.current = { alias, path: resolvedPwd };
        setCwd(resolvedPwd);
        setPathInput(resolvedPwd);
        setSelectedEntry(null);
        if (targetPath === "~") setHomeDir(resolvedPwd);
        setEntries(parseLsOutput(lsBody));

        // When navigating in Remote Files with Follow ON, also `cd` the active terminal
        // for this host (unless a full-screen app or continuation prompt `> ` is active).
        if (opts?.syncTerminal && followTerm) {
          const tab = tabs.find((t) => t.id === activeTabId && t.alias === alias);
          const handle = tab ? termRefs.current.get(tab.id) : undefined;
          if (
            tab &&
            tab.state === "connected" &&
            handle &&
            !handle.isAlternateScreen() &&
            !handle.isContinuationPrompt()
          ) {
            const cdTarget = targetPath === "~" ? "~" : shellQuote(resolvedPwd);
            handle.sendText(`cd ${cdTarget}\r`);
          }
        }
      } catch (e) {
        if (reqId !== browseSeqRef.current) return;
        setFsError(String(e));
      } finally {
        if (reqId === browseSeqRef.current) setFsLoading(false);
      }
    },
    [running, selectedAlias, followTerm, tabs, activeTabId]
  );

  // When switching/initially selecting a host, browse its home dir and open a tab if none exists yet
  const lastLoadedHostRef = useRef("");
  useEffect(() => {
    if (!running || !selectedAlias || lastLoadedHostRef.current === selectedAlias) return;
    lastLoadedHostRef.current = selectedAlias;
    setEntries([]);
    setSysInfo(null);
    setFsFilter("");
    browseDir("~", selectedAlias);
    setTabs((prev) => {
      const existing = prev.find((t) => t.alias === selectedAlias);
      if (existing) {
        setActiveTabId(existing.id);
        return prev;
      }
      const h = hosts.find((x) => x.alias === selectedAlias);
      const id = `ssh-tab-${tabSeq++}`;
      const hostLabel = h?.host ? `${h.username ? `${h.username}@` : ""}${h.host}` : undefined;
      setActiveTabId(id);
      return [...prev, { id, alias: selectedAlias, label: selectedAlias, hostLabel, state: "connecting" }];
    });
  }, [running, selectedAlias, browseDir, hosts]);

  async function onSetActive(alias: string) {
    setActivatingAlias(alias);
    try {
      const res = await rhelSetActiveHost(alias);
      if (res && res.success === false) {
        toast.error(String(res.error ?? `Failed to activate ${alias}`));
        return;
      }
      setHosts((prev) => prev.map((h) => ({ ...h, active: h.alias === alias })));
      setSelectedAlias(alias);
      toast.success(`Active host: ${alias}`);
      await loadHosts();
    } catch (e) {
      toast.error(String(e));
    } finally {
      setActivatingAlias(null);
    }
  }

  async function onDisconnect(alias: string) {
    try {
      await rhelDisconnect(alias);
      setTabs((prev) => {
        const next = prev.filter((t) => t.alias !== alias);
        setActiveTabId((cur) => {
          if (next.some((t) => t.id === cur)) return cur;
          return next[next.length - 1]?.id ?? "";
        });
        return next;
      });
      toast.info(`Disconnected ${alias}`);
    } catch (e) {
      toast.error(String(e));
    }
  }

  async function onRemove(alias: string) {
    const ok = await confirm({
      title: `Remove host “${alias}”?`,
      body: "Deletes saved SSH credentials for this host from the hub.",
      confirmText: "Remove",
      danger: true,
    });
    if (!ok) return;
    try {
      await rhelRemoveCredentials(alias);
      setTabs((prev) => prev.filter((t) => t.alias !== alias));
      toast.success(`Removed ${alias}`);
      loadHosts();
    } catch (e) {
      toast.error(String(e));
    }
  }

  function sendToActiveTerminal(cmd: string) {
    if (!activeTabId) return;
    const handle = termRefs.current.get(activeTabId);
    if (!handle) return;
    if (handle.isContinuationPrompt()) {
      toast.info("Terminal is waiting at a '>' prompt — press Ctrl+C in the terminal first.");
      setView("terminal");
      handle.focus();
      return;
    }
    setView("terminal");
    handle.sendText(`${cmd}\r`);
  }

  // Follow active terminal's reported CWD in Remote Files (MobaXterm-style)
  const syncBrowserToTerminal = useCallback(
    (alias: string, rawPath: string) => {
      if (!followTerm || !running || !alias || !rawPath) return;
      const expanded =
        rawPath === "~" && homeDir
          ? homeDir
          : rawPath.startsWith("~/") && homeDir
          ? `${homeDir.replace(/\/+$/, "")}/${rawPath.slice(2)}`
          : rawPath;
      if (lastBrowsedRef.current.alias === alias && lastBrowsedRef.current.path === expanded) {
        return;
      }
      window.clearTimeout(cwdSyncTimerRef.current);
      cwdSyncTimerRef.current = window.setTimeout(() => {
        browseDir(rawPath, alias);
      }, 120);
    },
    [followTerm, running, homeDir, browseDir]
  );

  useEffect(() => () => window.clearTimeout(cwdSyncTimerRef.current), []);

  // When user switches tabs while Follow is ON, sync Remote Files to that tab's CWD
  useEffect(() => {
    if (!followTerm || !activeTab) return;
    setSelectedAlias((prev) => (prev === activeTab.alias ? prev : activeTab.alias));
    if (activeTab.cwd) {
      syncBrowserToTerminal(activeTab.alias, activeTab.cwd);
    }
  }, [activeTabId, followTerm]); // eslint-disable-line react-hooks/exhaustive-deps

  function handleEntryDoubleClick(entry: RemoteEntry) {
    if (entry.isDir) {
      browseDir(joinRemotePath(cwd, entry.name), undefined, { syncTerminal: true });
    } else if (selectedAlias) {
      setEditingFile({ alias: selectedAlias, path: joinRemotePath(cwd, entry.name) });
    }
  }

  function handleEntryContextMenu(e: React.MouseEvent, entry: RemoteEntry) {
    e.preventDefault();
    setSelectedEntry(entry.name);
    const fullPath = joinRemotePath(cwd, entry.name);
    const menuW = 196;
    const menuH = entry.isDir ? 110 : 180;
    const x = Math.min(e.clientX, window.innerWidth - menuW - 8);
    const y = Math.min(e.clientY, window.innerHeight - menuH - 8);
    setCtxMenu({ x: Math.max(8, x), y: Math.max(8, y), entry, fullPath });
  }

  function copyRemotePath(p: string) {
    navigator.clipboard?.writeText(p).then(
      () => toast.info("Path copied"),
      () => toast.error("Failed to copy path")
    );
  }

  async function onFetchSysInfo() {
    setSysBusy(true);
    setSysErr(null);
    setSysInfo(null);
    try {
      const res = await rhelGetSystemInfo(selectedAlias || undefined);
      setSysInfo(JSON.stringify(res, null, 2));
    } catch (e) {
      setSysErr(String(e));
    } finally {
      setSysBusy(false);
    }
  }

  const visibleEntries = useMemo(() => {
    const q = fsFilter.trim().toLowerCase();
    return q ? entries.filter((e) => e.name.toLowerCase().includes(q)) : entries;
  }, [entries, fsFilter]);

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <EngineHeaderBar
        title="RHEL Server"
        status={status}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
        meta={
          selectedAlias ? (
            <>
              <span style={{ color: "var(--border-strong)" }}>·</span>
              <span className="font-mono" style={{ color: "var(--text-primary)" }}>
                {selectedAlias}
              </span>
              <Tag tone="neutral">PTY SSH</Tag>
            </>
          ) : (
            <Tag tone="neutral">PTY SSH</Tag>
          )
        }
        extra={
          running && (
            <Button size="xs" icon={<Plus size={12} />} onClick={() => setAddOpen(true)}>
              Add host
            </Button>
          )
        }
      />

      {!running ? (
        <EmptyState
          icon={<Server size={28} />}
          title="RHEL engine is stopped"
          description="Start the SSH connector in the top bar to open interactive SSH terminal sessions and browse remote files."
        />
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left Rail: Hosts (top) + MobaXterm-style Remote Folder Browser (bottom) */}
          <aside
            className="flex w-[264px] shrink-0 flex-col border-r overflow-hidden"
            style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
          >
            {/* Hosts */}
            <div className="border-b px-2.5 py-2 shrink-0" style={{ borderColor: "var(--border-hairline)" }}>
              <div className="mb-1.5 flex items-center justify-between px-1">
                <SectionLabel>Hosts ({hosts.length})</SectionLabel>
                <div className="flex gap-0.5">
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<RotateCw size={10} />}
                    loading={loadingHosts}
                    onClick={loadHosts}
                    aria-label="Refresh hosts"
                  />
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<Plus size={11} />}
                    onClick={() => setAddOpen(true)}
                    aria-label="Add host"
                  />
                </div>
              </div>
              {hostError && <InlineAlert tone="error" title={hostError} className="mb-1.5" />}
              <div className="flex flex-col gap-0.5 max-h-[136px] overflow-y-auto">
                {hosts.length === 0 ? (
                  <div className="px-2 py-2 text-[11px]" style={{ color: "var(--text-muted)" }}>
                    No saved hosts yet.
                  </div>
                ) : (
                  hosts.map((h) => {
                    const sel = selectedAlias === h.alias;
                    const busyAct = activatingAlias === h.alias;
                    return (
                      <div
                        key={h.alias}
                        onClick={() => setSelectedAlias(h.alias)}
                        onDoubleClick={() => openNewTab(h.alias, h)}
                        title="Click to select · Double-click to open a new SSH tab"
                        className="wb-ease group flex items-center gap-2 rounded-[5px] px-2 py-1 cursor-pointer hover:bg-[var(--bg-hover)]"
                        style={{ background: sel ? "var(--bg-active)" : undefined }}
                      >
                        <StatusDot state={h.active ? "running" : "stopped"} size={5} />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono truncate text-[11.5px] font-medium">{h.alias}</span>
                            {h.active && (
                              <span
                                className="text-[9px] font-semibold uppercase tracking-[0.04em] shrink-0"
                                style={{ color: "var(--led-green)" }}
                              >
                                active
                              </span>
                            )}
                          </div>
                          <div className="truncate text-[10px]" style={{ color: "var(--text-muted)" }}>
                            {h.username ?? "—"}@{h.host ?? "—"}
                          </div>
                        </div>
                        <div
                          className={`wb-ease flex shrink-0 items-center gap-0.5 ${
                            busyAct ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"
                          }`}
                          onClick={(e) => e.stopPropagation()}
                        >
                          {!h.active && (
                            <button
                              type="button"
                              title="Set active"
                              disabled={busyAct}
                              onClick={() => onSetActive(h.alias)}
                              className="px-1.5 py-0.5 rounded text-[10px] font-medium hover:bg-[var(--led-green-soft)] cursor-pointer disabled:opacity-50"
                              style={{ color: "var(--led-green)" }}
                            >
                              {busyAct ? "…" : "use"}
                            </button>
                          )}
                          <button
                            type="button"
                            title="Disconnect"
                            onClick={() => onDisconnect(h.alias)}
                            className="p-0.5 rounded hover:bg-[var(--bg-active)] cursor-pointer"
                            style={{ color: "var(--text-secondary)" }}
                          >
                            <Unplug size={10} />
                          </button>
                          <button
                            type="button"
                            title="Remove"
                            onClick={() => onRemove(h.alias)}
                            className="p-0.5 rounded hover:bg-[var(--led-red-soft)] cursor-pointer"
                            style={{ color: "var(--led-red)" }}
                          >
                            <Trash2 size={10} />
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* MobaXterm-style Remote Folder Browser */}
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <div
                className="shrink-0 border-b px-2.5 pt-2 pb-2 flex flex-col gap-1.5"
                style={{ borderColor: "var(--border-hairline)" }}
              >
                <div className="flex items-center justify-between px-0.5">
                  <SectionLabel>Remote Files</SectionLabel>
                  <div className="flex items-center gap-0.5">
                    <button
                      type="button"
                      title={
                        followTerm
                          ? "Two-way folder sync ON (click to pause)"
                          : "Folder sync paused — click to sync terminal & files"
                      }
                      onClick={() => {
                        setFollowTerm((on) => {
                          const next = !on;
                          if (next && activeTab?.cwd) {
                            browseDir(activeTab.cwd, activeTab.alias);
                          }
                          return next;
                        });
                      }}
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                      style={{
                        color: followTerm ? "var(--led-green)" : "var(--text-muted)",
                        background: followTerm ? "var(--led-green-soft)" : undefined,
                      }}
                    >
                      <Link2 size={11} />
                    </button>
                    <button
                      type="button"
                      title="cd this folder in active terminal"
                      disabled={!activeTabId || !cwd}
                      onClick={() => sendToActiveTerminal(`cd ${shellQuote(cwd)}`)}
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer disabled:opacity-40"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      <FolderSync size={11} />
                    </button>
                    <button
                      type="button"
                      title="Parent directory"
                      onClick={() => browseDir(parentPath(cwd), undefined, { syncTerminal: true })}
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      <ArrowUp size={11} />
                    </button>
                    <button
                      type="button"
                      title="Home directory (~)"
                      onClick={() => browseDir("~", undefined, { syncTerminal: true })}
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      <Home size={11} />
                    </button>
                    <button
                      type="button"
                      title="Refresh directory"
                      onClick={() => browseDir(cwd)}
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {fsLoading ? <Spinner size={10} /> : <RotateCw size={10} />}
                    </button>
                  </div>
                </div>

                <input
                  aria-label="Remote directory path"
                  value={pathInput}
                  onChange={(e) => setPathInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      browseDir(pathInput.trim() || "/", undefined, { syncTerminal: true });
                    }
                  }}
                  placeholder="/"
                  className="font-mono h-[25px] w-full rounded-[4px] border px-2 text-[11px] outline-none focus:border-[var(--accent)]"
                  style={{
                    background: "var(--bg-elevated)",
                    borderColor: "var(--border-hairline)",
                    color: "var(--text-primary)",
                  }}
                />

                <Input
                  aria-label="Filter files"
                  prefixIcon={<Search size={10} />}
                  placeholder="Filter…"
                  value={fsFilter}
                  onChange={(e) => setFsFilter(e.target.value)}
                  className="h-[24px] text-[11px]"
                  mono
                />
              </div>

              <div className="min-h-0 flex-1 overflow-y-auto px-1.5 py-1 flex flex-col gap-[1px]">
                {fsError && (
                  <div className="p-1.5">
                    <InlineAlert tone="error" title={fsError} />
                  </div>
                )}
                {!fsLoading && visibleEntries.length === 0 && !fsError ? (
                  <div className="px-2 py-4 text-center text-[11px]" style={{ color: "var(--text-muted)" }}>
                    {selectedAlias ? "Empty directory" : "Select a host"}
                  </div>
                ) : (
                  visibleEntries.map((entry) => {
                    const isSel = selectedEntry === entry.name;
                    return (
                      <button
                        key={entry.name}
                        type="button"
                        onClick={() => setSelectedEntry(entry.name)}
                        onDoubleClick={() => handleEntryDoubleClick(entry)}
                        onContextMenu={(e) => handleEntryContextMenu(e, entry)}
                        title={`${entry.perms}  ${entry.modified}\n${
                          entry.isDir
                            ? "Double-click to open folder · Right-click for options"
                            : "Double-click to view/edit · Right-click for options"
                        }`}
                        className="wb-ease flex h-[25px] w-full shrink-0 items-center gap-1.5 rounded-[4px] px-1.5 text-left text-[11.5px] cursor-pointer hover:bg-[var(--bg-hover)] select-none"
                        style={{ background: isSel ? "var(--bg-active)" : undefined }}
                      >
                        {entry.isDir ? (
                          <Folder size={12} className="shrink-0" style={{ color: "var(--led-amber)" }} />
                        ) : entry.isLink ? (
                          <Link2 size={11} className="shrink-0" style={{ color: "var(--led-blue)" }} />
                        ) : (
                          <FileText size={11} className="shrink-0" style={{ color: "var(--text-muted)" }} />
                        )}
                        <span
                          className="font-mono min-w-0 flex-1 truncate"
                          style={{
                            color: entry.isDir ? "var(--text-primary)" : "var(--text-secondary)",
                            fontWeight: entry.isDir ? 500 : 400,
                          }}
                        >
                          {entry.name}
                        </span>
                        {!entry.isDir && (
                          <span
                            className="font-mono tabular-nums text-[9.5px] shrink-0"
                            style={{ color: "var(--text-muted)" }}
                          >
                            {fmtBytes(entry.size)}
                          </span>
                        )}
                      </button>
                    );
                  })
                )}
              </div>

              <div
                className="flex h-[24px] shrink-0 items-center justify-between border-t px-2.5 font-mono text-[10px] tabular-nums"
                style={{ borderColor: "var(--border-hairline)", color: "var(--text-muted)" }}
              >
                <span>{visibleEntries.length} items</span>
                <span className="truncate ml-2">{shortDir}</span>
              </div>
            </div>
          </aside>

          {/* Right Main Pane: Multi-tab real SSH PTY Terminal / System Info */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {/* MobaXterm-style tab bar */}
            <div
              className="flex h-[38px] shrink-0 items-center justify-between gap-2 border-b px-2"
              style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
            >
              <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
                {tabs.map((t) => {
                  const isActive = view === "terminal" && t.id === activeTabId;
                  return (
                    <div
                      key={t.id}
                      onClick={() => {
                        setActiveTabId(t.id);
                        setView("terminal");
                      }}
                      className={cn(
                        "wb-ease group flex h-[28px] max-w-[190px] shrink-0 items-center gap-1.5 rounded-[5px] border px-2 text-[11.5px] font-medium cursor-pointer"
                      )}
                      style={{
                        background: isActive ? "var(--bg-canvas)" : "transparent",
                        borderColor: isActive ? "var(--border-hairline)" : "transparent",
                        color: isActive ? "var(--text-primary)" : "var(--text-secondary)",
                      }}
                    >
                      <StatusDot state={stateToDot(t.state)} size={5} />
                      <Terminal size={11} className="shrink-0 opacity-70" />
                      <span className="font-mono truncate">{t.label}</span>
                      <button
                        type="button"
                        aria-label={`Close ${t.label}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          closeTab(t.id);
                        }}
                        className="ml-0.5 rounded p-0.5 opacity-60 hover:opacity-100 hover:bg-[var(--bg-hover)] cursor-pointer"
                      >
                        <X size={10} />
                      </button>
                    </div>
                  );
                })}

                <Button
                  variant="ghost"
                  size="xs"
                  icon={<Plus size={12} />}
                  disabled={!selectedAlias}
                  onClick={() => openNewTab(selectedAlias, selectedHost)}
                  title={selectedAlias ? `New SSH tab (${selectedAlias})` : "Select a host first"}
                  aria-label="New SSH tab"
                />
              </div>

              <div className="flex shrink-0 items-center gap-1.5">
                {view === "terminal" && activeTab && (
                  <span
                    className="hidden xl:inline text-[10px] font-mono mr-1"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Tab/→ accept · Ctrl+Shift+C/V
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => setView(view === "sysinfo" ? "terminal" : "sysinfo")}
                  className="wb-ease inline-flex h-[26px] items-center gap-1.5 rounded-[5px] px-2 text-[11.5px] font-medium cursor-pointer"
                  style={{
                    background: view === "sysinfo" ? "var(--bg-active)" : "transparent",
                    color: view === "sysinfo" ? "var(--text-primary)" : "var(--text-secondary)",
                  }}
                >
                  <Cpu size={12} />
                  System Info
                </button>
                {view === "sysinfo" && (
                  <Button size="xs" icon={<RotateCw size={11} />} loading={sysBusy} onClick={onFetchSysInfo}>
                    Fetch info
                  </Button>
                )}
              </div>
            </div>

            {/* Live SSH PTY Terminals (stay mounted when switching tabs or viewing System Info) */}
            <div
              className="min-h-0 flex-1 overflow-hidden"
              style={{ display: view === "terminal" ? "flex" : "none", flexDirection: "column" }}
            >
              {tabs.length === 0 ? (
                <EmptyState
                  icon={<Terminal size={26} />}
                  title={selectedAlias ? "No open SSH session" : "No host selected"}
                  description={
                    selectedAlias
                      ? `Open a real interactive SSH shell to ${selectedAlias} (supports sudo, vim, top, Tab completion, tail -f).`
                      : "Add or select a saved RHEL host on the left to start an interactive SSH session."
                  }
                  action={
                    selectedAlias ? (
                      <Button
                        variant="primary"
                        icon={<Terminal size={12} />}
                        onClick={() => openNewTab(selectedAlias, selectedHost)}
                      >
                        Open SSH terminal
                      </Button>
                    ) : (
                      <Button variant="primary" icon={<Plus size={12} />} onClick={() => setAddOpen(true)}>
                        Add host
                      </Button>
                    )
                  }
                />
              ) : (
                tabs.map((t) => (
                  <RhelTerminalTab
                    key={t.id}
                    ref={(el) => {
                      if (el) termRefs.current.set(t.id, el);
                      else termRefs.current.delete(t.id);
                    }}
                    alias={t.alias}
                    hostLabel={t.hostLabel}
                    active={view === "terminal" && t.id === activeTabId}
                    entries={t.id === activeTabId ? entries : []}
                    onStateChange={(nextState) => {
                      setTabs((prev) =>
                        prev.map((row) => (row.id === t.id ? { ...row, state: nextState } : row))
                      );
                    }}
                    onCwdChange={(nextCwd) => {
                      setTabs((prev) =>
                        prev.map((row) => (row.id === t.id ? { ...row, cwd: nextCwd } : row))
                      );
                      if (t.id === activeTabId) {
                        syncBrowserToTerminal(t.alias, nextCwd);
                      }
                    }}
                  />
                ))
              )}
            </div>

            {/* System Info pane */}
            {view === "sysinfo" && (
              <div className="min-h-0 flex-1 overflow-auto p-4">
                {sysErr && <InlineAlert tone="error" title={sysErr} className="mb-3" />}
                {sysInfo ? (
                  <pre
                    className="font-mono whitespace-pre-wrap break-words rounded-[6px] border p-4 text-[12px] leading-[1.6]"
                    style={{ background: "var(--bg-subtle)", borderColor: "var(--border-hairline)" }}
                  >
                    {sysInfo}
                  </pre>
                ) : (
                  <EmptyState
                    icon={<Cpu size={22} />}
                    title="System info"
                    description="Click Fetch info to inspect OS, CPU, memory, and disk for the selected host."
                    action={
                      <Button variant="primary" loading={sysBusy} onClick={onFetchSysInfo}>
                        Fetch system info
                      </Button>
                    }
                  />
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <SaveRhelHostModal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        onSaved={(alias) => {
          setAddOpen(false);
          setSelectedAlias(alias);
          loadHosts();
        }}
      />

      {editingFile && (
        <RemoteFileModal
          open={Boolean(editingFile)}
          alias={editingFile.alias}
          path={editingFile.path}
          onClose={() => setEditingFile(null)}
          onOpenInTerminal={(p, useSudo) => {
            setEditingFile(null);
            if (!activeTabId) return;
            sendToActiveTerminal(`${useSudo ? "sudo " : ""}vi -- ${shellQuote(p)}`);
          }}
          onSaved={() => {
            if (cwd) browseDir(cwd, editingFile.alias);
          }}
        />
      )}

      {ctxMenu && (
        <div
          onMouseDown={(e) => e.stopPropagation()}
          className="fixed z-50 w-[196px] rounded-[6px] border py-1 shadow-xl text-[12px]"
          style={{
            left: ctxMenu.x,
            top: ctxMenu.y,
            background: "var(--bg-elevated)",
            borderColor: "var(--border-strong)",
          }}
        >
          {ctxMenu.entry.isDir ? (
            <>
              <button
                type="button"
                onClick={() => {
                  const p = ctxMenu.fullPath;
                  setCtxMenu(null);
                  browseDir(p, undefined, { syncTerminal: true });
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
                style={{ color: "var(--text-primary)" }}
              >
                <Folder size={12} style={{ color: "var(--led-amber)" }} /> Open folder
              </button>
              <button
                type="button"
                disabled={!activeTabId}
                onClick={() => {
                  const p = ctxMenu.fullPath;
                  setCtxMenu(null);
                  sendToActiveTerminal(`cd ${shellQuote(p)}`);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer disabled:opacity-40"
                style={{ color: "var(--text-primary)" }}
              >
                <Terminal size={12} style={{ color: "var(--text-secondary)" }} /> cd in terminal
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  const p = ctxMenu.fullPath;
                  setCtxMenu(null);
                  if (selectedAlias) setEditingFile({ alias: selectedAlias, path: p });
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
                style={{ color: "var(--text-primary)" }}
              >
                <FilePenLine size={12} style={{ color: "var(--accent)" }} /> View / Edit
              </button>
              <button
                type="button"
                disabled={!activeTabId}
                onClick={() => {
                  const p = ctxMenu.fullPath;
                  setCtxMenu(null);
                  sendToActiveTerminal(`tail -n 100 -- ${shellQuote(p)}`);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer disabled:opacity-40"
                style={{ color: "var(--text-primary)" }}
              >
                <ScrollText size={12} style={{ color: "var(--text-secondary)" }} /> Tail 100 lines
              </button>
              <button
                type="button"
                disabled={!activeTabId}
                onClick={() => {
                  const p = ctxMenu.fullPath;
                  setCtxMenu(null);
                  sendToActiveTerminal(`tail -f -- ${shellQuote(p)}`);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer disabled:opacity-40"
                style={{ color: "var(--text-primary)" }}
              >
                <ScrollText size={12} style={{ color: "var(--led-green)" }} /> Follow log (tail -f)
              </button>
              <button
                type="button"
                disabled={!activeTabId}
                onClick={() => {
                  const p = ctxMenu.fullPath;
                  setCtxMenu(null);
                  sendToActiveTerminal(`vi -- ${shellQuote(p)}`);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer disabled:opacity-40"
                style={{ color: "var(--text-primary)" }}
              >
                <Terminal size={12} style={{ color: "var(--text-secondary)" }} /> Open in vi
              </button>
            </>
          )}
          <div className="my-1 border-t" style={{ borderColor: "var(--border-hairline)" }} />
          <button
            type="button"
            onClick={() => {
              const p = ctxMenu.fullPath;
              setCtxMenu(null);
              copyRemotePath(p);
            }}
            className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
            style={{ color: "var(--text-secondary)" }}
          >
            <Copy size={12} /> Copy path
          </button>
        </div>
      )}
    </div>
  );
}

function SaveRhelHostModal({
  open,
  onClose,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: (alias: string) => void;
}) {
  const { toast } = useOverlay();
  const [alias, setAlias] = useState("");
  const [host, setHost] = useState("");
  const [port, setPort] = useState("22");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [keyPath, setKeyPath] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!alias.trim() || !host.trim() || !username.trim()) {
      setErr("Fill in alias, host, and username.");
      return;
    }
    setSaving(true);
    setErr(null);
    try {
      const res = await rhelSaveCredentials({
        alias: alias.trim(),
        host: host.trim(),
        username: username.trim(),
        port: Number(port) || 22,
        password: password || undefined,
        keyPath: keyPath.trim() || undefined,
        setActive: true,
        testNow: true,
      });
      toast.success(String(res?.message ?? `Saved ${alias.trim()}`));
      setPassword("");
      onSaved(alias.trim());
    } catch (error) {
      setErr(String(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add RHEL Host (SSH)"
      width={460}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={handleSubmit}>
            Save & test
          </Button>
        </>
      }
    >
      <form onSubmit={handleSubmit} className="flex flex-col gap-3">
        {err && <InlineAlert tone="error" title={err} />}
        <div className="grid grid-cols-3 gap-3">
          <Field label="Alias" htmlFor="rhel-alias" className="col-span-2">
            <Input id="rhel-alias" value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="app-uat" mono />
          </Field>
          <Field label="Port" htmlFor="rhel-port">
            <Input id="rhel-port" type="number" value={port} onChange={(e) => setPort(e.target.value)} mono />
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Host / IP" htmlFor="rhel-host">
            <Input id="rhel-host" value={host} onChange={(e) => setHost(e.target.value)} placeholder="10.0.1.25" mono />
          </Field>
          <Field label="Username" htmlFor="rhel-user">
            <Input id="rhel-user" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="ec2-user" mono />
          </Field>
        </div>
        <Field label="Password (optional if using SSH key)" htmlFor="rhel-pass">
          <Input id="rhel-pass" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
        </Field>
        <Field label="SSH private key path (optional)" htmlFor="rhel-key">
          <Input id="rhel-key" value={keyPath} onChange={(e) => setKeyPath(e.target.value)} placeholder="~/.ssh/id_rsa" mono />
        </Field>
      </form>
    </Modal>
  );
}
