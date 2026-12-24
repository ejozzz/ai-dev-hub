import { useCallback, useEffect, useState } from "react";
import {
  ShieldCheck,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Database,
  FileArchive,
  ChevronRight,
  ChevronDown,
} from "lucide-react";
import {
  ReleaseAuditResult,
  gitlabListRepoBranches,
  gitlabReleaseAudit,
} from "../api/backend";
import { useGitlabProject } from "../store/gitlabProject";
import {
  Button,
  EmptyState,
  InlineAlert,
  Input,
  Select,
  StatusDot,
  Tag,
} from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

/**
 * Razor-sharp Release Audit:
 * Compact top toolbar + single-line GO / REVIEW / NO-GO scorecard strip
 * + hairline expandable ticket rows (zero rainbow-bordered card grid).
 */
export function ReleaseAudit() {
  const { toast } = useOverlay();
  const active = useGitlabProject((s) => s.active);
  const repoPath = active?.local_repo ?? null;

  const [branches, setBranches] = useState<string[]>([]);
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [ticketsText, setTicketsText] = useState("");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ReleaseAuditResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const loadBranches = useCallback(async () => {
    if (!repoPath) return;
    try {
      setBranches(await gitlabListRepoBranches(repoPath));
    } catch (e) {
      toast.error(String(e));
    }
  }, [repoPath, toast]);

  useEffect(() => {
    loadBranches();
  }, [loadBranches]);

  async function run() {
    if (!repoPath || !source || !target) return;
    const tickets = ticketsText
      .split(/[\s,;]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    if (tickets.length === 0) {
      toast.warning("Enter at least one ticket number.");
      return;
    }
    setRunning(true);
    setError(null);
    setResult(null);
    setExpanded(new Set());
    try {
      setResult(await gitlabReleaseAudit(repoPath, source, target, tickets));
    } catch (e) {
      setError(String(e));
    } finally {
      setRunning(false);
    }
  }

  function toggleTicket(ticket: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(ticket)) next.delete(ticket);
      else next.add(ticket);
      return next;
    });
  }

  if (!active) {
    return (
      <EmptyState
        icon={<ShieldCheck size={24} />}
        title="No active project"
        description="Select a project in Settings → Active Project to run a release audit."
      />
    );
  }
  if (!repoPath) {
    return (
      <div className="p-6 max-w-[640px]">
        <InlineAlert
          tone="warning"
          title="No local git clone linked"
          description="Release Audit runs locally on disk. Link a clone in Settings → Active Project."
        />
      </div>
    );
  }

  const gateMeta =
    result?.gate === "go"
      ? { color: "var(--led-green)", bg: "var(--led-green-soft)", label: "GO", dot: "running" as const }
      : result?.gate === "no_go"
      ? { color: "var(--led-red)", bg: "var(--led-red-soft)", label: "NO-GO", dot: "error" as const }
      : { color: "var(--led-amber)", bg: "var(--led-amber-soft)", label: "REVIEW", dot: "warning" as const };

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Compact audit toolbar */}
      <div
        className="flex flex-wrap items-center gap-2 border-b px-4 py-2 shrink-0"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
      >
        <Select aria-label="Source branch" mono value={source} onChange={(e) => setSource(e.target.value)} className="w-[150px]">
          <option value="">Source (uat)…</option>
          {branches.map((b) => (
            <option key={b} value={b}>{b}</option>
          ))}
        </Select>
        <span style={{ color: "var(--text-muted)" }}>→</span>
        <Select aria-label="Target branch" mono value={target} onChange={(e) => setTarget(e.target.value)} className="w-[150px]">
          <option value="">Target (prod)…</option>
          {branches.map((b) => (
            <option key={b} value={b}>{b}</option>
          ))}
        </Select>
        <Input
          aria-label="Ticket numbers"
          mono
          value={ticketsText}
          onChange={(e) => setTicketsText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") run();
          }}
          placeholder="Tickets: 33828 28370 34051…"
          className="flex-1 min-w-[190px]"
        />
        <Button
          variant="primary"
          size="xs"
          icon={<ShieldCheck size={12} />}
          loading={running}
          disabled={!source || !target}
          onClick={run}
        >
          Run audit
        </Button>
      </div>

      {error && (
        <div className="border-b px-4 py-2" style={{ borderColor: "var(--border-hairline)" }}>
          <InlineAlert tone="error" title={error} />
        </div>
      )}

      {!result ? (
        <EmptyState
          icon={<ShieldCheck size={24} />}
          title="Read-only release gatekeeper"
          description="Verify approved tickets against the target branch using patch-id matching plus Liquibase & binary risk checks."
        />
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          {result.staleness.map((s, i) => (
            <div key={i} className="border-b px-4 py-2" style={{ borderColor: "var(--border-hairline)" }}>
              <InlineAlert tone="warning" title={s} />
            </div>
          ))}

          {/* Single-line Scorecard Strip */}
          <div
            className="flex flex-wrap items-center justify-between gap-4 border-b px-5 py-3"
            style={{ background: gateMeta.bg, borderColor: "var(--border-hairline)" }}
          >
            <div className="flex items-center gap-3 min-w-0">
              <StatusDot state={gateMeta.dot} size={8} />
              <span
                className="font-mono text-[15px] font-semibold tracking-[0.04em]"
                style={{ color: gateMeta.color }}
              >
                {gateMeta.label}
              </span>
              <span style={{ color: "var(--border-strong)" }}>|</span>
              <div className="min-w-0">
                <div className="text-[12.5px] font-medium truncate">{result.gate_reason}</div>
                <div className="font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                  {result.source} → {result.target}
                  {result.merge_base ? ` · base ${result.merge_base.slice(0, 9)}` : ""}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-4 font-mono tabular-nums text-[12px]">
              <span style={{ color: "var(--led-green)" }}>{result.ready_count} ready</span>
              {result.partial_count > 0 && (
                <span style={{ color: "var(--led-amber)" }}>{result.partial_count} partial</span>
              )}
              {result.already_done_count > 0 && (
                <span style={{ color: "var(--led-blue)" }}>{result.already_done_count} done</span>
              )}
              {result.not_found.length > 0 && (
                <span style={{ color: "var(--led-red)" }}>{result.not_found.length} missing</span>
              )}
              {result.risk_count > 0 && (
                <span style={{ color: "var(--led-purple)" }}>{result.risk_count} at risk</span>
              )}
            </div>
          </div>

          {/* Hairline ticket rows */}
          <div>
            {result.tickets.map((t) => {
              const isOpen = expanded.has(t.ticket);
              const tone =
                t.verdict === "ready"
                  ? "green"
                  : t.verdict === "already_done"
                  ? "blue"
                  : t.verdict === "not_found"
                  ? "red"
                  : "amber";
              const label =
                t.verdict === "ready"
                  ? "ready"
                  : t.verdict === "already_done"
                  ? "on target"
                  : t.verdict === "not_found"
                  ? "not found"
                  : "partial";

              return (
                <div key={t.ticket} className="border-b" style={{ borderColor: "var(--border-hairline)" }}>
                  <button
                    type="button"
                    onClick={() => t.found && toggleTicket(t.ticket)}
                    className="wb-ease flex h-[40px] w-full items-center gap-3 px-5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <span className="w-[14px] shrink-0" style={{ color: "var(--text-muted)" }}>
                      {t.found ? (
                        isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />
                      ) : null}
                    </span>
                    <span className="font-mono text-[12.5px] font-medium w-[110px] shrink-0">
                      {t.ticket}
                    </span>
                    <Tag tone={tone}>{label}</Tag>
                    <span className="min-w-0 flex-1 truncate text-[12px]" style={{ color: "var(--text-secondary)" }}>
                      {t.found
                        ? t.missing_count > 0
                          ? `${t.missing_count} commit(s) to promote · ${t.present_count} already present`
                          : `${t.present_count} commit(s), all on target`
                        : `No commits reference this on ${result.source}`}
                    </span>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {t.risk.includes("liquibase") && (
                        <Tag tone="amber" icon={<Database size={10} />}>Liquibase</Tag>
                      )}
                      {t.risk.includes("binary") && (
                        <Tag tone="purple" icon={<FileArchive size={10} />}>Binary</Tag>
                      )}
                    </div>
                  </button>

                  {isOpen && (
                    <div
                      className="border-t px-10 py-2.5 flex flex-col gap-2"
                      style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
                    >
                      {t.commits.map((c) => (
                        <div key={c.sha} className="flex flex-col gap-0.5 py-1 text-[12px]">
                          <div className="flex flex-wrap items-center gap-2">
                            {c.present ? (
                              <CheckCircle2 size={13} style={{ color: "var(--led-green)" }} />
                            ) : (
                              <XCircle size={13} style={{ color: "var(--led-red)" }} />
                            )}
                            <span className="font-mono text-[11px] font-semibold">
                              {c.present ? "PRESENT" : "MISSING"}
                            </span>
                            <code className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                              {c.sha}
                            </code>
                            <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                              {c.date} · {c.author}
                            </span>
                            {c.flags.includes("LIQUIBASE") && <Tag tone="amber">Liquibase</Tag>}
                            {c.flags.includes("BINARY") && <Tag tone="purple">Binary</Tag>}
                          </div>
                          <div className="pl-5 text-[12px]">{c.subject}</div>
                          {c.flags.length > 0 && (
                            <div className="pl-5 flex flex-col gap-0.5">
                              {c.files
                                .filter(
                                  (f) =>
                                    /master\.xml|app-changelog\.xml|liquibase|changelog/i.test(f) ||
                                    /\.(docx|rtf|xlsx|pdf|jar|zip|png|jpg|class)$/i.test(f)
                                )
                                .map((f) => (
                                  <span
                                    key={f}
                                    className="font-mono text-[11px] inline-flex items-center gap-1"
                                    style={{ color: "var(--led-amber)" }}
                                  >
                                    <AlertTriangle size={10} /> {f}
                                  </span>
                                ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
