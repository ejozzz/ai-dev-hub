import { useCallback, useEffect, useState } from "react";
import {
  RotateCw,
  GitBranch,
  MessageSquare,
  Settings,
  AlertTriangle,
  GitPullRequest,
  GitCompare,
  ShieldCheck,
} from "lucide-react";
import { MrDetail } from "./MrDetail";
import { CompareWorkbench } from "./CompareWorkbench";
import { ReleaseAudit } from "./ReleaseAudit";
import { GitlabMR, gitlabListMrs } from "../api/backend";
import { useGitlabProject } from "../store/gitlabProject";
import type { View } from "../App";
import type { SettingsTab } from "./SettingsScreen";
import {
  Button,
  EmptyState,
  InlineAlert,
  StatusDot,
  Tag,
  cn,
} from "./ui/primitives";

type MrState = "opened" | "merged" | "closed" | "all";
type GitlabTab = "mrs" | "compare" | "audit";

export function GitlabScreen({
  onNavigate,
}: {
  onNavigate?: (v: View, settingsTab?: SettingsTab) => void;
}) {
  const active = useGitlabProject((s) => s.active);
  const hydrated = useGitlabProject((s) => s.hydrated);

  const [tab, setTab] = useState<GitlabTab>("mrs");
  const [mrState, setMrState] = useState<MrState>("opened");
  const [mrs, setMrs] = useState<GitlabMR[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openMr, setOpenMr] = useState<GitlabMR | null>(null);

  const loadMrs = useCallback(async (pid: number, state: MrState) => {
    setLoading(true);
    setError(null);
    try {
      setMrs(await gitlabListMrs(pid, state));
    } catch (e) {
      setError(String(e));
      setMrs([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (active) loadMrs(active.id, mrState);
    else setMrs([]);
  }, [active, mrState, loadMrs]);

  // Focused MR Diff View takes over the full canvas
  if (openMr != null && active) {
    return (
      <MrDetail
        projectId={active.id}
        iid={openMr.iid}
        hasConflicts={openMr.has_conflicts}
        onBack={() => setOpenMr(null)}
      />
    );
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 44px Header */}
      <header
        data-tauri-drag-region
        className="flex h-[44px] shrink-0 items-center justify-between gap-3 border-b pl-4 pr-[136px] select-none"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
      >
        <div data-tauri-drag-region className="flex items-center gap-3 min-w-0">
          <h1 data-tauri-drag-region className="text-[14px] font-semibold tracking-[-0.015em] shrink-0">GitLab</h1>
          {active && (
            <span
              className="font-mono text-[11.5px] truncate"
              style={{ color: "var(--text-secondary)" }}
            >
              {active.path_with_namespace}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {active && tab === "mrs" && (
            <Button
              variant="ghost"
              size="xs"
              icon={<RotateCw size={11} />}
              loading={loading}
              onClick={() => loadMrs(active.id, mrState)}
            >
              Refresh
            </Button>
          )}
          <Button
            size="xs"
            icon={<Settings size={11} />}
            onClick={() => onNavigate?.("settings", "project")}
          >
            Change project
          </Button>
        </div>
      </header>

      {hydrated && !active ? (
        <EmptyState
          icon={<GitBranch size={28} />}
          title="No active GitLab project"
          description="Pick a project in Settings → Active Project to browse merge requests, compare branches, and run Release Audit."
          action={
            <Button
              variant="primary"
              icon={<Settings size={12} />}
              onClick={() => onNavigate?.("settings", "project")}
            >
              Choose active project
            </Button>
          }
        />
      ) : (
        <>
          {/* Sub-view bar */}
          <div
            className="flex h-[38px] shrink-0 items-center justify-between gap-3 border-b px-4"
            style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
          >
            <div className="flex items-center gap-1">
              {(
                [
                  ["mrs", "Merge Requests", <GitPullRequest size={12} />],
                  ["compare", "Compare", <GitCompare size={12} />],
                  ["audit", "Release Audit", <ShieldCheck size={12} />],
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

            {tab === "mrs" && (
              <div
                className="inline-flex items-center rounded-[5px] border p-0.5"
                style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
              >
                {(
                  [
                    ["opened", "Open"],
                    ["merged", "Merged"],
                    ["closed", "Closed"],
                    ["all", "All"],
                  ] as const
                ).map(([v, label]) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => setMrState(v)}
                    className="wb-ease rounded-[4px] px-2 py-[2px] text-[11px] font-medium cursor-pointer"
                    style={{
                      background: mrState === v ? "var(--bg-active)" : "transparent",
                      color: mrState === v ? "var(--text-primary)" : "var(--text-muted)",
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Content */}
          <div className="min-h-0 flex-1 overflow-hidden">
            {tab === "mrs" && (
              <div className="h-full overflow-auto">
                {error && (
                  <div className="p-4">
                    <InlineAlert tone="error" title={error} />
                  </div>
                )}
                {!loading && mrs.length === 0 && !error ? (
                  <EmptyState
                    icon={<GitPullRequest size={24} />}
                    title="No merge requests"
                    description={`Nothing matches “${mrState}” in this project.`}
                  />
                ) : (
                  <div>
                    {mrs.map((mr) => {
                      const dotState =
                        mr.state === "opened"
                          ? "running"
                          : mr.state === "merged"
                          ? "info"
                          : "stopped";
                      return (
                        <button
                          key={mr.iid}
                          type="button"
                          onClick={() => setOpenMr(mr)}
                          className="wb-ease flex h-[40px] w-full items-center gap-3 border-b px-4 text-left cursor-pointer hover:bg-[var(--bg-hover)]"
                          style={{ borderColor: "var(--border-hairline)" }}
                        >
                          <StatusDot state={dotState} />
                          <span className="font-mono tabular-nums text-[11.5px] w-[42px] shrink-0" style={{ color: "var(--text-muted)" }}>
                            !{mr.iid}
                          </span>
                          <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium">
                            {mr.title}
                          </span>
                          {mr.draft && <Tag tone="neutral">draft</Tag>}
                          {mr.has_conflicts && (
                            <Tag tone="red" icon={<AlertTriangle size={10} />}>
                              conflicts
                            </Tag>
                          )}
                          <span
                            className="hidden md:inline font-mono text-[11px] truncate max-w-[200px]"
                            style={{ color: "var(--text-muted)" }}
                          >
                            {mr.source_branch} → {mr.target_branch}
                          </span>
                          <span
                            className="hidden sm:inline text-[11.5px] w-[96px] truncate text-right"
                            style={{ color: "var(--text-secondary)" }}
                          >
                            {mr.author?.username ?? "—"}
                          </span>
                          <span
                            className="font-mono tabular-nums inline-flex w-[36px] items-center justify-end gap-1 text-[11px]"
                            style={{ color: mr.user_notes_count > 0 ? "var(--text-secondary)" : "var(--text-muted)" }}
                          >
                            {mr.user_notes_count > 0 ? (
                              <>
                                <MessageSquare size={10} />
                                {mr.user_notes_count}
                              </>
                            ) : (
                              "—"
                            )}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {tab === "compare" && <CompareWorkbench />}
            {tab === "audit" && <ReleaseAudit />}
          </div>
        </>
      )}
    </div>
  );
}
