import { useCallback, useEffect, useRef, useState } from "react";
import { IndexJob, IndexStatusAll, indexStatus } from "../api/backend";

/**
 * Tracks indexing/refresh jobs by polling index_status while the engine runs.
 * Keyed by repo name so each repo card shows its own progress.
 * Surfaces transient polling failures via `pollError` instead of hiding hangs.
 */
export function useIndexJobs(engineRunning: boolean, onJobDone?: () => void) {
  const [jobsByRepo, setJobsByRepo] = useState<Record<string, IndexJob>>({});
  const [pollError, setPollError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const doneCb = useRef(onJobDone);
  doneCb.current = onJobDone;

  const poll = useCallback(async () => {
    if (!engineRunning) return;
    try {
      const all = (await indexStatus()) as IndexStatusAll;
      setPollError(null);
      if (!all.jobs) return;
      setJobsByRepo((prev) => {
        const next: Record<string, IndexJob> = {};
        let anyJustFinished = false;
        for (const j of all.jobs) {
          if (!j.repo) continue;
          next[j.repo] = j;
          const was = prev[j.repo];
          if (was && was.status !== "done" && j.status === "done") {
            anyJustFinished = true;
          }
        }
        if (anyJustFinished) doneCb.current?.();
        return next;
      });
    } catch (e) {
      setPollError(String(e));
    }
  }, [engineRunning]);

  useEffect(() => {
    if (!engineRunning) {
      setJobsByRepo({});
      setPollError(null);
      return;
    }
    poll();
    timer.current = window.setInterval(poll, 1500);
    return () => {
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [engineRunning, poll]);

  const activeCount = Object.values(jobsByRepo).filter(
    (j) => j.status === "queued" || j.status === "running"
  ).length;

  return { jobsByRepo, activeCount, pollError, poll };
}
