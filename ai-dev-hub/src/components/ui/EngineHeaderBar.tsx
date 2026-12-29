import React, { useState } from "react";
import { Play, Square, RotateCw, Copy, Check } from "lucide-react";
import type { EngineStatus } from "../../api/backend";
import { Button, InlineAlert, StatusDot } from "./primitives";
import { useOverlay } from "./Overlay";

/**
 * Sleek 44px unified top bar that replaces the old 180px ManagedEngineCard billboard.
 * Reclaims ~150px of vertical canvas on every single engine screen.
 */
export function EngineHeaderBar({
  title,
  meta,
  status,
  onStart,
  onStop,
  onRestart,
  resolvePath,
  extra,
}: {
  title: string;
  meta?: React.ReactNode;
  status: EngineStatus;
  onStart: () => Promise<void>;
  onStop: () => Promise<void>;
  onRestart: () => Promise<void>;
  resolvePath?: () => Promise<string>;
  extra?: React.ReactNode;
}) {
  const { toast } = useOverlay();
  const [busy, setBusy] = useState<"start" | "stop" | "restart" | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [fallbackPath, setFallbackPath] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const running = status.status === "running";
  const isError = status.status === "error";
  const pid = running ? status.pid : null;
  const enginePath = running ? status.engine_path : null;

  async function run(kind: "start" | "stop" | "restart", fn: () => Promise<void>) {
    setBusy(kind);
    setActionErr(null);
    try {
      await fn();
    } catch (e) {
      setActionErr(String(e));
      if (resolvePath) {
        resolvePath().then((p) => setFallbackPath(p || null)).catch(() => {});
      }
    } finally {
      setBusy(null);
    }
  }

  function copyPath() {
    if (!enginePath) return;
    navigator.clipboard
      .writeText(enginePath)
      .then(() => {
        setCopied(true);
        toast.success("Engine path copied");
        window.setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {});
  }

  const errMsg = actionErr || (isError ? status.message : null);

  return (
    <div className="shrink-0">
      <header
        data-tauri-drag-region
        className="flex h-[44px] items-center gap-3 border-b pl-4 pr-[136px] select-none"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
      >
        <h1 data-tauri-drag-region className="text-[14px] font-semibold tracking-[-0.015em] shrink-0">
          {title}
        </h1>

        <span
          aria-live="polite"
          className="inline-flex items-center gap-1.5 text-[11.5px] shrink-0"
          style={{
            color: running
              ? "var(--led-green)"
              : isError
              ? "var(--led-red)"
              : "var(--text-muted)",
          }}
        >
          <StatusDot state={running ? "running" : isError ? "error" : "stopped"} />
          {running ? "running" : isError ? "error" : "stopped"}
        </span>

        {pid != null && (
          <span
            className="font-mono tabular-nums text-[11px] shrink-0 hidden sm:inline"
            style={{ color: "var(--text-muted)" }}
          >
            PID {pid}
          </span>
        )}

        {enginePath && (
          <button
            type="button"
            onClick={copyPath}
            title={`Click to copy path:\n${enginePath}`}
            className="font-mono hidden lg:inline-flex items-center gap-1 truncate max-w-[240px] text-[11px] cursor-pointer hover:text-[var(--text-primary)]"
            style={{ color: "var(--text-muted)" }}
          >
            <span className="truncate">{enginePath}</span>
            {copied ? <Check size={10} /> : <Copy size={10} className="shrink-0 opacity-60" />}
          </button>
        )}

        {meta && (
          <div className="hidden md:flex items-center gap-2 min-w-0 truncate text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
            {meta}
          </div>
        )}

        <div data-tauri-drag-region className="flex-1 h-full" />

        <div className="flex items-center gap-1.5 shrink-0">
          {!running ? (
            <Button
              variant="primary"
              size="xs"
              icon={<Play size={11} />}
              loading={busy === "start"}
              disabled={busy !== null}
              onClick={() => run("start", onStart)}
            >
              Start
            </Button>
          ) : (
            <>
              <Button
                variant="ghost"
                size="xs"
                icon={<RotateCw size={11} />}
                loading={busy === "restart"}
                disabled={busy !== null}
                onClick={() => run("restart", onRestart)}
              >
                Restart
              </Button>
              <Button
                variant="default"
                size="xs"
                icon={<Square size={10} />}
                loading={busy === "stop"}
                disabled={busy !== null}
                onClick={() => run("stop", onStop)}
              >
                Stop
              </Button>
            </>
          )}
          {extra && (
            <>
              <span className="mx-1 h-4 w-px" style={{ background: "var(--border-hairline)" }} />
              {extra}
            </>
          )}
        </div>
      </header>

      {errMsg && (
        <div className="border-b px-4 py-2" style={{ borderColor: "var(--border-hairline)" }}>
          <InlineAlert
            tone="error"
            title={errMsg}
            description={fallbackPath ? `Resolved path: ${fallbackPath}` : undefined}
          />
        </div>
      )}
    </div>
  );
}
