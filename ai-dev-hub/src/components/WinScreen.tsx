import { useCallback, useEffect, useState } from "react";
import {
  Plus,
  Play,
  RotateCw,
  Trash2,
  Monitor,
  Terminal,
  Globe,
  Cog,
  ScrollText,
  FileText,
  Unplug,
  AlertTriangle,
  Cpu,
  MonitorUp,
} from "lucide-react";
import {
  EngineStatus,
  WinResult,
  winDisconnect,
  winEventLog,
  winIisSiteStatus,
  winIisSites,
  winListConnections,
  winOpenRdp,
  winReadLog,
  winRecycleAppPool,
  winRemoveConnection,
  winRestartIisSite,
  winRunPowershell,
  winSaveConnection,
  winServiceStatus,
  winSetActiveConnection,
  winSetAppPool,
  winSetService,
  winSystemInfo,
} from "../api/backend";
import { EngineHeaderBar } from "./ui/EngineHeaderBar";
import {
  Button,
  EmptyState,
  Field,
  InlineAlert,
  Input,
  Kbd,
  SectionLabel,
  Select,
  StatusDot,
  Tag,
  Textarea,
  cn,
} from "./ui/primitives";
import { Modal, useOverlay } from "./ui/Overlay";

interface ConnRow {
  name: string;
  host?: string;
  port?: number;
  username?: string;
  transport?: string;
  use_https?: boolean;
  active?: boolean;
}

function toConnRows(result: Record<string, unknown>): ConnRow[] {
  const activeName = result?.active_name != null ? String(result.active_name) : null;
  const raw = (result?.hosts ?? []) as unknown;
  if (!Array.isArray(raw)) return [];
  return raw.map((item, i) => {
    const obj = (item ?? {}) as Record<string, unknown>;
    const name = String(obj.name ?? `conn-${i}`);
    return {
      name,
      host: obj.host != null ? String(obj.host) : undefined,
      port: typeof obj.port === "number" ? obj.port : undefined,
      username: obj.username != null ? String(obj.username) : undefined,
      transport: obj.transport != null ? String(obj.transport) : undefined,
      use_https: Boolean(obj.use_https),
      active: activeName != null ? name === activeName : Boolean(obj.is_active),
    };
  });
}

function splitEventLine(line: string): string[] {
  const parts = line.split("\t");
  if (parts.length <= 5) return parts;
  return [...parts.slice(0, 4), parts.slice(4).join("\t")];
}

function OutputPane({ result }: { result: WinResult | null }) {
  if (!result) return null;
  if (result.requires_confirmation) {
    return <InlineAlert tone="warning" title={String(result.warning ?? "Confirmation required.")} />;
  }
  if (result.success === false && result.error) {
    return <InlineAlert tone="error" title="Error" description={String(result.error)} />;
  }
  const out = String(result.stdout ?? "").trim();
  const err = String(result.stderr ?? "").trim();
  return (
    <div className="flex flex-col gap-2">
      {err && <InlineAlert tone="warning" title="stderr" description={err} />}
      <pre
        className="font-mono whitespace-pre-wrap break-words rounded-[5px] border p-3 text-[11.5px] leading-[1.6]"
        style={{ background: "var(--bg-subtle)", borderColor: "var(--border-hairline)" }}
      >
        {out || JSON.stringify(result, null, 2)}
      </pre>
    </div>
  );
}

type WinTab = "ps" | "iis" | "services" | "events" | "file";

/**
 * Ops Console for Windows Server (WinRM):
 * Matches RHEL's split hosts-rail + workbench canvas. Every mutating action
 * opens an explicit confirmation dialog before calling confirm=true.
 */
