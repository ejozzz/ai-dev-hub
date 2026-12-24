import { useCallback, useEffect, useRef, useState } from "react";
import {
  Search,
  RotateCw,
  Trash2,
  GitBranch,
  Database,
  FolderOpen,
} from "lucide-react";
import {
  IndexJob,
  RepoStatus,
  listRepos,
  refreshRepo,
  removeRepo,
  repoStatus,
} from "../api/backend";
import {
  Button,
  EmptyState,
  InlineAlert,
  Input,
  SectionLabel,
  Spinner,
  StatusDot,
  Tag,
  cn,
} from "./ui/primitives";
import { Drawer, useOverlay } from "./ui/Overlay";

/**
 * Dense Linear-style repository table + slide-over inspector drawer.
 * Zero 3-column card grid soup.
 */
export function RepoDashboard({
  engineRunning,
  jobsByRepo,
  activeCount,
  pollError,
  onPollJobs,
  refreshTick = 0,
}: {
  engineRunning: boolean;
  jobsByRepo: Record<string, IndexJob>;
  activeCount: number;
  pollError: string | null;
  onPollJobs: () => Promise<void>;
  refreshTick?: number;
}) {
  const { toast, confirm } = useOverlay();
  const [statuses, setStatuses] = useState<RepoStatus[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "stale" | "insync">("all");
  const [selectedRepo, setSelectedRepo] = useState<string | null>(null);
  const [workingRepo, setWorkingRepo] = useState<string | null>(null);

  const load = useCallback(
    async (silent = true) => {
      if (!engineRunning) {
        setStatuses([]);
        return;
      }
      if (!silent) setLoading(true);
      setError(null);
      try {
        const list = await listRepos();
        const results = await Promise.all(
          list.repos.map((r) => repoStatus(r.name).catch(() => null))
        );
        setStatuses(results.filter((s): s is RepoStatus => s !== null));
      } catch (e) {
        setError(String(e));
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [engineRunning]
  );

  useEffect(() => {
    if (!engineRunning) return;
    load(false);
    const t = window.setInterval(() => load(true), 6000);
    return () => window.clearInterval(t);
  }, [engineRunning, load, refreshTick]);

  const prevActiveRef = useRef(activeCount);
  useEffect(() => {
    if (prevActiveRef.current > activeCount && engineRunning) load(true);
    prevActiveRef.current = activeCount;
  }, [activeCount, engineRunning, load]);

  async function onRefresh(repoName: string) {
    setWorkingRepo(repoName);
    try {
      const res = await refreshRepo(repoName, true);
      if (res && (res as { error?: string }).error) {
        toast.error(String((res as { error?: string }).error));
      } else {
        toast.info(`Refreshing ${repoName}…`);
      }
      await onPollJobs();
      await load(true);
    } catch (e) {
      toast.error(String(e));
    } finally {
      setWorkingRepo(null);
    }
  }

  async function onRemove(repoName: string) {
    const ok = await confirm({
      title: `Remove index for “${repoName}”?`,
      body: "Your source code is NOT touched. Only the .code-context index (search data, embeddings, graph cache) is deleted to free disk space.",
      confirmText: "Remove index",
      danger: true,
    });
    if (!ok) return;
    setWorkingRepo(repoName);
    try {
      const res = (await removeRepo(repoName, false)) as { freed?: string };
      toast.success(`Removed ${repoName}${res?.freed ? ` · freed ${res.freed}` : ""}`);
      if (selectedRepo === repoName) setSelectedRepo(null);
      await load(true);
    } catch (e) {
      toast.error(String(e));
    } finally {
      setWorkingRepo(null);
    }
  }

  const staleCount = statuses.filter((s) => s.stale === true).length;
  const syncCount = statuses.filter((s) => s.stale === false).length;

  const known = new Set(statuses.map((s) => s.repo));
  const orphanJobs = Object.values(jobsByRepo).filter(
    (j) => j.repo && !known.has(j.repo) && j.status !== "done"
  );

  const filtered = statuses.filter((s) => {
    if (query && !s.repo.toLowerCase().includes(query.toLowerCase())) return false;
    if (filter === "stale") return s.stale === true;
    if (filter === "insync") return s.stale === false;
    return true;
  });

  const activeItem = statuses.find((s) => s.repo === selectedRepo) ?? null;

  if (!engineRunning) {
    return (
      <EmptyState
        icon={<Database size={28} />}
        title="Hub Engine is stopped"
        description="Start the engine in the top bar to manage indexed repositories and live embeddings."
      />
    );
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Filter toolbar */}
      <div
        className="flex h-[40px] shrink-0 items-center gap-2.5 border-b px-4"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
      >
        <Input
          aria-label="Search repositories"
          prefixIcon={<Search size={12} />}
          placeholder="Filter repositories…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="w-[220px]"
        />
        <div
          className="inline-flex items-center rounded-[5px] border p-0.5"
          style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
        >
          {(
            [
              ["all", `All ${statuses.length}`],
              ["stale", `Stale ${staleCount}`],
              ["insync", `Synced ${syncCount}`],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setFilter(id)}
              className="wb-ease rounded-[4px] px-2 py-[2px] text-[11px] font-medium cursor-pointer"
              style={{
                background: filter === id ? "var(--bg-active)" : "transparent",
                color: filter === id ? "var(--text-primary)" : "var(--text-muted)",
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex-1" />
        <Button
          variant="ghost"
          size="xs"
          icon={<RotateCw size={12} />}
          loading={loading}
          onClick={() => load(false)}
        >
          Refresh
        </Button>
      </div>

      {(pollError || error) && (
        <div className="border-b px-4 py-2" style={{ borderColor: "var(--border-hairline)" }}>
          <InlineAlert tone="error" title={error || pollError} />
        </div>
      )}

      {/* Full-bleed table */}
      <div className="min-h-0 flex-1 overflow-auto">
        {filtered.length === 0 && orphanJobs.length === 0 && !loading ? (
          <EmptyState
            icon={<FolderOpen size={24} />}
            title="No matching repositories"
            description="Add a repository or document folder from the top bar."
          />
        ) : (
          <table className="w-full border-collapse text-left">
            <thead
              className="sticky top-0 z-10 border-b"
              style={{ background: "var(--bg-canvas)", borderColor: "var(--border-hairline)" }}
            >
              <tr>
                {["Status", "Repository", "Branch", "Files", "Embeddings", "Submodules", ""].map(
                  (h, i) => (
                    <th
                      key={i}
                      className={cn(
                        "h-[30px] px-4 text-[10.5px] font-semibold uppercase tracking-[0.06em]",
                        i === 3 && "text-right",
                        i === 6 && "w-[88px] text-right"
                      )}
                      style={{ color: "var(--text-muted)" }}
                    >
                      {h}
                    </th>
                  )
                )}
              </tr>
            </thead>
            <tbody>
              {orphanJobs.map((j) => {
                const pct = typeof j.percent === "number" && j.percent > 0 ? j.percent : 0;
                return (
                  <tr
                    key={`job-${j.repo}`}
                    className="border-b"
                    style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
                  >
                    <td className="h-[36px] px-4">
                      <span className="inline-flex items-center gap-1.5 text-[11px]" style={{ color: "var(--accent)" }}>
                        <Spinner size={11} /> indexing
                      </span>
                    </td>
                    <td className="h-[36px] px-4 font-mono text-[12px] font-medium">{j.repo}</td>
                    <td className="h-[36px] px-4 text-[11.5px]" style={{ color: "var(--text-muted)" }}>—</td>
                    <td className="h-[36px] px-4 text-right text-[11.5px]" style={{ color: "var(--text-muted)" }}>—</td>
                    <td className="h-[36px] px-4" colSpan={2}>
                      <div className="flex items-center gap-2">
                        <div className="h-[3px] w-[100px] overflow-hidden rounded-full" style={{ background: "var(--border-hairline)" }}>
                          <div
                            className="h-full rounded-full"
                            style={{ width: pct > 0 ? `${pct}%` : "25%", background: "var(--accent)" }}
                          />
                        </div>
                        <span className="font-mono tabular-nums text-[11px]" style={{ color: "var(--text-secondary)" }}>
                          {pct > 0 ? `${pct}%` : j.phase ?? "working…"}
                        </span>
                      </div>
                    </td>
                    <td />
                  </tr>
                );
              })}

              {filtered.map((s) => {
                const job = jobsByRepo[s.repo];
                const jobActive = job && (job.status === "queued" || job.status === "running");
                const stale = s.stale === true;
                const isDoc =
                  s.repo.toLowerCase().includes("doc") ||
                  (s.root ? s.root.toLowerCase().includes("doc") : false);
                const branch = s.git?.current_branch ?? (s.git?.detached ? "detached" : "—");
                const pct = jobActive
                  ? typeof job.percent === "number" && job.percent > 0
                    ? job.percent
                    : 0
                  : s.embeddings?.percent ?? (s.indexed ? 100 : 0);
                const subs = s.git?.submodules ?? [];
                const staleSubs = subs.filter((m) => m.stale).length;
                const selected = selectedRepo === s.repo;

                return (
                  <tr
                    key={s.repo}
                    onClick={() => setSelectedRepo(s.repo)}
                    className="wb-ease border-b cursor-pointer hover:bg-[var(--bg-hover)]"
                    style={{
                      borderColor: "var(--border-hairline)",
                      background: selected ? "var(--bg-active)" : undefined,
                    }}
                  >
                    <td className="h-[36px] px-4 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 text-[11.5px]">
                        <StatusDot
                          state={
                            jobActive
                              ? "busy"
                              : stale
                              ? "warning"
                              : s.stale === null
                              ? "stopped"
                              : "running"
                          }
                        />
                        <span
                          style={{
                            color: jobActive
                              ? "var(--accent)"
                              : stale
                              ? "var(--led-amber)"
                              : s.stale === null
                              ? "var(--text-muted)"
                              : "var(--text-secondary)",
                          }}
                        >
                          {jobActive ? "indexing" : stale ? "stale" : s.stale === null ? "untracked" : "sync"}
                        </span>
                      </span>
                    </td>
                    <td className="h-[36px] px-4">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[12px] font-medium">{s.repo}</span>
                        {isDoc && <Tag tone="blue">docs</Tag>}
                      </div>
                    </td>
                    <td className="h-[36px] px-4">
                      <span className="inline-flex items-center gap-1 font-mono text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
                        <GitBranch size={11} style={{ color: "var(--text-muted)" }} />
                        {branch}
                      </span>
                    </td>
                    <td
                      className="h-[36px] px-4 text-right font-mono tabular-nums text-[11.5px]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {s.files ?? 0}
                    </td>
                    <td className="h-[36px] px-4">
                      <div className="flex items-center gap-2">
                        <div className="h-[3px] w-[72px] overflow-hidden rounded-full" style={{ background: "var(--border-hairline)" }}>
                          <div
                            className="h-full rounded-full wb-ease"
                            style={{
                              width: jobActive && pct === 0 ? "25%" : `${Math.min(100, pct)}%`,
                              background: jobActive ? "var(--accent)" : pct >= 100 ? "var(--led-green)" : "var(--text-secondary)",
                            }}
                          />
                        </div>
                        <span className="font-mono tabular-nums text-[11px]" style={{ color: "var(--text-muted)" }}>
                          {jobActive && pct === 0 ? job.phase ?? "…" : `${pct}%`}
                        </span>
                      </div>
                    </td>
                    <td className="h-[36px] px-4 text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
                      {subs.length === 0 ? (
                        <span style={{ color: "var(--text-muted)" }}>—</span>
                      ) : staleSubs > 0 ? (
                        <Tag tone="amber">{staleSubs} stale</Tag>
                      ) : (
                        <span className="tabular-nums">{subs.length} ok</span>
                      )}
                    </td>
                    <td className="h-[36px] px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-1">
                        <Button
                          variant="ghost"
                          size="xs"
                          icon={<RotateCw size={11} />}
                          loading={workingRepo === s.repo}
                          disabled={Boolean(jobActive)}
                          aria-label={`Refresh ${s.repo}`}
                          onClick={() => onRefresh(s.repo)}
                        />
                        <Button
                          variant="ghost"
                          size="xs"
                          icon={<Trash2 size={11} />}
                          disabled={Boolean(jobActive) || workingRepo === s.repo}
                          aria-label={`Remove ${s.repo}`}
                          onClick={() => onRemove(s.repo)}
                        />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Slide-over Inspector Drawer */}
      <Drawer
        open={Boolean(activeItem)}
        title={activeItem?.repo ?? ""}
        subtitle={activeItem?.root}
        onClose={() => setSelectedRepo(null)}
        footer={
          activeItem && (
            <>
              <Button
                variant="danger"
                icon={<Trash2 size={12} />}
                onClick={() => onRemove(activeItem.repo)}
              >
                Remove index
              </Button>
              <Button
                variant="primary"
                icon={<RotateCw size={12} />}
                loading={workingRepo === activeItem.repo}
                onClick={() => onRefresh(activeItem.repo)}
              >
                Refresh index
              </Button>
            </>
          )
        }
      >
        {activeItem && (
          <div className="flex flex-col gap-5 text-[12px]">
            <div>
              <SectionLabel className="mb-2">Overview</SectionLabel>
              <div className="flex flex-col divide-y" style={{ borderColor: "var(--border-hairline)" }}>
                {[
                  ["Disk path", activeItem.root ?? "—", true],
                  ["Files indexed", String(activeItem.files ?? 0), true],
                  ["Indexed branch", activeItem.git?.indexed_branch ?? "—", true],
                  ["Current branch", activeItem.git?.current_branch ?? "—", true],
                  [
                    "Embeddings",
                    activeItem.embeddings
                      ? `${activeItem.embeddings.done}/${activeItem.embeddings.total} (${activeItem.embeddings.percent}%)`
                      : activeItem.indexed
                      ? "100%"
                      : "0%",
                    true,
                  ],
                ].map(([k, v, mono]) => (
                  <div
                    key={String(k)}
                    className="flex items-start justify-between gap-3 py-2"
                    style={{ borderColor: "var(--border-hairline)" }}
                  >
                    <span className="shrink-0" style={{ color: "var(--text-muted)" }}>
                      {k}
                    </span>
                    <span
                      className={cn("text-right break-all", Boolean(mono) && "font-mono text-[11.5px]")}
                    >
                      {v}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {activeItem.hint && (
              <InlineAlert tone="warning" title="Sync note" description={activeItem.hint} />
            )}

            {activeItem.git?.submodules && activeItem.git.submodules.length > 0 && (
              <div>
                <SectionLabel className="mb-2">Submodules</SectionLabel>
                <div className="rounded-[5px] border" style={{ borderColor: "var(--border-hairline)" }}>
                  {activeItem.git.submodules.map((m, idx) => (
                    <div
                      key={m.path}
                      className="flex items-center justify-between gap-2 px-3 py-2"
                      style={{
                        borderTop: idx > 0 ? "1px solid var(--border-hairline)" : undefined,
                      }}
                    >
                      <span className="font-mono text-[11.5px] truncate">{m.path}</span>
                      <Tag tone={m.stale ? "amber" : "green"}>
                        {m.current_branch ?? "—"}
                      </Tag>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
