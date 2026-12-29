import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { listen, UnlistenFn } from "@tauri-apps/api/event";
import { Terminal as XTerm, ITheme } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { RotateCw, Wifi, WifiOff } from "lucide-react";
import { rhelPtyClose, rhelPtyOpen, rhelPtyResize, rhelPtyWrite, rhelRunCommand } from "../api/backend";
import { Button, Spinner } from "./ui/primitives";

export interface PtyDataEvent {
  session_id: string;
  data: string;
}

export interface PtyClosedEvent {
  session_id: string;
  exit_code: number | null;
  reason: string;
}

export type PtyConnState = "connecting" | "connected" | "closed" | "error";

export interface TerminalEntryHint {
  name: string;
  isDir: boolean;
}

export interface RhelTerminalHandle {
  sendText: (text: string) => void;
  focus: () => void;
  fit: () => void;
  reconnect: () => void;
  isAlternateScreen: () => boolean;
  isContinuationPrompt: () => boolean;
}

const textEncoder = new TextEncoder();
const HISTORY_KEY_PREFIX = "ai-dev-hub:rhel-history:";
const MAX_LOCAL_HISTORY = 300;

const COMMON_RHEL_COMMANDS = [
  "systemctl status ",
  "systemctl restart ",
  "systemctl start ",
  "systemctl stop ",
  "systemctl reload ",
  "systemctl list-units --type=service",
  "journalctl -xe",
  "journalctl -f -u ",
  "dnf install -y ",
  "dnf search ",
  "gitlab-runner status",
  "gitlab-runner list",
  "gitlab-runner register --url ",
  "docker ps -a",
  "docker logs -f ",
  "podman ps -a",
  "ss -tulpn",
  "df -h",
  "free -h",
  "ls -la",
  "tail -f ",
  "tail -n 100 ",
  "grep -rn ",
  "find . -name ",
  "chmod +x ",
  "ps aux | grep ",
];

const PATH_CMD_RE =
  /^(cd|cat|tail|head|less|more|vim|vi|nano|ls|ll|la|cp|mv|rm|chmod|chown|source|stat|file|du)\s+(?:-\S+\s+)*(\.\/)?([^\s/]*)$/i;