export function WinScreen({
  status,
  onStart,
  onStop,
  onRestart,
}: {
  status: EngineStatus;
  onStart: () => Promise<void>;
  onStop: () => Promise<void>;
  onRestart: () => Promise<void>;
}) {
  const { toast, confirm } = useOverlay();
  const running = status.status === "running";

  const [conns, setConns] = useState<ConnRow[]>([]);
  const [selected, setSelected] = useState("");
  const [loadingConns, setLoadingConns] = useState(false);
  const [connErr, setConnErr] = useState<string | null>(null);
  const [activatingConn, setActivatingConn] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [tab, setTab] = useState<WinTab>("ps");

  // PowerShell
  const [script, setScript] = useState("");
  const [psTimeout, setPsTimeout] = useState("60");
  const [psRes, setPsRes] = useState<WinResult | null>(null);
  const [psBusy, setPsBusy] = useState(false);

  // IIS
  const [site, setSite] = useState("");
  const [siteAction, setSiteAction] = useState("restart");
  const [pool, setPool] = useState("");
  const [poolAction, setPoolAction] = useState("recycle");
  const [iisRes, setIisRes] = useState<WinResult | null>(null);
  const [iisBusy, setIisBusy] = useState(false);

  // Services
  const [svc, setSvc] = useState("");
  const [svcAction, setSvcAction] = useState("restart");
  const [svcRes, setSvcRes] = useState<WinResult | null>(null);
  const [svcBusy, setSvcBusy] = useState(false);

  // Events
  const [logName, setLogName] = useState("Application");
  const [level, setLevel] = useState("0");
  const [count, setCount] = useState("50");
  const [evRows, setEvRows] = useState<string[][]>([]);
  const [evErr, setEvErr] = useState<string | null>(null);
  const [evBusy, setEvBusy] = useState(false);

  // Log file tail
  const [logPath, setLogPath] = useState("");
  const [tailN, setTailN] = useState("200");
  const [fileRes, setFileRes] = useState<WinResult | null>(null);
  const [fileBusy, setFileBusy] = useState(false);

  const loadConns = useCallback(async () => {
    if (!running) return;
    setLoadingConns(true);
    setConnErr(null);
    try {
      const res = await winListConnections();
      const rows = toConnRows(res);
      setConns(rows);
      setSelected((prev) => {
        if (prev && rows.some((r) => r.name === prev)) return prev;
        return rows.find((r) => r.active)?.name ?? rows[0]?.name ?? "";
      });
    } catch (e) {
      setConnErr(String(e));
    } finally {
      setLoadingConns(false);
    }
  }, [running]);

  useEffect(() => {
    if (running) loadConns();
  }, [running, loadConns]);

  const target = selected || undefined;
  const selectedHost = conns.find((c) => c.name === selected) ?? null;

  async function onOpenRdp(conn: ConnRow) {
    if (!conn.host) {
      toast.warning(`Host address missing for ${conn.name}.`);
      return;
    }
    try {
      await winOpenRdp({ host: conn.host, username: conn.username });
      toast.success(`Opening Remote Desktop to ${conn.host}…`);
    } catch (e) {
      toast.error(String(e));
    }
  }

  async function onSetActive(name: string) {
    setActivatingConn(name);
    try {
      const res = await winSetActiveConnection(name);
      if (res && res.success === false) {
        toast.error(String(res.error ?? `Failed to activate ${name}`));
        return;
      }
      setConns((prev) => prev.map((c) => ({ ...c, active: c.name === name })));
      setSelected(name);
      toast.success(`Active: ${name}`);
      await loadConns();
    } catch (e) {
      toast.error(String(e));
    } finally {
      setActivatingConn(null);
    }
  }

  async function onDisconnect(name: string) {
    try {
      await winDisconnect(name);
      toast.info(`Disconnected ${name}`);
    } catch (e) {
      toast.error(String(e));
    }
  }

  async function onRemove(name: string) {
    const ok = await confirm({
      title: `Remove “${name}”?`,
      body: "Deletes saved WinRM credentials for this host from the hub.",
      confirmText: "Remove",
      danger: true,
    });
    if (!ok) return;
    try {
      await winRemoveConnection(name);
      toast.success(`Removed ${name}`);
      loadConns();
    } catch (e) {
      toast.error(String(e));
    }
  }

  async function runPs() {
    if (!script.trim()) return;
    const ok = await confirm({
      title: `Run PowerShell on ${selected || "active host"}?`,
      body: (
        <div className="flex flex-col gap-2">
          <span>This runs with full remote control and may MODIFY the Windows server:</span>
          <pre
            className="font-mono whitespace-pre-wrap rounded-[5px] border p-2.5 text-[11.5px]"
            style={{ background: "var(--bg-canvas)", borderColor: "var(--border-hairline)", color: "var(--text-primary)" }}
          >
            {script}
          </pre>
        </div>
      ),
      confirmText: "Run script",
      danger: true,
    });
    if (!ok) return;
    setPsBusy(true);
    setPsRes(null);
    try {
      setPsRes(await winRunPowershell(script, true, target, Number(psTimeout) || 60));
    } catch (e) {
      setPsRes({ success: false, error: String(e) });
    } finally {
      setPsBusy(false);
    }
  }

  async function runIis(fn: () => Promise<WinResult>) {
    setIisBusy(true);
    setIisRes(null);
    try {
      setIisRes(await fn());
    } catch (e) {
      setIisRes({ success: false, error: String(e) });
    } finally {
      setIisBusy(false);
    }
  }

  async function confirmSiteAction() {
    if (!site.trim()) return;
    const ok = await confirm({
      title: `${siteAction.toUpperCase()} IIS site “${site.trim()}”?`,
      body: `This modifies the remote IIS site on ${selected || "active host"}.`,
      confirmText: `Yes, ${siteAction}`,
      danger: true,
    });
    if (!ok) return;
    runIis(() => winRestartIisSite(site.trim(), siteAction, true, target));
  }

  async function confirmPoolAction() {
    if (!pool.trim()) return;
    const ok = await confirm({
      title: `${poolAction.toUpperCase()} app pool “${pool.trim()}”?`,
      body: `This modifies the remote IIS app pool on ${selected || "active host"}.`,
      confirmText: `Yes, ${poolAction}`,
      danger: true,
    });
    if (!ok) return;
    runIis(() =>
      poolAction === "recycle"
        ? winRecycleAppPool(pool.trim(), true, target)
        : winSetAppPool(pool.trim(), poolAction, true, target)
    );
  }

  async function confirmSvcAction() {
    if (!svc.trim()) return;
    const ok = await confirm({
      title: `${svcAction.toUpperCase()} Windows service “${svc.trim()}”?`,
      body: `This modifies the service on ${selected || "active host"}.`,
      confirmText: `Yes, ${svcAction}`,
      danger: true,
    });
    if (!ok) return;
    setSvcBusy(true);
    setSvcRes(null);
    try {
      setSvcRes(await winSetService(svc.trim(), svcAction, true, target));
    } catch (e) {
      setSvcRes({ success: false, error: String(e) });
    } finally {
      setSvcBusy(false);
    }
  }

  async function loadEvents() {
    setEvBusy(true);
    setEvRows([]);
    setEvErr(null);
    try {
      const res = await winEventLog({
        logName: logName.trim() || "Application",
        level: Number(level) > 0 ? Number(level) : undefined,
        count: Number(count) || 50,
        name: target,
      });
      if (res.success === false && res.error) {
        setEvErr(String(res.error));
        return;
      }
      const parsed = String(res.stdout ?? "")
        .trim()
        .split(/\r?\n/)
        .filter(Boolean)
        .map(splitEventLine);
      setEvRows(parsed);
    } catch (e) {
      setEvErr(String(e));
    } finally {
      setEvBusy(false);
    }
  }

  async function loadFile() {
    if (!logPath.trim()) return;
    setFileBusy(true);
    setFileRes(null);
    try {
      setFileRes(await winReadLog(logPath.trim(), Number(tailN) || 200, target));
    } catch (e) {
      setFileRes({ success: false, error: String(e) });
    } finally {
      setFileBusy(false);
    }
  }

  const tabs: [WinTab, string, React.ReactNode][] = [
    ["ps", "PowerShell", <Terminal size={12} />],
    ["iis", "System & IIS", <Globe size={12} />],
    ["services", "Services", <Cog size={12} />],
    ["events", "Event Viewer", <ScrollText size={12} />],
    ["file", "Log Tail", <FileText size={12} />],
  ];

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <EngineHeaderBar
        title="Windows Server"
        status={status}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
        meta={
          selected ? (
            <>
              <span style={{ color: "var(--border-strong)" }}>·</span>
              <span className="font-mono" style={{ color: "var(--text-primary)" }}>
                {selected}
              </span>
              <Tag tone="neutral">WinRM</Tag>
            </>
          ) : (
            <Tag tone="neutral">WinRM</Tag>
          )
        }
        extra={
          running && (
            <div className="flex items-center gap-1.5">
              {selectedHost?.host && (
                <Button
                  size="xs"
                  icon={<MonitorUp size={12} />}
                  title={`Open native Windows RDP (mstsc.exe) to ${selectedHost.host}`}
                  onClick={() => onOpenRdp(selectedHost)}
                >
                  RDP
                </Button>
              )}
              <Button size="xs" icon={<Plus size={12} />} onClick={() => setAddOpen(true)}>
                Add host
              </Button>
            </div>
          )
        }
      />

      {!running ? (
        <EmptyState
          icon={<Monitor size={28} />}
          title="Windows Server engine is stopped"
          description="Start the WinRM connector above to manage IIS, services, event logs, and confirmed PowerShell."
        />
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Hosts rail */}
          <aside
            className="flex w-[224px] shrink-0 flex-col border-r overflow-hidden"
            style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
          >
            <div className="flex items-center justify-between border-b px-3 py-2 shrink-0" style={{ borderColor: "var(--border-hairline)" }}>
              <SectionLabel>Hosts ({conns.length})</SectionLabel>
              <div className="flex gap-0.5">
                <Button variant="ghost" size="xs" icon={<RotateCw size={10} />} loading={loadingConns} onClick={loadConns} aria-label="Refresh hosts" />
                <Button variant="ghost" size="xs" icon={<Plus size={11} />} onClick={() => setAddOpen(true)} aria-label="Add host" />
              </div>
            </div>
            {connErr && (
              <div className="p-2">
                <InlineAlert tone="error" title={connErr} />
              </div>
            )}
            <div className="min-h-0 flex-1 overflow-y-auto p-2 flex flex-col gap-0.5">
              {conns.length === 0 ? (
                <div className="px-2 py-4 text-[11.5px]" style={{ color: "var(--text-muted)" }}>
                  No saved hosts yet.
                </div>
              ) : (
                conns.map((c) => {
                  const sel = selected === c.name;
                  const busyAct = activatingConn === c.name;
                  return (
                    <div
                      key={c.name}
                      onClick={() => setSelected(c.name)}
                      className="wb-ease group flex items-center gap-2 rounded-[5px] px-2 py-1.5 cursor-pointer hover:bg-[var(--bg-hover)]"
                      style={{ background: sel ? "var(--bg-active)" : undefined }}
                    >
                      <StatusDot state={c.active ? "running" : "stopped"} size={5} />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono truncate text-[11.5px] font-medium">{c.name}</span>
                          {c.active && (
                            <span
                              className="text-[9px] font-semibold uppercase tracking-[0.04em] shrink-0"
                              style={{ color: "var(--led-green)" }}
                            >
                              active
                            </span>
                          )}
                        </div>
                        <div className="truncate text-[10px]" style={{ color: "var(--text-muted)" }}>
                          {c.host ?? "—"} · {c.transport ?? "ntlm"}{c.use_https ? " tls" : ""}
                        </div>
                      </div>
                      <div
                        className={`wb-ease flex shrink-0 items-center gap-0.5 ${busyAct ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"}`}
                        onClick={(e) => e.stopPropagation()}
                      >
                        {c.host && (
                          <button
                            type="button"
                            title={`Open RDP to ${c.host}`}
                            onClick={() => onOpenRdp(c)}
                            className="p-0.5 rounded hover:bg-[var(--bg-active)] cursor-pointer"
                            style={{ color: "var(--led-blue)" }}
                          >
                            <MonitorUp size={11} />
                          </button>
                        )}
                        {!c.active && (
                          <button type="button" title="Set active" disabled={busyAct} onClick={() => onSetActive(c.name)} className="px-1.5 py-0.5 rounded text-[10px] font-medium hover:bg-[var(--led-green-soft)] cursor-pointer disabled:opacity-50" style={{ color: "var(--led-green)" }}>
                            {busyAct ? "…" : "use"}
                          </button>
                        )}
                        <button type="button" title="Disconnect" onClick={() => onDisconnect(c.name)} className="p-0.5 rounded hover:bg-[var(--bg-active)] cursor-pointer" style={{ color: "var(--text-secondary)" }}>
                          <Unplug size={10} />
                        </button>
                        <button type="button" title="Remove" onClick={() => onRemove(c.name)} className="p-0.5 rounded hover:bg-[var(--led-red-soft)] cursor-pointer" style={{ color: "var(--led-red)" }}>
                          <Trash2 size={10} />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </aside>

          {/* Right Workbench */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {/* Segmented tab bar */}
            <div
              className="flex h-[38px] shrink-0 items-center gap-1 overflow-x-auto border-b px-3"
              style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
            >
              {tabs.map(([id, label, icon]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setTab(id)}
                  className={cn("wb-ease inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-1 text-[12px] font-medium whitespace-nowrap cursor-pointer")}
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

            <div className="min-h-0 flex-1 overflow-auto p-4">
              {tab === "ps" && (
                <div className="flex flex-col gap-3 max-w-[920px]">
                  <InlineAlert
                    tone="warning"
                    title="State-changing — every script asks for confirmation before executing remotely."
                  />
                  <Textarea
                    mono
                    rows={5}
                    value={script}
                    onChange={(e) => setScript(e.target.value)}
                    onKeyDown={(e) => {
                      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                        e.preventDefault();
                        runPs();
                      }
                    }}
                    placeholder="Get-Service | Select-Object -First 10 Name, Status"
                  />
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2 text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
                      <span>Timeout</span>
                      <Input
                        mono
                        type="number"
                        value={psTimeout}
                        onChange={(e) => setPsTimeout(e.target.value)}
                        className="w-[70px]"
                      />
                      <span>s</span>
                      <Kbd>Ctrl ↵</Kbd>
                    </div>
                    <Button
                      variant="danger-solid"
                      icon={<Play size={11} />}
                      loading={psBusy}
                      disabled={!script.trim()}
                      onClick={runPs}
                    >
                      Review & Run
                    </Button>
                  </div>
                  <OutputPane result={psRes} />
                </div>
              )}

              {tab === "iis" && (
                <div className="flex flex-col gap-5 max-w-[920px]">
                  <div className="flex flex-wrap items-center gap-2 pb-4 border-b" style={{ borderColor: "var(--border-hairline)" }}>
                    <Button icon={<Cpu size={12} />} loading={iisBusy} onClick={() => runIis(() => winSystemInfo(target))}>
                      System info
                    </Button>
                    <Button icon={<Globe size={12} />} loading={iisBusy} onClick={() => runIis(() => winIisSites(target))}>
                      List sites & app pools
                    </Button>
                  </div>

                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="flex flex-col gap-2">
                      <SectionLabel>IIS Site</SectionLabel>
                      <Input mono value={site} onChange={(e) => setSite(e.target.value)} placeholder="Default Web Site" />
                      <div className="flex flex-wrap items-center gap-2">
                        <Button size="xs" disabled={!site.trim()} loading={iisBusy} onClick={() => runIis(() => winIisSiteStatus(site.trim(), target))}>
                          Status
                        </Button>
                        <Select value={siteAction} onChange={(e) => setSiteAction(e.target.value)} className="w-[96px]">
                          <option value="start">start</option>
                          <option value="stop">stop</option>
                          <option value="restart">restart</option>
                        </Select>
                        <Button size="xs" variant="danger" icon={<AlertTriangle size={11} />} disabled={!site.trim()} onClick={confirmSiteAction}>
                          Apply
                        </Button>
                      </div>
                    </div>

                    <div className="flex flex-col gap-2">
                      <SectionLabel>App Pool</SectionLabel>
                      <Input mono value={pool} onChange={(e) => setPool(e.target.value)} placeholder="DefaultAppPool" />
                      <div className="flex flex-wrap items-center gap-2">
                        <Select value={poolAction} onChange={(e) => setPoolAction(e.target.value)} className="w-[96px]">
                          <option value="start">start</option>
                          <option value="stop">stop</option>
                          <option value="recycle">recycle</option>
                        </Select>
                        <Button size="xs" variant="danger" icon={<AlertTriangle size={11} />} disabled={!pool.trim()} onClick={confirmPoolAction}>
                          Apply
                        </Button>
                      </div>
                    </div>
                  </div>

                  <OutputPane result={iisRes} />
                </div>
              )}

              {tab === "services" && (
                <div className="flex flex-col gap-4 max-w-[780px]">
                  <div className="flex flex-wrap items-end gap-2">
                    <Field label="Service name (optional for status)" className="flex-1 min-w-[200px]">
                      <Input mono value={svc} onChange={(e) => setSvc(e.target.value)} placeholder="W3SVC" />
                    </Field>
                    <Button
                      loading={svcBusy}
                      onClick={async () => {
                        setSvcBusy(true);
                        setSvcRes(null);
                        try {
                          setSvcRes(await winServiceStatus(svc.trim() || undefined, target));
                        } catch (e) {
                          setSvcRes({ success: false, error: String(e) });
                        } finally {
                          setSvcBusy(false);
                        }
                      }}
                    >
                      Status
                    </Button>
                    <Select value={svcAction} onChange={(e) => setSvcAction(e.target.value)} className="w-[96px]">
                      <option value="start">start</option>
                      <option value="stop">stop</option>
                      <option value="restart">restart</option>
                    </Select>
                    <Button variant="danger" icon={<AlertTriangle size={11} />} disabled={!svc.trim()} onClick={confirmSvcAction}>
                      Apply
                    </Button>
                  </div>
                  <OutputPane result={svcRes} />
                </div>
              )}

              {tab === "events" && (
                <div className="flex flex-col gap-3 h-full">
                  <div className="flex flex-wrap items-end gap-2">
                    <Field label="Log name">
                      <Input mono value={logName} onChange={(e) => setLogName(e.target.value)} className="w-[150px]" />
                    </Field>
                    <Field label="Level">
                      <Select value={level} onChange={(e) => setLevel(e.target.value)} className="w-[130px]">
                        <option value="0">All levels</option>
                        <option value="1">Critical</option>
                        <option value="2">Error</option>
                        <option value="3">Warning</option>
                        <option value="4">Information</option>
                      </Select>
                    </Field>
                    <Field label="Count">
                      <Input mono type="number" value={count} onChange={(e) => setCount(e.target.value)} className="w-[78px]" />
                    </Field>
                    <Button variant="primary" loading={evBusy} onClick={loadEvents}>
                      Read events
                    </Button>
                  </div>
                  {evErr && <InlineAlert tone="error" title={evErr} />}
                  {evRows.length > 0 && (
                    <div className="overflow-auto rounded-[5px] border" style={{ borderColor: "var(--border-hairline)" }}>
                      <table className="w-full border-collapse text-left font-mono text-[11px]">
                        <thead className="sticky top-0 border-b" style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}>
                          <tr>
                            {["Time", "Level", "ID", "Provider", "Message"].map((h) => (
                              <th key={h} className="px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-[0.05em]" style={{ color: "var(--text-muted)" }}>
                                {h}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {evRows.map((r, i) => (
                            <tr key={i} className="border-b hover:bg-[var(--bg-hover)]" style={{ borderColor: "var(--border-hairline)" }}>
                              <td className="whitespace-nowrap px-2.5 py-1.5 tabular-nums" style={{ color: "var(--text-muted)" }}>{r[0] ?? "—"}</td>
                              <td className="whitespace-nowrap px-2.5 py-1.5">
                                <Tag tone={/err|crit/i.test(r[1] ?? "") ? "red" : /warn/i.test(r[1] ?? "") ? "amber" : "neutral"}>
                                  {r[1] ?? "—"}
                                </Tag>
                              </td>
                              <td className="whitespace-nowrap px-2.5 py-1.5 tabular-nums">{r[2] ?? "—"}</td>
                              <td className="whitespace-nowrap px-2.5 py-1.5" style={{ color: "var(--text-secondary)" }}>{r[3] ?? "—"}</td>
                              <td className="px-2.5 py-1.5 break-words">{r[4] ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {tab === "file" && (
                <div className="flex flex-col gap-3 max-w-[920px]">
                  <div className="flex flex-wrap items-end gap-2">
                    <Field label="Remote log file path" className="flex-1 min-w-[240px]">
                      <Input mono value={logPath} onChange={(e) => setLogPath(e.target.value)} placeholder="C:\logs\app.log" />
                    </Field>
                    <Field label="Tail lines">
                      <Input mono type="number" value={tailN} onChange={(e) => setTailN(e.target.value)} className="w-[88px]" />
                    </Field>
                    <Button variant="primary" loading={fileBusy} disabled={!logPath.trim()} onClick={loadFile}>
                      Read tail
                    </Button>
                  </div>
                  <OutputPane result={fileRes} />
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <SaveWinHostModal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        onSaved={(name) => {
          setAddOpen(false);
          setSelected(name);
          loadConns();
        }}
      />
    </div>
  );
}

function SaveWinHostModal({
  open,
  onClose,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: (name: string) => void;
}) {
  const { toast } = useOverlay();
  const [name, setName] = useState("");
  const [host, setHost] = useState("");
  const [port, setPort] = useState("5985");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [transport, setTransport] = useState("ntlm");
  const [useHttps, setUseHttps] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !host.trim() || !username.trim()) {
      setErr("Fill in name, host, and username.");
      return;
    }
    setSaving(true);
    setErr(null);
    try {
      const res = await winSaveConnection({
        name: name.trim(),
        host: host.trim(),
        username: username.trim(),
        password,
        port: Number(port) || 5985,
        transport,
        useHttps,
        setActive: true,
        testNow: true,
      });
      toast.success(String(res?.message ?? `Saved ${name.trim()}`));
      setPassword("");
      onSaved(name.trim());
    } catch (error) {
      setErr(String(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add Windows Host (WinRM)"
      width={460}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={handleSubmit}>
            Save & test
          </Button>
        </>
      }
    >
      <form onSubmit={handleSubmit} className="flex flex-col gap-3">
        {err && <InlineAlert tone="error" title={err} />}
        <div className="grid grid-cols-3 gap-3">
          <Field label="Name" htmlFor="win-name" className="col-span-2">
            <Input id="win-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="win-prod" mono />
          </Field>
          <Field label="Port" htmlFor="win-port">
            <Input id="win-port" type="number" value={port} onChange={(e) => setPort(e.target.value)} mono />
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Host / IP" htmlFor="win-host">
            <Input id="win-host" value={host} onChange={(e) => setHost(e.target.value)} placeholder="10.0.2.15" mono />
          </Field>
          <Field label="Transport" htmlFor="win-transport">
            <Select id="win-transport" value={transport} onChange={(e) => setTransport(e.target.value)} className="w-full">
              <option value="ntlm">ntlm</option>
              <option value="basic">basic</option>
              <option value="kerberos">kerberos</option>
              <option value="credssp">credssp</option>
            </Select>
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Username" htmlFor="win-user">
            <Input id="win-user" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Administrator" mono />
          </Field>
          <Field label="Password" htmlFor="win-pass">
            <Input id="win-pass" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
          </Field>
        </div>
        <label className="inline-flex items-center gap-2 text-[12px] cursor-pointer">
          <input type="checkbox" checked={useHttps} onChange={(e) => setUseHttps(e.target.checked)} />
          Use HTTPS (TLS)
        </label>
      </form>
    </Modal>
  );
}
