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
  Eraser,
  ShieldCheck,
  ShieldAlert,
  Link2,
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

interface TermEntry {
  id: number;
  prompt: string;
  command: string;
  stdout: string;
  stderr: string;
  exitCode?: number;
  durationMs?: number;
  error?: string;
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
    // Example: drwxr-xr-x. 5 root root 4096 Dec 24 10:15 logs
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

/** Smart guard: allow clearly read-only commands directly; confirm anything else. */
function isSafeReadOnlyCommand(raw: string): boolean {
  const cmd = raw.trim();
  if (!cmd) return true;
  // Block redirects, chaining, subshells, backgrounding
  if (/[;&|`$><]|\n/.test(cmd)) return false;

  const parts = cmd.split(/\s+/);
  const bin = parts[0];
  const rest = parts.slice(1).join(" ");

  const safeBins = new Set([
    "ls", "ll", "la", "pwd", "whoami", "id", "hostname", "uname", "date",
    "uptime", "df", "free", "cat", "head", "tail", "grep", "egrep", "fgrep",
    "wc", "stat", "file", "which", "echo", "env", "printenv", "ps", "du",
    "readlink", "lsblk", "lscpu", "nproc", "ss", "netstat", "ip", "history",
  ]);
  if (safeBins.has(bin)) return true;

  if (bin === "systemctl" && /^(status|is-active|is-enabled|list-units|list-unit-files)\b/.test(rest)) {
    return true;
  }
  if (bin === "journalctl" && !/--(rotate|vacuum|flush)/.test(rest)) return true;
  if (bin === "find" && !/-(delete|exec|execdir|ok|fprint)/.test(rest)) return true;
  if (bin === "docker" && /^(ps|images|logs|inspect|stats|info|version)\b/.test(rest)) return true;
  if (bin === "git" && /^(status|log|branch|diff|show|tag|rev-parse)\b/.test(rest)) return true;

  return false;
}

let termSeq = 1;

/**
 * MobaXterm-style RHEL SSH Workbench:
 * - Left rail: Saved Hosts + live Remote Folder Browser (SFTP-style)
 * - Right canvas: Continuous native RHEL bash terminal with inline prompt,
 *   command history (↑/↓), cwd sync, and Smart Guard safety confirmation.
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
  const [tab, setTab] = useState<"terminal" | "sysinfo">("terminal");

  // Remote folder browser (MobaXterm-style)
  const [cwd, setCwd] = useState<string>("/");
  const [pathInput, setPathInput] = useState<string>("/");
  const [homeDir, setHomeDir] = useState<string>("/");
  const [entries, setEntries] = useState<RemoteEntry[]>([]);
  const [fsFilter, setFsFilter] = useState("");
  const [fsLoading, setFsLoading] = useState(false);
  const [fsError, setFsError] = useState<string | null>(null);

  // Continuous terminal session
  const [transcript, setTranscript] = useState<TermEntry[]>([]);
  const [cmdInput, setCmdInput] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [histIdx, setHistIdx] = useState<number>(-1);
  const [cmdBusy, setCmdBusy] = useState(false);
  const [smartGuard, setSmartGuard] = useState(true);
  const scrollEndRef = useRef<HTMLDivElement>(null);
  const promptInputRef = useRef<HTMLInputElement>(null);

  // Sysinfo
  const [sysInfo, setSysInfo] = useState<string | null>(null);
  const [sysErr, setSysErr] = useState<string | null>(null);
  const [sysBusy, setSysBusy] = useState(false);

  const selectedHost = useMemo(
    () => hosts.find((h) => h.alias === selectedAlias) ?? null,
    [hosts, selectedAlias]
  );

  const shortDir = useMemo(() => {
    if (!cwd || cwd === "/") return "/";
    if (homeDir && cwd === homeDir) return "~";
    const parts = cwd.split("/").filter(Boolean);
    return parts[parts.length - 1] ?? "/";
  }, [cwd, homeDir]);

  const promptText = useMemo(() => {
    const user = selectedHost?.username || "user";
    const host = (selectedAlias || "rhel").replace(/\s+/g, "-");
    return `[${user}@${host} ${shortDir}]$`;
  }, [selectedHost?.username, selectedAlias, shortDir]);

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
    if (running) loadHosts();
  }, [running, loadHosts]);

  // Browse a remote directory via safe read-only `ls -la`
  const browseDir = useCallback(
    async (targetPath: string, aliasOverride?: string) => {
      const alias = aliasOverride ?? selectedAlias;
      if (!running || !alias) return;
      if (/[\0\r\n]/.test(targetPath)) return;
      setFsLoading(true);
      setFsError(null);
      try {
        const cmd =
          targetPath === "~"
            ? "pwd && ls -la --color=never ~"
            : `cd ${shellQuote(targetPath)} && pwd && ls -la --color=never`;
        const res = await rhelRunCommand(cmd, alias, 20);
        const stdout = String(res?.stdout ?? "");
        const stderr = String(res?.stderr ?? "").trim();
        if (res && res.success === false) {
          setFsError(stderr || String(res.error ?? "Failed to list directory"));
          return;
        }
        const lines = stdout.split(/\r?\n/);
        const resolvedPwd = lines[0]?.trim().startsWith("/") ? lines[0].trim() : targetPath;
        const lsBody = lines.slice(lines[0]?.trim().startsWith("/") ? 1 : 0).join("\n");
        setCwd(resolvedPwd);
        setPathInput(resolvedPwd);
        if (targetPath === "~") setHomeDir(resolvedPwd);
        setEntries(parseLsOutput(lsBody));
      } catch (e) {
        setFsError(String(e));
      } finally {
        setFsLoading(false);
      }
    },
    [running, selectedAlias]
  );

  // Initialize home directory & clear session view when switching host
  const lastLoadedHostRef = useRef("");
  useEffect(() => {
    if (!running || !selectedAlias || lastLoadedHostRef.current === selectedAlias) return;
    lastLoadedHostRef.current = selectedAlias;
    setTranscript([]);
    setEntries([]);
    setSysInfo(null);
    setFsFilter("");
    browseDir("~", selectedAlias);
  }, [running, selectedAlias, browseDir]);

  // Auto-scroll terminal transcript to bottom on new output
  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "auto" });
  }, [transcript, cmdBusy]);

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
      toast.success(`Removed ${alias}`);
      loadHosts();
    } catch (e) {
      toast.error(String(e));
    }
  }

  async function executeCommand(rawCmd: string, opts?: { skipConfirm?: boolean }) {
    const cmd = rawCmd.trim();
    if (!cmd || !selectedAlias) return;

    // Local built-ins
    if (cmd === "clear") {
      setTranscript([]);
      setCmdInput("");
      return;
    }

    setHistory((prev) => (prev[prev.length - 1] === cmd ? prev : [...prev.slice(-49), cmd]));
    setHistIdx(-1);
    setCmdInput("");

    // Handle `cd <dir>` so MobaXterm folder browser stays synced!
    const cdMatch = cmd.match(/^cd(?:\s+(.+))?$/);
    if (cdMatch) {
      const rawTarget = (cdMatch[1] ?? "~").trim().replace(/^['"]|['"]$/g, "");
      const target = rawTarget === "-" ? homeDir : joinRemotePath(cwd, rawTarget);
      const id = termSeq++;
      setTranscript((prev) => [
        ...prev,
        { id, prompt: promptText, command: cmd, stdout: "", stderr: "" },
      ]);
      await browseDir(target);
      window.requestAnimationFrame(() => promptInputRef.current?.focus());
      return;
    }

    const needsConfirm = !opts?.skipConfirm && (!smartGuard || !isSafeReadOnlyCommand(cmd));
    if (needsConfirm) {
      const ok = await confirm({
        title: `Run command on ${selectedAlias}?`,
        body: (
          <div className="flex flex-col gap-2">
            <span>This command may modify state on the remote RHEL server:</span>
            <pre
              className="font-mono whitespace-pre-wrap rounded-[5px] border p-2.5 text-[11.5px]"
              style={{
                background: "var(--bg-canvas)",
                borderColor: "var(--border-hairline)",
                color: "var(--text-primary)",
              }}
            >
              {cmd}
            </pre>
          </div>
        ),
        confirmText: "Run command",
        danger: true,
      });
      if (!ok) {
        window.requestAnimationFrame(() => promptInputRef.current?.focus());
        return;
      }
    }

    setCmdBusy(true);
    const id = termSeq++;
    const shownPrompt = promptText;
    try {
      const fullCmd = cwd && cwd !== "/" ? `cd ${shellQuote(cwd)} && ${cmd}` : cmd;
      const res = await rhelRunCommand(fullCmd, selectedAlias, 60);
      setTranscript((prev) => [
        ...prev,
        {
          id,
          prompt: shownPrompt,
          command: cmd,
          stdout: String(res?.stdout ?? ""),
          stderr: String(res?.stderr ?? ""),
          exitCode: typeof res?.exit_code === "number" ? res.exit_code : undefined,
          durationMs: typeof res?.duration_ms === "number" ? res.duration_ms : undefined,
          error: res?.success === false && !res?.stderr && res?.error ? String(res.error) : undefined,
        },
      ]);
    } catch (e) {
      setTranscript((prev) => [
        ...prev,
        { id, prompt: shownPrompt, command: cmd, stdout: "", stderr: "", error: String(e) },
      ]);
    } finally {
      setCmdBusy(false);
      window.requestAnimationFrame(() => promptInputRef.current?.focus());
    }
  }

  function handleFileClick(entry: RemoteEntry) {
    if (entry.isDir) {
      const next = joinRemotePath(cwd, entry.name);
      browseDir(next);
    } else {
      setTab("terminal");
      executeCommand(`tail -n 100 -- ${shellQuote(entry.name)}`, { skipConfirm: true });
    }
  }

  function handlePromptKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      executeCommand(cmdInput);
    } else if (e.key === "l" && e.ctrlKey) {
      e.preventDefault();
      setTranscript([]);
    } else if (e.key === "ArrowUp") {
      if (history.length === 0) return;
      e.preventDefault();
      const nextIdx = histIdx < 0 ? history.length - 1 : Math.max(0, histIdx - 1);
      setHistIdx(nextIdx);
      setCmdInput(history[nextIdx]);
    } else if (e.key === "ArrowDown") {
      if (histIdx < 0) return;
      e.preventDefault();
      const nextIdx = histIdx + 1;
      if (nextIdx >= history.length) {
        setHistIdx(-1);
        setCmdInput("");
      } else {
        setHistIdx(nextIdx);
        setCmdInput(history[nextIdx]);
      }
    }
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
              <Tag tone="neutral">SSH</Tag>
            </>
          ) : (
            <Tag tone="neutral">SSH</Tag>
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
          description="Start the SSH connector in the top bar to open your terminal and remote folder browser."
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
                  <Button variant="ghost" size="xs" icon={<RotateCw size={10} />} loading={loadingHosts} onClick={loadHosts} aria-label="Refresh hosts" />
                  <Button variant="ghost" size="xs" icon={<Plus size={11} />} onClick={() => setAddOpen(true)} aria-label="Add host" />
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
                        className="wb-ease group flex items-center gap-2 rounded-[5px] px-2 py-1 cursor-pointer hover:bg-[var(--bg-hover)]"
                        style={{ background: sel ? "var(--bg-active)" : undefined }}
                      >
                        <StatusDot state={h.active ? "running" : "stopped"} size={5} />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono truncate text-[11.5px] font-medium">{h.alias}</span>
                            {h.active && (
                              <span className="text-[9px] font-semibold uppercase tracking-[0.04em] shrink-0" style={{ color: "var(--led-green)" }}>
                                active
                              </span>
                            )}
                          </div>
                          <div className="truncate text-[10px]" style={{ color: "var(--text-muted)" }}>
                            {h.username ?? "—"}@{h.host ?? "—"}
                          </div>
                        </div>
                        <div
                          className={`wb-ease flex shrink-0 items-center gap-0.5 ${busyAct ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"}`}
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
                          <button type="button" title="Disconnect" onClick={() => onDisconnect(h.alias)} className="p-0.5 rounded hover:bg-[var(--bg-active)] cursor-pointer" style={{ color: "var(--text-secondary)" }}>
                            <Unplug size={10} />
                          </button>
                          <button type="button" title="Remove" onClick={() => onRemove(h.alias)} className="p-0.5 rounded hover:bg-[var(--led-red-soft)] cursor-pointer" style={{ color: "var(--led-red)" }}>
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
              <div className="shrink-0 border-b px-2.5 pt-2 pb-2 flex flex-col gap-1.5" style={{ borderColor: "var(--border-hairline)" }}>
                <div className="flex items-center justify-between px-0.5">
                  <SectionLabel>Remote Files</SectionLabel>
                  <div className="flex items-center gap-0.5">
                    <button
                      type="button"
                      title="Parent directory"
                      onClick={() => browseDir(parentPath(cwd))}
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      <ArrowUp size={11} />
                    </button>
                    <button
                      type="button"
                      title="Home directory (~)"
                      onClick={() => browseDir("~")}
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

                {/* Editable path bar */}
                <input
                  aria-label="Remote directory path"
                  value={pathInput}
                  onChange={(e) => setPathInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      browseDir(pathInput.trim() || "/");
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

              {/* Files & folders list */}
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
                  visibleEntries.map((entry) => (
                    <button
                      key={entry.name}
                      type="button"
                      onClick={() => handleFileClick(entry)}
                      title={`${entry.perms}  ${entry.modified}\n${entry.isDir ? "Click to open folder" : "Click to tail last 100 lines"}`}
                      className="wb-ease flex h-[25px] w-full shrink-0 items-center gap-1.5 rounded-[4px] px-1.5 text-left text-[11.5px] cursor-pointer hover:bg-[var(--bg-hover)]"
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
                  ))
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

          {/* Right Main Pane: Authentic RHEL Terminal / System Info */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {/* Sub-view bar */}
            <div
              className="flex h-[38px] shrink-0 items-center justify-between gap-2 border-b px-3"
              style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
            >
              <div className="flex items-center gap-1">
                {(
                  [
                    ["terminal", "Terminal", <Terminal size={12} />],
                    ["sysinfo", "System Info", <Cpu size={12} />],
                  ] as const
                ).map(([id, label, icon]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setTab(id)}
                    className={cn("wb-ease inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-1 text-[12px] font-medium cursor-pointer")}
                    style={{
                      background: tab === id ? "var(--bg-active)" : "transparent",
                      color: tab === id ? "var(--text-primary)" : "var(--text-secondary)",
                    }}
                  >
                    {icon}
                    {label}
                  </button>
                ))}
              </div>

              {tab === "terminal" ? (
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setSmartGuard((g) => !g)}
                    title={
                      smartGuard
                        ? "Smart guard ON: read-only commands run immediately; mutating commands confirm first."
                        : "Confirm ALL commands before running."
                    }
                    className="wb-ease inline-flex h-[24px] items-center gap-1 rounded-[4px] border px-2 text-[11px] font-medium cursor-pointer"
                    style={{
                      background: smartGuard ? "var(--led-green-soft)" : "var(--led-amber-soft)",
                      borderColor: "transparent",
                      color: smartGuard ? "var(--led-green)" : "var(--led-amber)",
                    }}
                  >
                    {smartGuard ? <ShieldCheck size={11} /> : <ShieldAlert size={11} />}
                    {smartGuard ? "Smart guard" : "Confirm all"}
                  </button>
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<Eraser size={11} />}
                    onClick={() => setTranscript([])}
                    title="Clear terminal (Ctrl+L)"
                  >
                    Clear
                  </Button>
                </div>
              ) : (
                <Button size="xs" icon={<RotateCw size={11} />} loading={sysBusy} onClick={onFetchSysInfo}>
                  Fetch info
                </Button>
              )}
            </div>

            {tab === "terminal" ? (
              <div
                onClick={() => {
                  const sel = window.getSelection();
                  if (!sel || sel.toString().length === 0) {
                    promptInputRef.current?.focus();
                  }
                }}
                className="min-h-0 flex-1 overflow-y-auto p-4 font-mono text-[12px] leading-[1.55] cursor-text"
                style={{ background: "var(--bg-canvas)" }}
              >
                {/* Welcome banner */}
                <div className="mb-3 text-[11px]" style={{ color: "var(--text-muted)" }}>
                  Connected context:{" "}
                  <span style={{ color: "var(--text-secondary)" }}>
                    {selectedAlias || "none"}
                    {selectedHost?.host ? ` (${selectedHost.host})` : ""}
                  </span>
                  {" · "}type <code style={{ color: "var(--text-secondary)" }}>cd &lt;dir&gt;</code> to sync folder browser,{" "}
                  <code style={{ color: "var(--text-secondary)" }}>↑/↓</code> for history,{" "}
                  <code style={{ color: "var(--text-secondary)" }}>clear</code> to reset
                </div>

                {/* Scrolling command transcript */}
                {transcript.map((item) => (
                  <div key={item.id} className="mb-2.5">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <span className="shrink-0 font-medium" style={{ color: "var(--led-green)" }}>
                        {item.prompt}
                      </span>
                      <span style={{ color: "var(--text-primary)" }}>{item.command}</span>
                      {item.durationMs != null && (
                        <span className="text-[10px] tabular-nums" style={{ color: "var(--text-muted)" }}>
                          {Math.round(item.durationMs)}ms
                        </span>
                      )}
                      {item.exitCode != null && item.exitCode !== 0 && (
                        <span className="text-[10px] font-semibold" style={{ color: "var(--led-red)" }}>
                          exit {item.exitCode}
                        </span>
                      )}
                    </div>
                    {item.stdout && (
                      <pre className="m-0 whitespace-pre-wrap break-words" style={{ color: "var(--text-primary)" }}>
                        {item.stdout.replace(/\n$/, "")}
                      </pre>
                    )}
                    {item.stderr && (
                      <pre className="m-0 whitespace-pre-wrap break-words" style={{ color: "var(--led-red)" }}>
                        {item.stderr.replace(/\n$/, "")}
                      </pre>
                    )}
                    {item.error && (
                      <pre className="m-0 whitespace-pre-wrap break-words" style={{ color: "var(--led-red)" }}>
                        {item.error}
                      </pre>
                    )}
                  </div>
                ))}

                {/* Active inline bash prompt */}
                <div className="flex items-center gap-2">
                  <span className="shrink-0 font-medium" style={{ color: "var(--led-green)" }}>
                    {promptText}
                  </span>
                  {cmdBusy ? (
                    <span className="inline-flex items-center gap-1.5" style={{ color: "var(--text-muted)" }}>
                      <Spinner size={11} /> running…
                    </span>
                  ) : (
                    <input
                      ref={promptInputRef}
                      aria-label="RHEL SSH command prompt"
                      value={cmdInput}
                      onChange={(e) => setCmdInput(e.target.value)}
                      onKeyDown={handlePromptKeyDown}
                      autoFocus
                      spellCheck={false}
                      autoComplete="off"
                      autoCapitalize="off"
                      placeholder={selectedAlias ? "" : "Select a host on the left"}
                      disabled={!selectedAlias}
                      className="min-w-0 flex-1 bg-transparent outline-none font-mono text-[12px]"
                      style={{ color: "var(--text-primary)", caretColor: "var(--accent)" }}
                    />
                  )}
                </div>
                <div ref={scrollEndRef} />
              </div>
            ) : (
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
