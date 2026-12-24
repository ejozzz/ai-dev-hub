import { useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import {
  FolderOpen,
  FileSearch,
  AlertTriangle,
  Search,
  Clock,
  FileText,
  ArrowDownToLine,
  Bug,
} from "lucide-react";
import {
  EngineStatus,
  logreaderGetErrorDetails,
  logreaderGetIncidentWindow,
  logreaderListBundleFiles,
  logreaderOpenBundle,
  logreaderSearchTrace,
  logreaderTailLog,
  logreaderTriageErrors,
} from "../api/backend";
import { EngineHeaderBar } from "./ui/EngineHeaderBar";
import {
  Button,
  EmptyState,
  InlineAlert,
  Input,
  SectionLabel,
  Spinner,
  Tag,
  cn,
} from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

type LogView = "triage" | "search" | "window" | "tail" | "details" | "files";

function ColorizedLogStream({ text }: { text: string }) {
  const lines = text.split(/\r?\n/);
  return (
    <pre className="font-mono text-[11.5px] leading-[1.6] p-4 m-0 overflow-auto h-full">
      {lines.map((line, i) => {
        const isErr = /\b(ERROR|FATAL|SEVERE|Exception|ORA-\d+)\b/i.test(line);
        const isWarn = !isErr && /\b(WARN|WARNING)\b/i.test(line);
        return (
          <div
            key={i}
            className="whitespace-pre-wrap break-words px-1.5 rounded-[2px]"
            style={{
              background: isErr
                ? "var(--led-red-soft)"
                : isWarn
                ? "var(--led-amber-soft)"
                : undefined,
              color: isErr
                ? "var(--led-red)"
                : isWarn
                ? "var(--led-amber)"
                : "var(--text-primary)",
            }}
          >
            {line || " "}
          </div>
        );
      })}
    </pre>
  );
}

/**
 * 3-Zone Incident Explorer for Log Reader:
 * Left rail: Views + clickable BUNDLE FILES list
 * Top bar: quick context input (query / timestamp / signature / relative path)
 * Main canvas: full-height colorized monospace log stream
 */
export function LogReaderScreen({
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
  const { toast } = useOverlay();
  const running = status.status === "running";

  const [bundleId, setBundleId] = useState("");
  const [bundleFiles, setBundleFiles] = useState<string[]>([]);
  const [activeView, setActiveView] = useState<LogView>("triage");

  // Inputs
  const [query, setQuery] = useState("");
  const [sigId, setSigId] = useState("");
  const [contextLines, setContextLines] = useState("20");
  const [targetTime, setTargetTime] = useState("");
  const [spanMin, setSpanMin] = useState("5");
  const [relFile, setRelFile] = useState("");
  const [tailLines, setTailLines] = useState("150");

  // Output
  const [output, setOutput] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function ingestFolder() {
    try {
      const dir = await open({
        directory: true,
        multiple: false,
        title: "Select incident log archive folder",
      });
      if (!dir || typeof dir !== "string") return;
      setBusy(true);
      setErr(null);
      const res = await logreaderOpenBundle(dir);
      setOutput(res);

      let id = "";
      try {
        const parsed = JSON.parse(res) as Record<string, unknown>;
        if (typeof parsed?.bundle_id === "string") id = parsed.bundle_id;
      } catch {
        const m = res.match(/"?bundle_id"?\s*[:=]\s*"?([A-Za-z0-9_-]+)/i);
        if (m) id = m[1];
      }
      if (id) {
        setBundleId(id);
        toast.success(`Opened bundle ${id}`);
        // Auto-fetch file list for the left rail
        logreaderListBundleFiles(id)
          .then((fRes) => {
            try {
              const p = JSON.parse(fRes) as unknown;
              const arr = Array.isArray(p)
                ? p
                : (p as Record<string, unknown>)?.files;
              if (Array.isArray(arr)) {
                setBundleFiles(
                  arr
                    .map((x) => (typeof x === "string" ? x : String((x as Record<string, unknown>)?.path ?? (x as Record<string, unknown>)?.name ?? "")))
                    .filter(Boolean)
                );
              }
            } catch {
              const lines = fRes
                .split(/\r?\n/)
                .map((l) => l.replace(/^[-*]\s*/, "").trim())
                .filter((l) => l && !l.startsWith("{") && l.includes("/"));
              if (lines.length) setBundleFiles(lines);
            }
          })
          .catch(() => {});
      }
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function runView(view: LogView = activeView, fileOverride?: string) {
    if (!bundleId.trim()) {
      toast.warning("Open an incident folder or enter a Bundle ID first.");
      return;
    }
    setBusy(true);
    setErr(null);
    setOutput("");
    try {
      if (view === "triage") {
        setOutput(await logreaderTriageErrors(bundleId.trim()));
      } else if (view === "files") {
        setOutput(await logreaderListBundleFiles(bundleId.trim()));
      } else if (view === "search") {
        if (!query.trim()) {
          toast.warning("Enter a search query.");
          setBusy(false);
          return;
        }
        setOutput(await logreaderSearchTrace(bundleId.trim(), query.trim()));
      } else if (view === "details") {
        if (!sigId.trim()) {
          toast.warning("Enter an error signature ID.");
          setBusy(false);
          return;
        }
        setOutput(
          await logreaderGetErrorDetails(bundleId.trim(), sigId.trim(), Number(contextLines) || 20)
        );
      } else if (view === "window") {
        if (!targetTime.trim()) {
          toast.warning("Enter a target timestamp.");
          setBusy(false);
          return;
        }
        setOutput(
          await logreaderGetIncidentWindow(bundleId.trim(), targetTime.trim(), Number(spanMin) || 5)
        );
      } else if (view === "tail") {
        const f = (fileOverride ?? relFile).trim();
        if (!f) {
          toast.warning("Pick a file from the left rail or enter a relative path.");
          setBusy(false);
          return;
        }
        setOutput(await logreaderTailLog(bundleId.trim(), f, Number(tailLines) || 150));
      }
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }

  const views: [LogView, string, React.ReactNode][] = [
    ["triage", "Error Triage", <AlertTriangle size={13} />],
    ["search", "Trace Search", <Search size={13} />],
    ["details", "Error Details", <Bug size={13} />],
    ["window", "Incident Window", <Clock size={13} />],
    ["tail", "Raw Tail", <ArrowDownToLine size={13} />],
    ["files", "Bundle Files", <FileText size={13} />],
  ];

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <EngineHeaderBar
        title="Log Reader"
        status={status}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
        meta={
          bundleId ? (
            <>
              <span style={{ color: "var(--border-strong)" }}>·</span>
              <span className="font-mono" style={{ color: "var(--text-primary)" }}>
                {bundleId}
              </span>
            </>
          ) : (
            <Tag tone="neutral">no bundle</Tag>
          )
        }
        extra={
          running && (
            <Button
              variant="primary"
              size="xs"
              icon={<FolderOpen size={12} />}
              loading={busy}
              onClick={ingestFolder}
            >
              Open folder
            </Button>
          )
        }
      />

      {!running ? (
        <EmptyState
          icon={<FileSearch size={28} />}
          title="Log Reader engine is stopped"
          description="Start the engine in the top bar to ingest nested zip incident archives and triage errors with ripgrep."
        />
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left rail: Views + Bundle files */}
          <aside
            className="flex w-[224px] shrink-0 flex-col border-r overflow-hidden"
            style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
          >
            <div className="border-b px-3 py-2 shrink-0" style={{ borderColor: "var(--border-hairline)" }}>
              <SectionLabel className="mb-1.5">Active bundle</SectionLabel>
              <Input
                mono
                value={bundleId}
                onChange={(e) => setBundleId(e.target.value)}
                placeholder="Open folder or paste ID"
              />
            </div>

            <div className="border-b p-2 shrink-0 flex flex-col gap-0.5" style={{ borderColor: "var(--border-hairline)" }}>
              <SectionLabel className="px-2 pb-1">Views</SectionLabel>
              {views.map(([id, label, icon]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveView(id)}
                  className={cn("wb-ease flex h-[28px] w-full items-center gap-2 rounded-[5px] px-2 text-left text-[12px] cursor-pointer")}
                  style={{
                    background: activeView === id ? "var(--bg-active)" : "transparent",
                    color: activeView === id ? "var(--text-primary)" : "var(--text-secondary)",
                    fontWeight: activeView === id ? 500 : 400,
                  }}
                >
                  <span style={{ color: activeView === id ? "var(--text-primary)" : "var(--text-muted)" }}>
                    {icon}
                  </span>
                  {label}
                </button>
              ))}
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-2 flex flex-col gap-0.5">
              <SectionLabel className="px-2 pb-1">
                Files ({bundleFiles.length})
              </SectionLabel>
              {bundleFiles.length === 0 ? (
                <div className="px-2 py-2 text-[11px]" style={{ color: "var(--text-muted)" }}>
                  Open a bundle to browse logs.
                </div>
              ) : (
                bundleFiles.map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => {
                      setRelFile(f);
                      setActiveView("tail");
                      runView("tail", f);
                    }}
                    title={f}
                    className="wb-ease flex items-center gap-1.5 rounded-[4px] px-2 py-1 text-left font-mono text-[11px] cursor-pointer hover:bg-[var(--bg-hover)]"
                    style={{
                      background: relFile === f && activeView === "tail" ? "var(--bg-active)" : undefined,
                      color: "var(--text-secondary)",
                    }}
                  >
                    <FileText size={10} className="shrink-0" style={{ color: "var(--text-muted)" }} />
                    <span className="truncate">{f}</span>
                  </button>
                ))
              )}
            </div>
          </aside>

          {/* Main stream pane */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {/* Contextual toolbar */}
            <div
              className="flex min-h-[42px] shrink-0 flex-wrap items-center gap-2 border-b px-4 py-1.5"
              style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
            >
              {activeView === "triage" && (
                <>
                  <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    Top deduplicated error signatures across all nodes
                  </span>
                  <div className="flex-1" />
                  <Button variant="primary" size="xs" loading={busy} disabled={!bundleId.trim()} onClick={() => runView("triage")}>
                    Run triage
                  </Button>
                </>
              )}

              {activeView === "files" && (
                <>
                  <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    List every extracted log file inside the active bundle
                  </span>
                  <div className="flex-1" />
                  <Button variant="primary" size="xs" loading={busy} disabled={!bundleId.trim()} onClick={() => runView("files")}>
                    List files
                  </Button>
                </>
              )}

              {activeView === "search" && (
                <>
                  <Input
                    mono
                    prefixIcon={<Search size={12} />}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") runView("search");
                    }}
                    placeholder="ripgrep query — e.g. TXN_LOAN_99182 or HTTP 500"
                    className="flex-1 min-w-[200px]"
                  />
                  <Button variant="primary" size="xs" loading={busy} disabled={!bundleId.trim() || !query.trim()} onClick={() => runView("search")}>
                    Search
                  </Button>
                </>
              )}

              {activeView === "details" && (
                <>
                  <Input
                    mono
                    value={sigId}
                    onChange={(e) => setSigId(e.target.value)}
                    placeholder="Error signature ID from triage"
                    className="flex-1 min-w-[180px]"
                  />
                  <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>Context</span>
                  <Input mono type="number" value={contextLines} onChange={(e) => setContextLines(e.target.value)} className="w-[68px]" />
                  <Button variant="primary" size="xs" loading={busy} disabled={!bundleId.trim() || !sigId.trim()} onClick={() => runView("details")}>
                    Inspect
                  </Button>
                </>
              )}

              {activeView === "window" && (
                <>
                  <Input
                    mono
                    value={targetTime}
                    onChange={(e) => setTargetTime(e.target.value)}
                    placeholder="Target timestamp (e.g. 2026-10-12 14:32:00)"
                    className="flex-1 min-w-[200px]"
                  />
                  <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>± min</span>
                  <Input mono type="number" value={spanMin} onChange={(e) => setSpanMin(e.target.value)} className="w-[64px]" />
                  <Button variant="primary" size="xs" loading={busy} disabled={!bundleId.trim() || !targetTime.trim()} onClick={() => runView("window")}>
                    Slice
                  </Button>
                </>
              )}

              {activeView === "tail" && (
                <>
                  <Input
                    mono
                    value={relFile}
                    onChange={(e) => setRelFile(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") runView("tail");
                    }}
                    placeholder="Relative path inside bundle"
                    className="flex-1 min-w-[200px]"
                  />
                  <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>Lines</span>
                  <Input mono type="number" value={tailLines} onChange={(e) => setTailLines(e.target.value)} className="w-[74px]" />
                  <Button variant="primary" size="xs" loading={busy} disabled={!bundleId.trim() || !relFile.trim()} onClick={() => runView("tail")}>
                    Tail
                  </Button>
                </>
              )}
            </div>

            {/* Full-height log stream */}
            <div className="min-h-0 flex-1 overflow-hidden" style={{ background: "var(--bg-canvas)" }}>
              {err ? (
                <div className="p-4">
                  <InlineAlert tone="error" title="Log Reader error" description={err} />
                </div>
              ) : busy ? (
                <div className="flex h-full items-center justify-center gap-2 text-[12px]" style={{ color: "var(--text-muted)" }}>
                  <Spinner /> Scanning archive…
                </div>
              ) : output ? (
                <ColorizedLogStream text={output} />
              ) : (
                <EmptyState
                  icon={<FileSearch size={24} />}
                  title={bundleId ? `Bundle ready: ${bundleId}` : "No incident bundle open"}
                  description={
                    bundleId
                      ? "Choose a view on the left and click Run to stream results."
                      : "Click “Open folder” in the top bar to ingest a directory of .log or .zip files."
                  }
                  action={
                    !bundleId && (
                      <Button variant="primary" icon={<FolderOpen size={12} />} onClick={ingestFolder}>
                        Open incident folder
                      </Button>
                    )
                  }
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
