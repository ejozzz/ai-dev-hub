import { Plus } from "lucide-react";
import { open } from "@tauri-apps/plugin-dialog";
import { useState } from "react";
import {
  EngineStatus,
  IndexJob,
  indexRepo,
  resolveEnginePath,
} from "../api/backend";
import { EngineHeaderBar } from "./ui/EngineHeaderBar";
import { Button } from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";
import { RepoDashboard } from "./RepoDashboard";

/**
 * Hub Engine screen: 44px unified top bar + full-bleed dense repository table
 * with slide-over detail drawer.
 */
export function EngineScreen({
  status,
  jobsByRepo,
  activeCount,
  pollError,
  onPollJobs,
  onStart,
  onStop,
  onRestart,
}: {
  status: EngineStatus;
  jobsByRepo: Record<string, IndexJob>;
  activeCount: number;
  pollError: string | null;
  onPollJobs: () => Promise<void>;
  onStart: () => Promise<void>;
  onStop: () => Promise<void>;
  onRestart: () => Promise<void>;
}) {
  const { toast } = useOverlay();
  const [adding, setAdding] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const running = status.status === "running";

  async function onAddFolder() {
    try {
      const dir = await open({
        directory: true,
        multiple: false,
        title: "Select a repository or document folder",
      });
      if (!dir || typeof dir !== "string") return;
      setAdding(true);
      const res = (await indexRepo(dir, true)) as Record<string, unknown>;
      await onPollJobs();
      setRefreshTick((t) => t + 1);
      if (res?.docs_ingested || res?.docs) {
        toast.success(`Document repo '${String(res?.repo ?? "")}' ingested & indexing`);
      } else {
        toast.success("Indexing started");
      }
    } catch (e) {
      toast.error(String(e));
    } finally {
      setAdding(false);
    }
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <EngineHeaderBar
        title="Hub Engine"
        status={status}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
        resolvePath={resolveEnginePath}
        extra={
          <Button
            variant="primary"
            size="xs"
            icon={<Plus size={12} />}
            loading={adding}
            disabled={!running}
            onClick={onAddFolder}
          >
            Add folder
          </Button>
        }
      />
      <div className="min-h-0 flex-1 overflow-hidden">
        <RepoDashboard
          engineRunning={running}
          jobsByRepo={jobsByRepo}
          activeCount={activeCount}
          pollError={pollError}
          onPollJobs={onPollJobs}
          refreshTick={refreshTick}
        />
      </div>
    </div>
  );
}
