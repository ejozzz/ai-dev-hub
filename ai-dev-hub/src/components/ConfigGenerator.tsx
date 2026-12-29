import { useEffect, useState } from "react";
import { Copy, Check } from "lucide-react";
import { generateConfig, GeneratedConfig, Ide, resolveEnginePath } from "../api/backend";
import { Button, InlineAlert, Select } from "./ui/primitives";
import { Modal, useOverlay } from "./ui/Overlay";

const IDES: { value: Ide; label: string }[] = [
  { value: "kiro", label: "Kiro" },
  { value: "claudecode", label: "Claude Code" },
  { value: "qoder", label: "Qoder" },
  { value: "vscode", label: "VS Code" },
];

export function ConfigGenerator() {
  const { toast } = useOverlay();
  const [ide, setIde] = useState<Ide>("kiro");
  const [includeCodeContext, setIncludeCodeContext] = useState(true);
  const [includeRhel, setIncludeRhel] = useState(false);
  const [includeDb, setIncludeDb] = useState(false);
  const [includeWin, setIncludeWin] = useState(false);
  const [includeMemory, setIncludeMemory] = useState(false);
  const [includeLogreader, setIncludeLogreader] = useState(false);
  const [includeGitlab, setIncludeGitlab] = useState(false);
  const [result, setResult] = useState<GeneratedConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enginePath, setEnginePath] = useState<string | null>(null);
  const [engineMissing, setEngineMissing] = useState(false);

  useEffect(() => {
    resolveEnginePath()
      .then((p) => {
        setEnginePath(p || null);
        setEngineMissing(!p);
      })
      .catch(() => setEngineMissing(true));
  }, []);

  async function onGenerate() {
    setError(null);
    if (
      !includeCodeContext &&
      !includeRhel &&
      !includeDb &&
      !includeWin &&
      !includeMemory &&
      !includeLogreader &&
      !includeGitlab
    ) {
      setError("Select at least one engine to include.");
      return;
    }
    try {
      const res = await generateConfig({
        ide,
        ccServePath: enginePath || "cc_serve",
        repos: [],
        includeCodeContext,
        includeRhel,
        includeDb,
        includeWin,
        includeMemory,
        includeLogreader,
        includeGitlab,
      });
      setResult(res);
    } catch (e) {
      setError(String(e));
    }
  }

  const options: [string, boolean, (v: boolean) => void, string][] = [
    ["Code-context", includeCodeContext, setIncludeCodeContext, "Indexed repositories"],
    ["RHEL Server", includeRhel, setIncludeRhel, "Remote SSH"],
    ["DB Connector", includeDb, setIncludeDb, "Read-only Oracle & MongoDB"],
    ["Windows Server", includeWin, setIncludeWin, "Remote WinRM"],
    ["Memory Engine", includeMemory, setIncludeMemory, "Recall & style"],
    ["Log Reader", includeLogreader, setIncludeLogreader, "Incident triage"],
    ["GitLab", includeGitlab, setIncludeGitlab, "MRs & repos"],
  ];

  return (
    <div className="flex flex-col">
      <div className="mb-4">
        <h2 className="text-[14px] font-semibold">MCP Config Generator</h2>
        <p className="mt-0.5 text-[12px]" style={{ color: "var(--text-secondary)" }}>
          Generate ready-to-paste MCP server snippets for your IDE. Paths are auto-filled; the hub never edits IDE files directly.
        </p>
      </div>

      {engineMissing && includeCodeContext && (
        <InlineAlert
          tone="warning"
          title="cc_serve not auto-located"
          description="Check Settings → About for the resolved binary path. The generated snippet may need manual adjustment."
          className="mb-4"
        />
      )}

      <div className="border-t" style={{ borderColor: "var(--border-hairline)" }}>
        <div
          className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-center"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <label htmlFor="mcp-ide" className="text-[12px] font-medium">
            Target IDE
          </label>
          <Select id="mcp-ide" value={ide} onChange={(e) => setIde(e.target.value as Ide)} className="w-[200px]">
            {IDES.map((i) => (
              <option key={i.value} value={i.value}>
                {i.label}
              </option>
            ))}
          </Select>
        </div>

        <div
          className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-start"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <span className="text-[12px] font-medium pt-0.5">Included engines</span>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {options.map(([label, checked, setter, hint]) => (
              <label
                key={label}
                className="flex items-start gap-2 rounded-[5px] border px-2.5 py-2 cursor-pointer hover:bg-[var(--bg-hover)]"
                style={{ borderColor: checked ? "var(--border-strong)" : "var(--border-hairline)" }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(e) => setter(e.target.checked)}
                  className="mt-[2px]"
                />
                <div className="min-w-0">
                  <div className="text-[12px] font-medium leading-tight">{label}</div>
                  <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                    {hint}
                  </div>
                </div>
              </label>
            ))}
          </div>
        </div>

        <div className="flex justify-end pt-4">
          <Button variant="primary" onClick={onGenerate}>
            Generate config
          </Button>
        </div>
      </div>

      {error && <InlineAlert tone="error" title={error} className="mt-4" />}

      <Modal
        open={Boolean(result)}
        onClose={() => setResult(null)}
        title={result ? `MCP config · ${result.ide}` : "MCP config"}
        width={620}
        footer={
          <Button variant="primary" onClick={() => setResult(null)}>
            Done
          </Button>
        }
      >
        {result && (
          <div className="flex flex-col gap-3">
            <InlineAlert tone="info" title={result.placement_note} />
            {[
              ["code-context", result.code_context],
              ["rhel-mcp", result.rhel],
              ["db-connector", result.db],
              ["winserver-connector", result.win],
              ["mcp-memory", result.memory],
              ["mcp-log-reader", result.logreader],
              ["gitlab", result.gitlab],
            ]
              .filter(([, text]) => Boolean(text))
              .map(([label, text]) => (
                <SnippetBlock
                  key={label}
                  label={label!}
                  text={text!}
                  onCopy={() => toast.success(`${label} config copied`)}
                />
              ))}
            {result.note && (
              <p className="text-[11.5px]" style={{ color: "var(--text-muted)" }}>
                {result.note}
              </p>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}

function SnippetBlock({
  label,
  text,
  onCopy,
}: {
  label: string;
  text: string;
  onCopy: () => void;
}) {
  const [copied, setCopied] = useState(false);

  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <span className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.06em]" style={{ color: "var(--text-muted)" }}>
          {label}
        </span>
        <Button
          size="xs"
          icon={copied ? <Check size={10} /> : <Copy size={10} />}
          onClick={() => {
            navigator.clipboard.writeText(text).then(() => {
              setCopied(true);
              onCopy();
              window.setTimeout(() => setCopied(false), 1500);
            });
          }}
        >
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <pre
        className="font-mono overflow-x-auto rounded-[5px] border p-3 text-[11.5px] leading-[1.55]"
        style={{
          background: "var(--bg-canvas)",
          borderColor: "var(--border-hairline)",
        }}
      >
        {text}
      </pre>
    </div>
  );
}
