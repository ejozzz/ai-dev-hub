import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { listen, UnlistenFn } from "@tauri-apps/api/event";
import { Terminal as XTerm, ITheme } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { RotateCw, Wifi, WifiOff } from "lucide-react";
import { rhelPtyClose, rhelPtyOpen, rhelPtyResize, rhelPtyWrite } from "../api/backend";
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

export interface RhelTerminalHandle {
  sendText: (text: string) => void;
  focus: () => void;
  fit: () => void;
  reconnect: () => void;
  isAlternateScreen: () => boolean;
}

const textEncoder = new TextEncoder();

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

function readTermTheme(): ITheme {
  const cs = getComputedStyle(document.documentElement);
  const bg = cs.getPropertyValue("--bg-canvas").trim() || "#0d1117";
  const fg = cs.getPropertyValue("--text-primary").trim() || "#e6edf3";
  const muted = cs.getPropertyValue("--text-muted").trim() || "#8b949e";
  const accent = cs.getPropertyValue("--accent").trim() || "#58a6ff";

  // Detect light vs dark theme by parsing canvas luminance
  const isLight = (() => {
    const m = bg.match(/^#([0-9a-f]{6})$/i);
    if (!m) return false;
    const n = parseInt(m[1], 16);
    const r = (n >> 16) & 255;
    const g = (n >> 8) & 255;
    const b = n & 255;
    return (0.299 * r + 0.587 * g + 0.114 * b) > 155;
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

/**
 * Real interactive SSH + PTY terminal tab (xterm.js over `russh`).
 * Supports sudo password prompts, vim/nano/top/htop/less, Ctrl+C/D/Z, Tab
 * completion, colors, tail -f, shell state, and dynamic PTY resizing.
 */
export const RhelTerminalTab = forwardRef<RhelTerminalHandle, Props>(function RhelTerminalTab(
  { alias, hostLabel, active, onStateChange, onCwdChange },
  ref
) {
  const containerRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<XTerm | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const activeRef = useRef(active);
  activeRef.current = active;
  const lastCwdRef = useRef<string>("");

  const [connState, setConnState] = useState<PtyConnState>("connecting");
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [connAttempt, setConnAttempt] = useState(0);

  const onStateChangeRef = useRef(onStateChange);
  onStateChangeRef.current = onStateChange;
  const onCwdChangeRef = useRef(onCwdChange);
  onCwdChangeRef.current = onCwdChange;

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
    } catch {
      // Ignore transient fit errors while tab is hidden
    }
  }

  useImperativeHandle(ref, () => ({
    sendText(text: string) {
      const sid = sessionIdRef.current;
      if (!sid) return;
      rhelPtyWrite(sid, encodeBase64(text)).catch(() => {});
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
  }));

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

    // Initial fit on next frame
    const raf = requestAnimationFrame(() => {
      safeFitAndResize();
      if (activeRef.current) term.focus();
    });

    // Forward raw keystrokes & paste directly to remote PTY
    const dataDisp = term.onData((data) => {
      const sid = sessionIdRef.current;
      if (!sid) return;
      rhelPtyWrite(sid, encodeBase64(data)).catch(() => {});
    });

    // Track remote shell CWD silently via OSC 7 (standard) and OSC 0/2 title
    // (emitted automatically by default RHEL `/etc/bashrc` PROMPT_COMMAND).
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

    // Standard terminal shortcuts: Ctrl+Shift+C copy, Ctrl+Shift+V paste.
    // Plain Ctrl+C stays untouched so it sends SIGINT (\x03) to remote SSH!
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
            if (txt && sid) rhelPtyWrite(sid, encodeBase64(txt)).catch(() => {});
          })
          .catch(() => {});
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
            if (txt && sid) rhelPtyWrite(sid, encodeBase64(txt)).catch(() => {});
          })
          .catch(() => {});
      }
    };
    el.addEventListener("contextmenu", onContextMenu);

    // ResizeObserver -> fit + notify remote PTY window_change
    let resizeTimer: number | undefined;
    const ro = new ResizeObserver(() => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(safeFitAndResize, 60);
    });
    ro.observe(el);

    // Keep xterm colors synced if user toggles dark/light mode
    const themeObs = new MutationObserver(() => {
      term.options.theme = readTermTheme();
    });
    themeObs.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme", "style"],
    });

    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(resizeTimer);
      el.removeEventListener("contextmenu", onContextMenu);
      ro.disconnect();
      themeObs.disconnect();
      dataDisp.dispose();
      osc7Disp.dispose();
      titleDisp.dispose();
      term.dispose();
      termRef.current = null;
      fitRef.current = null;
    };
  }, []);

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

      // Subscribe BEFORE opening so zero initial MOTD bytes can be dropped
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

        // Flush any events that arrived during the invoke handshake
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
    if (!active) return;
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

      {/* Real xterm.js canvas */}
      <div
        ref={containerRef}
        className="min-h-0 flex-1 w-full overflow-hidden p-2"
        onClick={() => termRef.current?.focus()}
      />
    </div>
  );
});
