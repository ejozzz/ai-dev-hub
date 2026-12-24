import { useCallback, useEffect, useRef, useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { FolderOpen, Unplug } from "lucide-react";
import {
  GitlabProject,
  gitlabGetSettings,
  gitlabListProjects,
  gitlabListRepoBranches,
  gitlabMatchLocalRepo,
  listRepos,
} from "../api/backend";
import { useGitlabProject } from "../store/gitlabProject";
import { Button, InlineAlert, Input, Select, Spinner, Tag } from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

export function ActiveProjectSettings() {
  const { toast } = useOverlay();
  const active = useGitlabProject((s) => s.active);
  const setActive = useGitlabProject((s) => s.setActive);

  const [connected, setConnected] = useState<boolean | null>(null);
  const [projects, setProjects] = useState<GitlabProject[]>([]);
  const [searchQ, setSearchQ] = useState("");
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [repoWarning, setRepoWarning] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string>(active?.id != null ? String(active.id) : "");

  useEffect(() => {
    gitlabGetSettings()
      .then((s) => setConnected(s.has_token && !!s.base_url))
      .catch(() => setConnected(false));
  }, []);

  const search = useCallback(
    async (q?: string) => {
      setLoading(true);
      try {
        setProjects(await gitlabListProjects(q));
      } catch (e) {
        toast.error(String(e));
      } finally {
        setLoading(false);
      }
    },
    [toast]
  );

  useEffect(() => {
    if (connected) search();
  }, [connected, search]);

  useEffect(() => {
    setSelectedId(active?.id != null ? String(active.id) : "");
  }, [active?.id]);

  const timer = useRef<number | null>(null);
  function onSearchInput(v: string) {
    setSearchQ(v);
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => search(v || undefined), 350);
  }

  async function applyActiveProject() {
    const idNum = Number(selectedId);
    const p = projects.find((x) => x.id === idNum);
    if (!p) return;
    setApplying(true);
    setRepoWarning(null);
    let localRepo: string | null = null;
    try {
      const repos = await listRepos()
        .then((r) => r.repos.map((x) => x.root))
        .catch(() => []);
      if (repos.length > 0) {
        localRepo = await gitlabMatchLocalRepo(p.path_with_namespace, repos);
      }
    } catch {
      /* matching best-effort */
    }
    try {
      await setActive({
        id: p.id,
        path_with_namespace: p.path_with_namespace,
        web_url: p.web_url,
        local_repo: localRepo,
      });
      toast.success(localRepo ? "Active project set · linked local clone" : "Active project set");
    } catch (e) {
      toast.error(`Could not save: ${String(e)}`);
    } finally {
      setApplying(false);
    }
  }

  async function linkLocalRepo() {
    if (!active) return;
    setRepoWarning(null);
    try {
      const dir = await open({ directory: true, multiple: false, title: "Select local git clone" });
      if (!dir || typeof dir !== "string") return;
      try {
        await gitlabListRepoBranches(dir);
      } catch (e) {
        setRepoWarning(`Could not read git branches from “${dir}” (${String(e)}).`);
      }
      await setActive({ ...active, local_repo: dir });
      toast.success("Linked local clone");
    } catch (e) {
      toast.error(String(e));
    }
  }

  async function unlinkLocalRepo() {
    if (!active) return;
    setRepoWarning(null);
    try {
      await setActive({ ...active, local_repo: null });
      toast.info("Unlinked local clone");
    } catch (e) {
      toast.error(String(e));
    }
  }

  return (
    <div className="flex flex-col">
      <div className="mb-4">
        <h2 className="text-[14px] font-semibold">Active Project</h2>
        <p className="mt-0.5 text-[12px]" style={{ color: "var(--text-secondary)" }}>
          Shared across Merge Requests, Compare, and Release Audit. Persisted across restarts.
        </p>
      </div>

      {connected === false && (
        <InlineAlert
          tone="warning"
          title="Connect GitLab first"
          description="Set your GitLab URL and token in the GitLab Connection tab."
          className="mb-4"
        />
      )}
      {repoWarning && <InlineAlert tone="warning" title={repoWarning} className="mb-4" />}

      <div className="border-t" style={{ borderColor: "var(--border-hairline)" }}>
        <div
          className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-start"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <label htmlFor="active-proj-search" className="text-[12px] font-medium pt-1">
            GitLab project
          </label>
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <Input
                id="active-proj-search"
                value={searchQ}
                onChange={(e) => onSearchInput(e.target.value)}
                placeholder="Filter projects…"
                disabled={connected === false}
              />
              {loading && <Spinner size={12} />}
            </div>
            <div className="flex items-center gap-2">
              <Select
                aria-label="Choose GitLab project"
                mono
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
                disabled={connected === false}
                className="flex-1"
              >
                <option value="">Select a project…</option>
                {projects.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.path_with_namespace}
                  </option>
                ))}
              </Select>
              <Button
                variant="primary"
                loading={applying}
                disabled={
                  connected === false ||
                  !selectedId ||
                  (Number(selectedId) === active?.id && Boolean(active))
                }
                onClick={applyActiveProject}
              >
                Apply
              </Button>
            </div>
          </div>
        </div>

        {active && (
          <div
            className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-center"
            style={{ borderColor: "var(--border-hairline)" }}
          >
            <span className="text-[12px] font-medium">Current selection</span>
            <div className="flex flex-wrap items-center gap-2">
              <Tag tone="accent">{active.path_with_namespace}</Tag>
            </div>
          </div>
        )}

        {active && (
          <div
            className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-center"
            style={{ borderColor: "var(--border-hairline)" }}
          >
            <div>
              <div className="text-[12px] font-medium">Local clone</div>
              <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                For Release Audit
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {active.local_repo ? (
                <>
                  <code className="text-[11.5px] break-all" style={{ color: "var(--led-green)" }}>
                    {active.local_repo}
                  </code>
                  <Button size="xs" icon={<FolderOpen size={11} />} onClick={linkLocalRepo}>
                    Change
                  </Button>
                  <Button size="xs" variant="danger" icon={<Unplug size={11} />} onClick={unlinkLocalRepo}>
                    Unlink
                  </Button>
                </>
              ) : (
                <>
                  <span className="text-[12px]" style={{ color: "var(--text-muted)" }}>
                    Not linked
                  </span>
                  <Button size="xs" icon={<FolderOpen size={11} />} onClick={linkLocalRepo}>
                    Link folder…
                  </Button>
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
