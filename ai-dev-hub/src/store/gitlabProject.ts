import { create } from "zustand";
import { ActiveProject, gitlabGetActiveProject, gitlabSetActiveProject } from "../api/backend";

/**
 * App-wide active GitLab project (a GitLab project linked to a local repo).
 * Persisted in settings.json via the backend; hydrated once on load.
 * Reverts optimistic state and rethrows if persisting fails.
 */
interface GitlabProjectState {
  active: ActiveProject | null;
  hydrated: boolean;
  hydrate: () => Promise<void>;
  setActive: (p: ActiveProject | null) => Promise<void>;
}

export const useGitlabProject = create<GitlabProjectState>((set, get) => ({
  active: null,
  hydrated: false,
  hydrate: async () => {
    try {
      const p = await gitlabGetActiveProject();
      set({ active: p, hydrated: true });
    } catch {
      set({ hydrated: true });
    }
  },
  setActive: async (p) => {
    const prev = get().active;
    set({ active: p });
    try {
      await gitlabSetActiveProject(p);
    } catch (e) {
      set({ active: prev });
      throw e;
    }
  },
}));