const SECRET_PROMPT_RE = /\[sudo\]|password|passphrase|verification code|enter .*code|token:|secret:|otp/i;
const SHELL_PROMPT_RE = /^(.*?(?:[$#>%])\s)(.*)$/;
const REAL_PROMPT_PREFIX_RE = /(\[[^\]]+@[^\]]+\]|[^\s@]+@[^\s:]+|^(?:root|bash-\d|sh-\d))/;

function encodeBase64(text: string): string {
  const bytes = textEncoder.encode(text);
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

function decodeBase64(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

function loadLocalHistory(alias: string): string[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY_PREFIX + alias);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function saveLocalHistory(alias: string, items: string[]) {
  try {
    localStorage.setItem(HISTORY_KEY_PREFIX + alias, JSON.stringify(items.slice(0, MAX_LOCAL_HISTORY)));
  } catch {
    // ignore storage quota errors
  }
}

function pushHistoryItem(list: string[], cmd: string): string[] {
  const clean = cmd.trim();
  if (clean.length < 2) return list;
  // Skip obvious inline secret patterns
  if (/(--password|--token|-p\S+)\s*\S+/i.test(clean)) return list;
  const filtered = list.filter((x) => x !== clean);
  filtered.unshift(clean);
  return filtered.slice(0, MAX_LOCAL_HISTORY);
}

function readTermTheme(): ITheme {
  const cs = getComputedStyle(document.documentElement);
  const bg = cs.getPropertyValue("--bg-canvas").trim() || "#0d1117";
  const fg = cs.getPropertyValue("--text-primary").trim() || "#e6edf3";
  const muted = cs.getPropertyValue("--text-muted").trim() || "#8b949e";
  const accent = cs.getPropertyValue("--accent").trim() || "#58a6ff";

  const isLight = (() => {
    const m = bg.match(/^#([0-9a-f]{6})$/i);
    if (!m) return false;
    const n = parseInt(m[1], 16);
    const r = (n >> 16) & 255;
    const g = (n >> 8) & 255;
    const b = n & 255;
    return 0.299 * r + 0.587 * g + 0.114 * b > 155;
  })();

  if (isLight) {
    return {
      background: bg,
      foreground: fg,
      cursor: accent,
      cursorAccent: bg,
      selectionBackground: "rgba(37, 99, 235, 0.22)",
      black: "#24292f",
      red: "#cf222e",
      green: "#116329",
      yellow: "#4d2d00",
      blue: "#0969da",
      magenta: "#8250df",
      cyan: "#1b7c83",
      white: "#6e7781",
      brightBlack: "#57606a",
      brightRed: "#a40e26",
      brightGreen: "#1a7f37",
      brightYellow: "#633c01",
      brightBlue: "#218bff",
      brightMagenta: "#a475f9",
      brightCyan: "#3192aa",
      brightWhite: muted,
    };
  }

  return {
    background: bg,
    foreground: fg,
    cursor: accent,
    cursorAccent: bg,
    selectionBackground: "rgba(88, 166, 255, 0.28)",
    black: "#484f58",
    red: "#ff7b72",
    green: "#3fb950",
    yellow: "#d29922",
    blue: "#58a6ff",
    magenta: "#bc8cff",
    cyan: "#39c5cf",
    white: "#b1bac4",
    brightBlack: "#6e7681",
    brightRed: "#ffa198",
    brightGreen: "#56d364",
    brightYellow: "#e3b341",
    brightBlue: "#79c0ff",
    brightMagenta: "#d2a8ff",
    brightCyan: "#56d4dd",
    brightWhite: "#f0f6fc",
  };
}

interface Props {
  alias: string;
  hostLabel?: string;
  active: boolean;
  entries?: TerminalEntryHint[];
  onStateChange?: (state: PtyConnState) => void;
  onCwdChange?: (cwd: string) => void;
}

/** Parse standard OSC 7 URI (`file://hostname/path/here`) into a POSIX path. */
function parseOsc7Path(data: string): string | null {
  try {
    const u = new URL(data.trim());
    if (u.protocol !== "file:") return null;
    const decoded = decodeURIComponent(u.pathname);
    return decoded.startsWith("/") ? decoded : null;
  } catch {
    const m = data.trim().match(/^file:\/\/[^/]*(\/.*)$/);
    if (!m) return null;
    try {
      return decodeURIComponent(m[1]);
    } catch {
      return m[1];
    }
  }
}

/**
 * Parse default RHEL/Linux bash OSC 0/2 window title into a remote path.
 * Default `/etc/bashrc` emits: `user@host:/some/path`, `user@host:~`, or `user@host:~/sub`.
 */
function parseTitleCwd(title: string): string | null {
  const m = title.trim().match(/^[^@\s:]+@[^:\s]+:(.+)$/);
  if (!m) return null;
  const path = m[1].trim();
  if (path === "~" || path.startsWith("~/") || path.startsWith("/")) {
    return path;
  }
  return null;
}

interface GhostOverlay {
  suffix: string;
  left: number;
  top: number;
  maxWidth: number;
  fontSize: number;
  lineHeight: number;
}

/**
 * Real interactive SSH + PTY terminal tab (xterm.js over `russh`) with:
 * - Client-side dimmed ghost-text autocomplete seeded from remote ~/.bash_history,
 *   PATH commands (`compgen -c`), local history, and live Remote Files entries.
 * - Zero server-side installation required.
 * - Automatic suppression inside vim/nano/top/less and password/sudo prompts.
 */
export const RhelTerminalTab = forwardRef<RhelTerminalHandle, Props>(function RhelTerminalTab(
  { alias, hostLabel, active, entries = [], onStateChange, onCwdChange },
  ref
) {
  const containerRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<XTerm | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const activeRef = useRef(active);
  activeRef.current = active;
  const lastCwdRef = useRef<string>("");

  // Autocomplete state (refs avoid tearing down xterm on updates)
  const entriesRef = useRef<TerminalEntryHint[]>(entries);
  entriesRef.current = entries;
  const localHistRef = useRef<string[]>(loadLocalHistory(alias));
  const remoteHistRef = useRef<string[]>([]);
  const remoteBinsRef = useRef<string[]>([]);
  const ghostRef = useRef<string>("");
  const currentTypedRef = useRef<string>("");
  const dismissedForRef = useRef<string | null>(null);
  const secretPromptRef = useRef<boolean>(false);
  const updateGhostRef = useRef<() => void>(() => {});
  const [ghostOverlay, setGhostOverlay] = useState<GhostOverlay | null>(null);

  const [connState, setConnState] = useState<PtyConnState>("connecting");
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [connAttempt, setConnAttempt] = useState(0);

  const onStateChangeRef = useRef(onStateChange);
  onStateChangeRef.current = onStateChange;
  const onCwdChangeRef = useRef(onCwdChange);
  onCwdChangeRef.current = onCwdChange;
  // Strictly serialize all PTY writes so rapid calls can never interleave over Tauri IPC.
  const writeChainRef = useRef<Promise<void>>(Promise.resolve());

  const enqueueWrite = (sid: string, text: string) => {
    const payload = encodeBase64(text);
    writeChainRef.current = writeChainRef.current
      .then(() => rhelPtyWrite(sid, payload))
      .catch(() => {});
  };

  function updateState(next: PtyConnState, msg = "") {
    setConnState(next);
    setStatusMsg(msg);
    onStateChangeRef.current?.(next);
  }

  function safeFitAndResize() {
    const fit = fitRef.current;
    const term = termRef.current;
    const el = containerRef.current;
    if (!fit || !term || !el || el.clientWidth < 40 || el.clientHeight < 40) return;
    try {
      fit.fit();
      const sid = sessionIdRef.current;
      if (sid && term.cols > 0 && term.rows > 0) {
        rhelPtyResize(sid, term.cols, term.rows).catch(() => {});
      }
      updateGhostRef.current();
    } catch {
      // Ignore transient fit errors while tab is hidden
    }
  }

  useImperativeHandle(ref, () => ({
    sendText(text: string) {
      const sid = sessionIdRef.current;
      if (!sid) return;
      enqueueWrite(sid, text);
      termRef.current?.focus();
    },
    focus() {
      termRef.current?.focus();
    },
    fit() {
      safeFitAndResize();
    },
    reconnect() {
      setConnAttempt((n) => n + 1);
    },
    isAlternateScreen() {
      return termRef.current?.buffer.active.type === "alternate";
    },
    isContinuationPrompt() {
      const term = termRef.current;
      if (!term || term.buffer.active.type === "alternate") return false;
      const buf = term.buffer.active;
      const line = buf.getLine(buf.baseY + buf.cursorY)?.translateToString(true) ?? "";
      return /^(?:quote|dquote|bquote|pipe|heredoc)?>$/.test(line.trim());
    },
  }));

  // Reload host-specific history & seed remote ~/.bash_history + PATH commands once per alias
  useEffect(() => {
    localHistRef.current = loadLocalHistory(alias);
    remoteHistRef.current = [];
    remoteBinsRef.current = [];
    let cancelled = false;
    (async () => {
      try {
        const res = await rhelRunCommand(
          "tail -n 500 ~/.bash_history 2>/dev/null; echo '__AI_DEV_HUB_CMDS__'; compgen -c 2>/dev/null | sort -u | head -n 600",
          alias,
          10
        );
        if (cancelled) return;
        const out = String(res?.stdout ?? "");
        const [histPart = "", cmdPart = ""] = out.split("__AI_DEV_HUB_CMDS__");
        const seen = new Set<string>();
        const hist: string[] = [];
        const lines = histPart.split(/\r?\n/).reverse();
        for (const line of lines) {
          const t = line.trim();
          if (!t || t.startsWith("#") || t.length < 2 || t.length > 180) continue;
          if (/(--password|--token|-p\S+)\s*\S+/i.test(t)) continue;
          if (!seen.has(t)) {
            seen.add(t);
            hist.push(t);
          }
          if (hist.length >= 400) break;
        }
        const bins = cmdPart
          .split(/\r?\n/)
          .map((s) => s.trim())
          .filter((s) => s.length >= 2);
        remoteHistRef.current = hist;
        remoteBinsRef.current = bins;
        updateGhostRef.current();
      } catch {
        // Non-fatal: local history & common commands still work
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [alias]);

  // Compute ghost suggestion from current typed text on the live terminal line
  const computeSuggestion = (typed: string): string | null => {
    if (!typed) return null;

    // 1. Check live current-directory path completion after common file/dir commands
    const pathMatch = typed.match(PATH_CMD_RE);
    if (pathMatch) {
      const cmdVerb = pathMatch[1].toLowerCase();
      const prefix = pathMatch[3] ?? "";
      const entriesList = entriesRef.current;
      if (prefix.length >= 1 && entriesList.length > 0) {
        const sorted = [...entriesList].sort((a, b) => {
          if (cmdVerb === "cd" && a.isDir !== b.isDir) return a.isDir ? -1 : 1;
          if (cmdVerb !== "cd" && a.isDir !== b.isDir) return a.isDir ? 1 : -1;
          return a.name.localeCompare(b.name);
        });
        const candidates = cmdVerb === "cd" ? sorted.filter((e) => e.isDir) : sorted;
        const exactCase = candidates.find(
          (e) => e.name.startsWith(prefix) && e.name !== prefix
        );
        const foldCase =
          exactCase ??
          candidates.find(
            (e) => e.name.toLowerCase().startsWith(prefix.toLowerCase()) && e.name.toLowerCase() !== prefix.toLowerCase()
          );
        // Prefer history only if the user already typed a longer multi-word string that matches history
        const histHit =
          typed.length >= 4
            ? [...localHistRef.current, ...remoteHistRef.current].find(
                (h) => h.startsWith(typed) && h.length > typed.length
              )
            : null;
        if (histHit) return histHit.slice(typed.length);
        if (foldCase) {
          const rest = foldCase.name.slice(prefix.length) + (foldCase.isDir ? "/" : "");
          return rest || null;
        }
      }
    }

    if (typed.length < 2) return null;

    // 2. Prioritize local history -> remote ~/.bash_history -> common RHEL commands -> PATH binaries
    const pools = [
      localHistRef.current,
      remoteHistRef.current,
      COMMON_RHEL_COMMANDS,
      remoteBinsRef.current,
    ];
    for (const pool of pools) {
      for (const item of pool) {
        if (item.startsWith(typed) && item.length > typed.length) {
          return item.slice(typed.length);
        }
      }
    }
    return null;
  };

  // Initialize xterm instance once for this tab
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const term = new XTerm({
      cursorBlink: true,
      cursorStyle: "bar",
      fontFamily: '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
      fontSize: 13,
      lineHeight: 1.25,
      scrollback: 10000,
      convertEol: false,
      theme: readTermTheme(),
      allowTransparency: false,
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el);
    termRef.current = term;
    fitRef.current = fit;

    const clearGhost = () => {
      ghostRef.current = "";
      setGhostOverlay(null);
    };

    const updateGhost = () => {
      if (!activeRef.current) {
        clearGhost();
        return;
      }
      const buf = term.buffer.active;
      if (buf.type === "alternate") {
        secretPromptRef.current = false;
        currentTypedRef.current = "";
        clearGhost();
        return;
      }

      const row = buf.getLine(buf.baseY + buf.cursorY);
      const rawLine = row ? row.translateToString(false) : "";
      const cursorX = buf.cursorX;

      if (SECRET_PROMPT_RE.test(rawLine)) {
        secretPromptRef.current = true;
        currentTypedRef.current = "";
        clearGhost();
        return;
      }
      secretPromptRef.current = false;

      // Require cursor to be at the end of visible line content
      if (rawLine.slice(cursorX).trim().length > 0) {
        clearGhost();
        return;
      }

      const m = rawLine.match(SHELL_PROMPT_RE);
      if (!m) {
        currentTypedRef.current = "";
        clearGhost();
        return;
      }
      const promptPart = m[1];
      if (!REAL_PROMPT_PREFIX_RE.test(promptPart)) {
        currentTypedRef.current = "";
        clearGhost();
        return;
      }
      if (cursorX < promptPart.length) {
        currentTypedRef.current = "";
        clearGhost();
        return;
      }

      const typed = rawLine.slice(promptPart.length, cursorX);
      currentTypedRef.current = typed;

      if (!typed || dismissedForRef.current === typed) {
        clearGhost();
        return;
      }
      if (dismissedForRef.current !== null && dismissedForRef.current !== typed) {
        dismissedForRef.current = null;
      }

      const suffix = computeSuggestion(typed);
      if (!suffix) {
        clearGhost();
        return;
      }

      const screenEl = el.querySelector(".xterm-screen") as HTMLElement | null;
      if (!screenEl || term.cols <= 0 || term.rows <= 0) {
        clearGhost();
        return;
      }
      const wrapRect = el.getBoundingClientRect();
      const screenRect = screenEl.getBoundingClientRect();
      const cellW = screenRect.width / term.cols;
      const cellH = screenRect.height / term.rows;
      const left = screenRect.left - wrapRect.left + cursorX * cellW;
      const top = screenRect.top - wrapRect.top + buf.cursorY * cellH;
      const maxWidth = Math.max(0, screenRect.right - wrapRect.left - left - 2);

      if (maxWidth < cellW) {
        clearGhost();
        return;
      }

      ghostRef.current = suffix;
      setGhostOverlay({
        suffix,
        left,
        top,
        maxWidth,
        fontSize: 13,
        lineHeight: cellH,
      });
    };

    let ghostRaf = 0;
    const scheduleGhostUpdate = () => {
      if (ghostRaf) return;
      ghostRaf = requestAnimationFrame(() => {
        ghostRaf = 0;
        updateGhost();
      });
    };
    updateGhostRef.current = scheduleGhostUpdate;

    const raf = requestAnimationFrame(() => {
      safeFitAndResize();
      if (activeRef.current) term.focus();
    });

    const dataDisp = term.onData((data) => {
      const sid = sessionIdRef.current;
      if (!sid) return;
      if (data === "\r" || data === "\n") {
        // Save safe shell commands into per-host local history
        if (!secretPromptRef.current && term.buffer.active.type !== "alternate") {
          const typed = currentTypedRef.current.trim();
          if (typed.length >= 2) {
            const next = pushHistoryItem(localHistRef.current, typed);
            localHistRef.current = next;
            saveLocalHistory(alias, next);
          }
        }
        dismissedForRef.current = null;
        clearGhost();
      }
      enqueueWrite(sid, data);
    });

    const cursorDisp = term.onCursorMove(scheduleGhostUpdate);
    const parseDisp = term.onWriteParsed(scheduleGhostUpdate);

    // Track remote shell CWD silently via OSC 7 (standard) and OSC 0/2 title
    const emitCwd = (nextPath: string | null) => {
      if (!nextPath) return;
      if (nextPath === lastCwdRef.current) return;
      lastCwdRef.current = nextPath;
      onCwdChangeRef.current?.(nextPath);
    };
    const osc7Disp = term.parser.registerOscHandler(7, (data) => {
      emitCwd(parseOsc7Path(data));
      return true;
    });
    const titleDisp = term.onTitleChange((title) => {
      emitCwd(parseTitleCwd(title));
    });

    // Terminal shortcuts:
    // - Ctrl+Shift+C/V: copy/paste (keeps plain Ctrl+C for remote SIGINT!)
    // - Right Arrow / End: accept ghost suggestion when visible
    // - Escape: dismiss current ghost suggestion when visible
    term.attachCustomKeyEventHandler((ev) => {
      if (ev.type !== "keydown") return true;
      const isMod = ev.ctrlKey && ev.shiftKey;
      if (isMod && (ev.key === "C" || ev.key === "c")) {
        const sel = term.getSelection();
        if (sel) navigator.clipboard?.writeText(sel).catch(() => {});
        return false;
      }
      if (isMod && (ev.key === "V" || ev.key === "v")) {
        navigator.clipboard
          ?.readText()
          .then((txt) => {
            const sid = sessionIdRef.current;
            if (txt && sid) enqueueWrite(sid, txt);
          })
          .catch(() => {});
        return false;
      }
      if (
        ghostRef.current &&
        !ev.ctrlKey &&
        !ev.altKey &&
        !ev.metaKey &&
        !ev.shiftKey &&
        (ev.key === "Tab" || ev.key === "ArrowRight" || ev.key === "End")
      ) {
        ev.preventDefault();
        const sid = sessionIdRef.current;
        const suffix = ghostRef.current;
        clearGhost();
        if (sid && suffix) {
          enqueueWrite(sid, suffix);
        }
        return false;
      }
      if (ghostRef.current && ev.key === "Escape" && !ev.ctrlKey && !ev.altKey) {
        dismissedForRef.current = currentTypedRef.current;
        clearGhost();
        return false;
      }
      return true;
    });

    // MobaXterm/PuTTY-style right-click: copy if selected, else paste
    const onContextMenu = (ev: MouseEvent) => {
      ev.preventDefault();
      const sel = term.getSelection();
      if (sel) {
        navigator.clipboard?.writeText(sel).catch(() => {});
        term.clearSelection();
      } else {
        navigator.clipboard
          ?.readText()
          .then((txt) => {
            const sid = sessionIdRef.current;
            if (txt && sid) enqueueWrite(sid, txt);
          })
          .catch(() => {});
      }
    };
    el.addEventListener("contextmenu", onContextMenu);

    let resizeTimer: number | undefined;
    const ro = new ResizeObserver(() => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(safeFitAndResize, 60);
    });
    ro.observe(el);

    const themeObs = new MutationObserver(() => {
      term.options.theme = readTermTheme();
    });
    themeObs.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme", "style"],
    });

    return () => {
      cancelAnimationFrame(raf);
      if (ghostRaf) cancelAnimationFrame(ghostRaf);
      window.clearTimeout(resizeTimer);
      el.removeEventListener("contextmenu", onContextMenu);
      ro.disconnect();
      themeObs.disconnect();
      dataDisp.dispose();
      cursorDisp.dispose();
      parseDisp.dispose();
      osc7Disp.dispose();
      titleDisp.dispose();
      term.dispose();
      termRef.current = null;
      fitRef.current = null;
      updateGhostRef.current = () => {};
    };
  }, [alias]);

  // Re-evaluate ghost text if live Remote Files entries update while typing
  useEffect(() => {
    updateGhostRef.current();
  }, [entries]);

  // Open SSH PTY session (and re-open when user clicks Reconnect)
  useEffect(() => {
    let disposed = false;
    let unlistenData: UnlistenFn | null = null;
    let unlistenClosed: UnlistenFn | null = null;
    const pendingData: PtyDataEvent[] = [];
    const pendingClosed: PtyClosedEvent[] = [];

    const handleData = (payload: PtyDataEvent) => {
      try {
        termRef.current?.write(decodeBase64(payload.data));
      } catch {
        // ignore malformed chunk
      }
    };

    const handleClosed = (payload: PtyClosedEvent) => {
      if (sessionIdRef.current === payload.session_id) {
        sessionIdRef.current = null;
      }
      const codeInfo = payload.exit_code != null ? ` (exit ${payload.exit_code})` : "";
      termRef.current?.writeln(
        `\r\n\x1b[90m[SSH session closed: ${payload.reason}${codeInfo}]\x1b[0m`
      );
      updateState("closed", `${payload.reason}${codeInfo}`);
    };

    async function connect() {
      const term = termRef.current;
      if (!term) return;
      if (connAttempt > 0) term.reset();
      updateState("connecting", `Connecting to ${hostLabel || alias}…`);
      term.writeln(`\x1b[90mConnecting to ${alias}${hostLabel ? ` (${hostLabel})` : ""}…\x1b[0m`);

      unlistenData = await listen<PtyDataEvent>("rhel-pty-data", (ev) => {
        const sid = sessionIdRef.current;
        if (!sid) {
          pendingData.push(ev.payload);
          return;
        }
        if (ev.payload.session_id === sid) handleData(ev.payload);
      });
      unlistenClosed = await listen<PtyClosedEvent>("rhel-pty-closed", (ev) => {
        const sid = sessionIdRef.current;
        if (!sid) {
          pendingClosed.push(ev.payload);
          return;
        }
        if (ev.payload.session_id === sid) handleClosed(ev.payload);
      });

      if (disposed) {
        unlistenData();
        unlistenClosed();
        return;
      }

      safeFitAndResize();
      const cols = Math.max(40, term.cols || 100);
      const rows = Math.max(12, term.rows || 30);

      try {
        const sid = await rhelPtyOpen(alias, cols, rows);
        if (disposed) {
          rhelPtyClose(sid).catch(() => {});
          return;
        }
        sessionIdRef.current = sid;
        updateState("connected");

        for (const ev of pendingData) {
          if (ev.session_id === sid) handleData(ev);
        }
        pendingData.length = 0;

        let alreadyClosed = false;
        for (const ev of pendingClosed) {
          if (ev.session_id === sid) {
            alreadyClosed = true;
            handleClosed(ev);
          }
        }
        pendingClosed.length = 0;

        if (!alreadyClosed) {
          requestAnimationFrame(() => {
            safeFitAndResize();
            if (activeRef.current) term.focus();
          });
        }
      } catch (e) {
        if (disposed) return;
        const msg = String(e);
        term.writeln(`\r\n\x1b[31m${msg}\x1b[0m`);
        updateState("error", msg);
      }
    }

    connect();

    return () => {
      disposed = true;
      unlistenData?.();
      unlistenClosed?.();
      const sid = sessionIdRef.current;
      sessionIdRef.current = null;
      if (sid) {
        rhelPtyClose(sid).catch(() => {});
      }
    };
  }, [alias, connAttempt]);

  // Refit & focus whenever this tab becomes the active visible tab
  useEffect(() => {
    if (!active) {
      setGhostOverlay(null);
      return;
    }
    const raf = requestAnimationFrame(() => {
      safeFitAndResize();
      termRef.current?.focus();
    });
    return () => cancelAnimationFrame(raf);
  }, [active]);

  return (
    <div
      className="relative flex h-full w-full flex-col overflow-hidden"
      style={{ background: "var(--bg-canvas)", display: active ? "flex" : "none" }}
    >
      {/* Subtle status / reconnect banner when not connected */}
      {connState !== "connected" && (
        <div
          className="flex shrink-0 items-center justify-between gap-2 border-b px-3 py-1.5 text-[11.5px]"
          style={{
            background:
              connState === "error"
                ? "var(--led-red-soft)"
                : connState === "closed"
                ? "var(--led-amber-soft)"
                : "var(--bg-subtle)",
            borderColor: "var(--border-hairline)",
            color:
              connState === "error"
                ? "var(--led-red)"
                : connState === "closed"
                ? "var(--led-amber)"
                : "var(--text-secondary)",
          }}
        >
          <div className="flex min-w-0 items-center gap-2">
            {connState === "connecting" ? (
              <Spinner size={11} />
            ) : connState === "error" ? (
              <WifiOff size={12} />
            ) : (
              <Wifi size={12} />
            )}
            <span className="truncate font-mono">{statusMsg || connState}</span>
          </div>
          {(connState === "closed" || connState === "error") && (
            <Button
              size="xs"
              icon={<RotateCw size={11} />}
              onClick={() => setConnAttempt((n) => n + 1)}
            >
              Reconnect
            </Button>
          )}
        </div>
      )}

      {/* Real xterm.js canvas + cursor-anchored ghost autocomplete overlay */}
      <div
        ref={containerRef}
        className="relative min-h-0 flex-1 w-full overflow-hidden p-2"
        onClick={() => termRef.current?.focus()}
      >
        {active && ghostOverlay && (
          <div
            aria-hidden="true"
            className="pointer-events-none select-none overflow-hidden whitespace-pre"
            style={{
              position: "absolute",
              left: ghostOverlay.left,
              top: ghostOverlay.top,
              maxWidth: ghostOverlay.maxWidth,
              height: ghostOverlay.lineHeight,
              lineHeight: `${ghostOverlay.lineHeight}px`,
              fontFamily: '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
              fontSize: `${ghostOverlay.fontSize}px`,
              color: "var(--text-muted)",
              opacity: 0.55,
              zIndex: 5,
            }}
          >
            {ghostOverlay.suffix}
          </div>
        )}
      </div>
    </div>
  );
});
