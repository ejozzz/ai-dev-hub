import { useEffect, useState } from "react";
import { Copy, Check } from "lucide-react";
import pkg from "../../package.json";
import brandLogo from "../assets/ai_dev_hub_lockup.png";
import { GitlabSettings } from "./GitlabSettings";
import { ActiveProjectSettings } from "./ActiveProjectSettings";
import { ConfigGenerator } from "./ConfigGenerator";
import { resolveEnginePath } from "../api/backend";
import { Button, cn } from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

export type SettingsTab = "connection" | "project" | "mcp-config" | "about";

/**
 * macOS / Raycast-style grouped preference rows centered at 720px max width.
 */
export function SettingsScreen({
  activeTab,
  onTabChange,
}: {
  activeTab?: SettingsTab;
  onTabChange?: (tab: SettingsTab) => void;
}) {
  const [innerTab, setInnerTab] = useState<SettingsTab>(activeTab ?? "connection");
  const currentTab = activeTab ?? innerTab;

  const setTab = (t: SettingsTab) => {
    setInnerTab(t);
    onTabChange?.(t);
  };

  const tabs: [SettingsTab, string][] = [
    ["connection", "GitLab Connection"],
    ["project", "Active Project"],
    ["mcp-config", "MCP Config"],
    ["about", "About"],
  ];

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header
        data-tauri-drag-region
        className="flex h-[44px] shrink-0 items-center justify-between border-b pl-5 pr-[136px] select-none"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
      >
        <h1 data-tauri-drag-region className="text-[14px] font-semibold tracking-[-0.015em]">Settings</h1>
        <div className="flex items-center gap-1">
          {tabs.map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={cn("wb-ease rounded-[5px] px-2.5 py-1 text-[12px] font-medium cursor-pointer")}
              style={{
                background: currentTab === id ? "var(--bg-active)" : "transparent",
                color: currentTab === id ? "var(--text-primary)" : "var(--text-secondary)",
              }}
            >
              {label}
            </button>
          ))}
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-[700px]">
          {currentTab === "connection" && <GitlabSettings />}
          {currentTab === "project" && <ActiveProjectSettings />}
          {currentTab === "mcp-config" && <ConfigGenerator />}
          {currentTab === "about" && <AboutSection />}
        </div>
      </div>
    </div>
  );
}

function AboutSection() {
  const { toast } = useOverlay();
  const [enginePath, setEnginePath] = useState("checking…");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    resolveEnginePath()
      .then((p) => setEnginePath(p || "not found"))
      .catch(() => setEnginePath("error resolving path"));
  }, []);

  function copyDiag() {
    const text = [
      `AI Dev Hub v${pkg.version}`,
      `Transport: stdio (local-first, no listening port)`,
      `cc_serve path: ${enginePath}`,
      `Platform: ${navigator.platform}`,
    ].join("\n");
    navigator.clipboard
      .writeText(text)
      .then(() => {
        setCopied(true);
        toast.success("Diagnostics copied");
        window.setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => toast.error("Copy failed"));
  }

  const rows: [string, string, boolean][] = [
    ["Version", `v${pkg.version}`, true],
    ["Bundled engines", "code-context, rhel-mcp, db-connector, winserver-connector, mcp-memory, mcp-log-reader", false],
    ["cc_serve path", enginePath, true],
    ["Transport", "stdio · no listening port", false],
    ["Token storage", "OS keychain", false],
  ];

  return (
    <div>
      <div
        className="mb-5 inline-flex items-center rounded-[8px] border px-5 py-3.5"
        style={{ background: "#f8fafc", borderColor: "var(--border-hairline)" }}
      >
        <img
          src={brandLogo}
          alt="AI Dev Hub — Local Engine & Orchestration Hub"
          className="h-[46px] w-auto object-contain select-none"
          draggable={false}
        />
      </div>

      <div className="mb-4 flex items-center justify-between gap-4">
        <div>
          <h2 className="text-[14px] font-semibold">About AI Dev Hub</h2>
          <p className="mt-0.5 text-[12px]" style={{ color: "var(--text-secondary)" }}>
            Local-first, port-free MCP desktop control plane.
          </p>
        </div>
        <Button size="xs" icon={copied ? <Check size={11} /> : <Copy size={11} />} onClick={copyDiag}>
          Copy diagnostics
        </Button>
      </div>

      <div className="border-t" style={{ borderColor: "var(--border-hairline)" }}>
        {rows.map(([k, v, mono]) => (
          <div
            key={k}
            className="grid grid-cols-[160px_1fr] gap-4 border-b py-3 text-[12px]"
            style={{ borderColor: "var(--border-hairline)" }}
          >
            <span style={{ color: "var(--text-secondary)" }}>{k}</span>
            <span className={cn("break-all", mono && "font-mono text-[11.5px]")}>{v}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
