import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeftRight, GitCompare, FileCode2, AlertTriangle, Plus, X } from "lucide-react";
import {
  GitlabBranch,
  GitlabCompareResult,
  gitlabCompareRefs,
  gitlabListBranches,
} from "../api/backend";
import { UnifiedDiff } from "./UnifiedDiff";
import { useGitlabProject } from "../store/gitlabProject";
import {
  Button,
  EmptyState,
  InlineAlert,
  Input,
  SectionLabel,
  Select,
  Spinner,
  Tag,
} from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    year: "2-digit",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

interface AheadBehindEntry {
  ahead: number | null;
  behind: number | null;
  error?: string;
}

export function CompareWorkbench() {
  const { toast } = useOverlay();
  const active = useGitlabProject((s) => s.active);
  const projectId = active?.id;

  const [branches, setBranches] = useState<GitlabBranch[]>([]);
  const [branchSearch, setBranchSearch] = useState("");
  const [loadingBranches, setLoadingBranches] = useState(false);

  const [base, setBase] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [pickBranch, setPickBranch] = useState("");
  const [aheadBehind, setAheadBehind] = useState<Record<string, AheadBehindEntry>>({});
  const [computing, setComputing] = useState(false);

  const [src, setSrc] = useState("");
  const [tgt, setTgt] = useState("");
  const [diff, setDiff] = useState<GitlabCompareResult | null>(null);
  const [diffIdx, setDiffIdx] = useState(0);
  const [diffLoading, setDiffLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadBranches = useCallback(
    async (search?: string) => {
      if (projectId == null) return;
      setLoadingBranches(true);
      try {
        const list = await gitlabListBranches(projectId, search);
        setBranches((prev) => {
          const map: Record<string, GitlabBranch> = {};
          for (const b of prev) map[b.name] = b;
          for (const b of list) map[b.name] = b;
          return Object.values(map);
        });
        if (!search) {
          const def = list.find((b) => b.default)?.name ?? list[0]?.name ?? "";
          setBase((prev) => prev || def);
          setTgt((prev) => prev || def);
        }
      } catch (e) {
        toast.error(String(e));
      } finally {
        setLoadingBranches(false);
      }
    },
    [projectId, toast]
  );

  const timerRef = useRef<number | null>(null);
  function handleSearchChange(val: string) {
    setBranchSearch(val);
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => loadBranches(val || undefined), 300);
  }

  useEffect(() => {
    setBranches([]);
    setSelected([]);
    setAheadBehind({});
    setDiff(null);
    if (projectId != null) loadBranches();
  }, [projectId, loadBranches]);

  const byName = useMemo(() => {
    const m: Record<string, GitlabBranch> = {};
    for (const b of branches) m[b.name] = b;
    return m;
  }, [branches]);

  async function computeMatrix() {
    if (projectId == null || !base || selected.length === 0) return;
    setComputing(true);
    setError(null);
    try {
      const entries = await Promise.all(
        selected.map(async (name): Promise<readonly [string, AheadBehindEntry]> => {
          if (name === base) return [name, { ahead: 0, behind: 0 }];
          const [aRes, bRes] = await Promise.allSettled([
            gitlabCompareRefs(projectId, base, name).then((r) => r.commits.length),
            gitlabCompareRefs(projectId, name, base).then((r) => r.commits.length),
          ]);
          const ahead = aRes.status === "fulfilled" ? aRes.value : null;
          const behind = bRes.status === "fulfilled" ? bRes.value : null;
          const errs: string[] = [];
          if (aRes.status === "rejected") errs.push(String(aRes.reason));
          if (bRes.status === "rejected") errs.push(String(bRes.reason));
          return [name, { ahead, behind, error: errs.length ? errs.join("; ") : undefined }];
        })
      );
      setAheadBehind(Object.fromEntries(entries));
      const failed = entries.filter(([, v]) => Boolean(v.error)).length;
      if (failed > 0) setError(`Failed to compare ${failed} branch(es) against ${base}.`);
    } catch (e) {
      setError(String(e));
    } finally {
      setComputing(false);
    }
  }

  async function loadDiff() {
    if (projectId == null || !src || !tgt) return;
    if (src === tgt) {
      toast.warning("Pick two different branches to compare.");
      return;
    }
    setDiffLoading(true);
    setError(null);
    setDiff(null);
    setDiffIdx(0);
    try {
      setDiff(await gitlabCompareRefs(projectId, src, tgt));
    } catch (e) {
      setError(String(e));
    } finally {
      setDiffLoading(false);
    }
  }

  function addBranch(name: string) {
    if (!name || selected.includes(name)) return;
    setSelected((prev) => [...prev, name]);
    setPickBranch("");
  }

  if (!active) {
    return (
      <EmptyState
        icon={<GitCompare size={24} />}
        title="No active project"
        description="Select a project in Settings → Active Project to compare branches."
      />
    );
  }

  const sameRef = Boolean(src && tgt && src === tgt);
  const activeDiffFile = diff?.diffs[diffIdx] ?? null;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Top control strip */}
      <div
        className="flex flex-wrap items-center gap-2 border-b px-4 py-2 shrink-0"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
      >
        <Select
          aria-label="Source branch"
          mono
          value={src}
          onChange={(e) => setSrc(e.target.value)}
          className="w-[180px]"
        >
          <option value="">Source branch…</option>
          {branches.map((b) => (
            <option key={b.name} value={b.name}>{b.name}</option>
          ))}
        </Select>

        <Button
          variant="ghost"
          size="xs"
          icon={<ArrowLeftRight size={12} />}
          aria-label="Swap source and target branches"
          onClick={() => {
            setSrc(tgt);
            setTgt(src);
          }}
        />

        <Select
          aria-label="Target branch"
          mono
          value={tgt}
          onChange={(e) => setTgt(e.target.value)}
          className="w-[180px]"
        >
          <option value="">Target branch…</option>
          {branches.map((b) => (
            <option key={b.name} value={b.name}>{b.name}</option>
          ))}
        </Select>

        <Button
          variant="primary"
          size="xs"
          loading={diffLoading}
          disabled={!src || !tgt || sameRef}
          onClick={loadDiff}
        >
          Compare diff
        </Button>

        <div className="flex-1" />

        <Input
          mono
          value={branchSearch}
          onChange={(e) => handleSearchChange(e.target.value)}
          placeholder="Search remote branches…"
          className="w-[190px]"
        />
        {loadingBranches && <Spinner size={12} />}
      </div>

      {sameRef && (
        <div className="border-b px-4 py-2" style={{ borderColor: "var(--border-hairline)" }}>
          <InlineAlert tone="warning" title="Source and target are the same branch." />
        </div>
      )}
      {error && (
        <div className="border-b px-4 py-2" style={{ borderColor: "var(--border-hairline)" }}>
          <InlineAlert tone="error" title={error} />
        </div>
      )}

      {/* Split body: Matrix + Diff */}
      <div className="flex min-h-0 flex-1 flex-col overflow-auto">
        {/* Compact branch ahead/behind matrix */}
        <section className="border-b shrink-0" style={{ borderColor: "var(--border-hairline)" }}>
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b" style={{ borderColor: "var(--border-hairline)" }}>
            <div className="flex items-center gap-2">
              <SectionLabel>Branch matrix vs</SectionLabel>
              <Select aria-label="Matrix base branch" mono value={base} onChange={(e) => setBase(e.target.value)} className="w-[140px]">
                {branches.map((b) => (
                  <option key={b.name} value={b.name}>{b.name}</option>
                ))}
              </Select>
              <Select
                aria-label="Add branch to matrix"
                mono
                value={pickBranch}
                onChange={(e) => addBranch(e.target.value)}
                className="w-[160px]"
              >
                <option value="">+ Add branch…</option>
                {branches
                  .filter((b) => !selected.includes(b.name))
                  .map((b) => (
                    <option key={b.name} value={b.name}>{b.name}</option>
                  ))}
              </Select>
              <Button
                size="xs"
                icon={<Plus size={11} />}
                loading={computing}
                disabled={!base || selected.length === 0}
                onClick={computeMatrix}
              >
                Compute
              </Button>
            </div>
          </div>

          {selected.length > 0 && (
            <table className="w-full border-collapse text-left text-[12px]">
              <tbody>
                {selected.map((name) => {
                  const b = byName[name];
                  const ab = aheadBehind[name];
                  return (
                    <tr
                      key={name}
                      className="border-b hover:bg-[var(--bg-hover)]"
                      style={{ borderColor: "var(--border-hairline)" }}
                    >
                      <td className="h-[34px] px-4 font-mono font-medium whitespace-nowrap">
                        {name} {b?.default && <Tag tone="blue">default</Tag>}
                      </td>
                      <td className="h-[34px] px-3 truncate max-w-[300px]" style={{ color: "var(--text-secondary)" }}>
                        {b?.commit?.title ?? "—"}
                      </td>
                      <td className="h-[34px] px-3 font-mono tabular-nums text-[11px] whitespace-nowrap" style={{ color: "var(--text-muted)" }}>
                        {fmtDate(b?.commit?.committed_date ?? b?.commit?.authored_date ?? null)}
                      </td>
                      <td className="h-[34px] px-3 whitespace-nowrap">
                        {name === base ? (
                          <span style={{ color: "var(--text-muted)" }}>base</span>
                        ) : !ab ? (
                          <span style={{ color: "var(--text-muted)" }}>—</span>
                        ) : ab.error ? (
                          <Tag tone="red" icon={<AlertTriangle size={10} />}>error</Tag>
                        ) : (
                          <span className="inline-flex gap-1.5 font-mono tabular-nums text-[11px]">
                            <Tag tone="green">↑{ab.ahead ?? "?"}</Tag>
                            <Tag tone="red">↓{ab.behind ?? "?"}</Tag>
                          </span>
                        )}
                      </td>
                      <td className="h-[34px] w-[36px] px-2 text-right">
                        <button
                          type="button"
                          aria-label={`Remove ${name}`}
                          onClick={() => setSelected((prev) => prev.filter((n) => n !== name))}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                          style={{ color: "var(--text-muted)" }}
                        >
                          <X size={11} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </section>

        {/* Diff viewer */}
        <div className="flex min-h-[260px] flex-1 overflow-hidden">
          {diffLoading ? (
            <div className="flex flex-1 items-center justify-center gap-2 text-[12px]" style={{ color: "var(--text-muted)" }}>
              <Spinner /> Comparing {src} → {tgt}…
            </div>
          ) : !diff ? (
            <EmptyState
              icon={<GitCompare size={24} />}
              title="Pick source and target branches"
              description="Click Compare diff above to inspect commits and file-level unified diffs."
              className="w-full"
            />
          ) : diff.diffs.length === 0 ? (
            <EmptyState
              title="No file differences"
              description={`${src} and ${tgt} have identical content.`}
              className="w-full"
            />
          ) : (
            <>
              <aside
                className="w-[240px] shrink-0 overflow-y-auto border-r p-1.5 flex flex-col gap-0.5"
                style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
              >
                <div className="px-2 py-1 text-[10.5px]" style={{ color: "var(--text-muted)" }}>
                  {diff.commits.length} commits · {diff.diffs.length} files
                  {diff.compare_timeout && " · truncated"}
                </div>
                {diff.diffs.map((f, i) => {
                  const name = f.new_path.split("/").pop() ?? f.new_path;
                  const badge = f.new_file ? "A" : f.deleted_file ? "D" : f.renamed_file ? "R" : "M";
                  const col = f.new_file
                    ? "var(--led-green)"
                    : f.deleted_file
                    ? "var(--led-red)"
                    : "var(--led-amber)";
                  return (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setDiffIdx(i)}
                      title={f.new_path}
                      className="wb-ease flex h-[28px] w-full items-center gap-2 rounded-[4px] px-2 text-left text-[11.5px] cursor-pointer hover:bg-[var(--bg-hover)]"
                      style={{ background: diffIdx === i ? "var(--bg-active)" : "transparent" }}
                    >
                      <span className="font-mono w-[12px] text-[10px] font-semibold" style={{ color: col }}>
                        {badge}
                      </span>
                      <span className="font-mono truncate">{name}</span>
                    </button>
                  );
                })}
              </aside>
              <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
                {activeDiffFile && (
                  <>
                    <div
                      className="flex h-[32px] shrink-0 items-center gap-2 border-b px-4 font-mono text-[11.5px]"
                      style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
                    >
                      <FileCode2 size={12} style={{ color: "var(--text-muted)" }} />
                      <span className="truncate">{activeDiffFile.new_path}</span>
                    </div>
                    <div className="min-h-0 flex-1 overflow-auto">
                      <UnifiedDiff diff={activeDiffFile.diff} />
                    </div>
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
