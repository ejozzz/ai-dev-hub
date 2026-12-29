import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ExternalLink,
  FileCode2,
  GitBranch,
  AlertTriangle,
} from "lucide-react";
import { GitlabMrChanges, gitlabGetMrDiffs } from "../api/backend";
import { UnifiedDiff } from "./UnifiedDiff";
import { Button, EmptyState, InlineAlert, Kbd, SectionLabel, Spinner, Tag } from "./ui/primitives";

/**
 * Focused Split-Rail Merge Request Diff Viewer:
 * Left rail: clickable file list with new/deleted/renamed badges
 * Right pane: full-height unified diff with line numbers
 */
export function MrDetail({
  projectId,
  iid,
  hasConflicts,
  onBack,
}: {
  projectId: number;
  iid: number;
  hasConflicts?: boolean;
  onBack: () => void;
}) {
  const [data, setData] = useState<GitlabMrChanges | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedIdx, setSelectedIdx] = useState(0);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onBack();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onBack]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setSelectedIdx(0);
    gitlabGetMrDiffs(projectId, iid)
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((e) => {
        if (!cancelled) setError(String(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, iid]);

  const activeFile = data?.changes[selectedIdx] ?? null;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Focused 44px Header */}
      <header
        data-tauri-drag-region
        className="flex h-[44px] shrink-0 items-center justify-between gap-3 border-b pl-4 pr-[136px] select-none"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
      >
        <div data-tauri-drag-region className="flex items-center gap-2.5 min-w-0">
          <Button variant="ghost" size="xs" icon={<ArrowLeft size={13} />} onClick={onBack}>
            Back
          </Button>
          <Kbd>Esc</Kbd>
          <span style={{ color: "var(--border-strong)" }}>|</span>
          <span className="font-mono text-[11.5px]" style={{ color: "var(--text-muted)" }}>
            !{iid}
          </span>
          <h1 className="truncate text-[13.5px] font-semibold">
            {data?.title ?? "Loading…"}
          </h1>
          {hasConflicts && (
            <Tag tone="red" icon={<AlertTriangle size={10} />}>
              conflicts
            </Tag>
          )}
        </div>
        {data?.web_url && (
          <a
            href={data.web_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-[5px] border px-2.5 h-[26px] text-[11.5px] font-medium shrink-0 hover:bg-[var(--bg-hover)]"
            style={{ borderColor: "var(--border-hairline)", color: "var(--text-primary)" }}
          >
            GitLab <ExternalLink size={11} />
          </a>
        )}
      </header>

      {loading ? (
        <div className="flex flex-1 items-center justify-center gap-2 text-[12px]" style={{ color: "var(--text-muted)" }}>
          <Spinner /> Loading diff…
        </div>
      ) : error ? (
        <div className="p-4">
          <InlineAlert tone="error" title={error} />
        </div>
      ) : !data ? null : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* File tree rail */}
          <aside
            className="flex w-[240px] shrink-0 flex-col border-r overflow-hidden"
            style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
          >
            <div className="border-b px-3 py-2 shrink-0" style={{ borderColor: "var(--border-hairline)" }}>
              <div className="inline-flex items-center gap-1 font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                <GitBranch size={11} />
                <span className="truncate">{data.source_branch} → {data.target_branch}</span>
              </div>
              <div className="mt-1 text-[10.5px]" style={{ color: "var(--text-muted)" }}>
                {data.changes.length} files · {data.author?.username ?? "—"}
              </div>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-1.5 flex flex-col gap-0.5">
              <SectionLabel className="px-2 pb-1">Changed files</SectionLabel>
              {data.changes.map((f, i) => {
                const name = f.new_path.split("/").pop() ?? f.new_path;
                const badge = f.new_file ? "A" : f.deleted_file ? "D" : f.renamed_file ? "R" : "M";
                const color = f.new_file
                  ? "var(--led-green)"
                  : f.deleted_file
                  ? "var(--led-red)"
                  : "var(--led-amber)";
                return (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setSelectedIdx(i)}
                    title={f.new_path}
                    className="wb-ease flex h-[28px] w-full items-center gap-2 rounded-[4px] px-2 text-left text-[11.5px] cursor-pointer hover:bg-[var(--bg-hover)]"
                    style={{
                      background: selectedIdx === i ? "var(--bg-active)" : "transparent",
                    }}
                  >
                    <span className="font-mono w-[12px] shrink-0 text-[10px] font-semibold" style={{ color }}>
                      {badge}
                    </span>
                    <span className="font-mono min-w-0 flex-1 truncate">{name}</span>
                  </button>
                );
              })}
            </div>
          </aside>

          {/* Diff canvas */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {activeFile ? (
              <>
                <div
                  className="flex h-[34px] shrink-0 items-center justify-between border-b px-4 font-mono text-[11.5px]"
                  style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
                >
                  <span className="inline-flex items-center gap-2 truncate">
                    <FileCode2 size={12} style={{ color: "var(--text-muted)" }} />
                    {activeFile.renamed_file
                      ? `${activeFile.old_path} → ${activeFile.new_path}`
                      : activeFile.new_path}
                  </span>
                  {activeFile.new_file && <Tag tone="green">new</Tag>}
                  {activeFile.deleted_file && <Tag tone="red">deleted</Tag>}
                  {activeFile.renamed_file && <Tag tone="neutral">renamed</Tag>}
                </div>
                <div className="min-h-0 flex-1 overflow-auto">
                  <UnifiedDiff diff={activeFile.diff} />
                </div>
              </>
            ) : (
              <EmptyState title="No file changes" description="This merge request has no diff hunks." />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
