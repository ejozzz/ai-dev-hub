import { useCallback, useEffect, useRef, useState } from "react";
import {
  Plus,
  Play,
  RotateCw,
  Trash2,
  Database,
  Table2,
  ChevronRight,
  ChevronDown,
  Copy,
  Check,
  Layers,
  Wand2,
  Search,
} from "lucide-react";
import { SqlEditor, formatJsonQuery, formatOracleSql, type SqlColumnRef } from "./SqlEditor";
import {
  MongoVisualBuilder,
  buildMongoQueryFromVisual,
  createInitialMongoVisualState,
  type MongoVisualState,
} from "./MongoVisualBuilder";
import {
  EngineStatus,
  QueryResult,
  dbDescribeTable,
  dbListConnections,
  dbListSchemas,
  dbListTables,
  dbRemoveConnection,
  dbRunQuery,
  dbSaveConnection,
  dbSetActiveConnection,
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
  Spinner,
  StatusDot,
  Tag,
} from "./ui/primitives";
import { Modal, useOverlay } from "./ui/Overlay";

interface ConnRow {
  name: string;
  db_type?: "oracle" | "mongodb";
  host?: string;
  port?: number;
  service_name?: string;
  username?: string;
  masked_uri?: string;
  active?: boolean;
  [key: string]: unknown;
}

const DEFAULT_ORACLE_QUERY = "SELECT * FROM ";
const DEFAULT_MONGO_QUERY = JSON.stringify(
  { collection: "", operation: "find", filter: {}, limit: 100 },
  null,
  2
);

function formatCellValue(v: unknown): string {
  if (v == null) return "";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function toConnRows(result: Record<string, unknown>): ConnRow[] {
  const activeName = result?.active_name != null ? String(result.active_name) : null;
  const raw = (result?.connections ?? []) as unknown;
  if (!Array.isArray(raw)) return [];
  return raw.map((item, i) => {
    const obj = (item ?? {}) as Record<string, unknown>;
    const name = String(obj.name ?? `conn-${i}`);
    const dbType = String(obj.db_type ?? "oracle").toLowerCase() === "mongodb" ? "mongodb" : "oracle";
    return {
      ...obj,
      name,
      db_type: dbType,
      host: obj.host != null ? String(obj.host) : undefined,
      port: typeof obj.port === "number" ? obj.port : undefined,
      service_name: obj.service_name != null ? String(obj.service_name) : undefined,
      username: obj.username != null ? String(obj.username) : undefined,
      masked_uri: obj.masked_uri != null ? String(obj.masked_uri) : undefined,
      active: activeName != null ? name === activeName : Boolean(obj.is_active ?? obj.active),
    };
  });
}

interface TableEntry {
  owner: string;
  name: string;
}

function extractSchemas(res: QueryResult): string[] {
  if (!res || res.success === false) return [];
  const rows = res.rows ?? [];
  return Array.from(
    new Set(rows.map((r) => String(r[0] ?? "").trim()).filter(Boolean))
  );
}

function extractTables(res: QueryResult): TableEntry[] {
  if (!res || res.success === false) return [];
  const cols = (res.columns ?? []).map((c) => c.toUpperCase());
  const ownerIdx = cols.indexOf("OWNER") >= 0 ? cols.indexOf("OWNER") : cols.indexOf("DATABASE");
  const nameIdx =
    cols.indexOf("TABLE_NAME") >= 0 ? cols.indexOf("TABLE_NAME") : cols.indexOf("COLLECTION");
  const rows = res.rows ?? [];
  return rows
    .map((r) => {
      if (nameIdx >= 0) {
        return {
          owner: ownerIdx >= 0 ? String(r[ownerIdx] ?? "").trim() : "",
          name: String(r[nameIdx] ?? "").trim(),
        };
      }
      if (r.length >= 2) {
        return { owner: String(r[0] ?? "").trim(), name: String(r[1] ?? "").trim() };
      }
      return { owner: "", name: String(r[0] ?? "").trim() };
    })
    .filter((t) => Boolean(t.name));
}

/**
 * TablePlus-style 3-pane Database Workbench:
 * Left rail: saved connections + collapsible schema/table explorer
 * Top right: monospace SQL editor + run toolbar
 * Bottom right: full-bleed sticky-header spreadsheet grid + Copy CSV/JSON
 */
export function DbScreen({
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

  const [connections, setConnections] = useState<ConnRow[]>([]);
  const [selectedConn, setSelectedConn] = useState<string>("");
  const [connLoading, setConnLoading] = useState(false);
  const [connError, setConnError] = useState<string | null>(null);
  const [activatingConn, setActivatingConn] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);

  // Explorer state
  const [schemas, setSchemas] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string>("");
  const [tableFilter, setTableFilter] = useState<string>("");
  const [tables, setTables] = useState<TableEntry[]>([]);
  const [columnsByTable, setColumnsByTable] = useState<Record<string, SqlColumnRef[]>>({});
  const [tablesOpen, setTablesOpen] = useState(true);
  const [explorerLoading, setExplorerLoading] = useState(false);

  // Query state
  const [sql, setSql] = useState(DEFAULT_ORACLE_QUERY);
  const [mongoMode, setMongoMode] = useState<"visual" | "json">("visual");
  const [mongoVisual, setMongoVisual] = useState<MongoVisualState>(() =>
    createInitialMongoVisualState()
  );
  const [limit, setLimit] = useState<number>(100);
  const [result, setResult] = useState<QueryResult | null>(null);
  const [resultTitle, setResultTitle] = useState<string>("");
  const [runningQuery, setRunningQuery] = useState(false);
  const [copiedMode, setCopiedMode] = useState<"csv" | "json" | null>(null);

  const activeConn = connections.find((c) => c.name === selectedConn);
  const isMongo = activeConn?.db_type === "mongodb";
  const mongoActiveFields = mongoVisual.collection
    ? columnsByTable[mongoVisual.collection.toUpperCase()] ?? []
    : [];

  const loadConnections = useCallback(async () => {
    if (!running) return;
    setConnLoading(true);
    setConnError(null);
    try {
      const res = await dbListConnections();
      const rows = toConnRows(res);
      setConnections(rows);
      setSelectedConn((prev) => {
        if (prev && rows.some((r) => r.name === prev)) return prev;
        return rows.find((r) => r.active)?.name ?? rows[0]?.name ?? "";
      });
    } catch (e) {
      setConnError(String(e));
    } finally {
      setConnLoading(false);
    }
  }, [running]);

  const loadExplorer = useCallback(
    async (connName?: string, owner?: string) => {
      if (!running) return;
      setExplorerLoading(true);
      try {
        const [tblRes, schRes] = await Promise.all([
          dbListTables(connName || undefined, owner?.trim() || undefined),
          dbListSchemas(connName || undefined).catch(() => ({ success: false } as QueryResult)),
        ]);
        setTables(extractTables(tblRes));
        setSchemas(extractSchemas(schRes));
      } catch {
        setTables([]);
      } finally {
        setExplorerLoading(false);
      }
    },
    [running]
  );

  // Default filter when selected connection changes (Oracle -> UPPER username, MongoDB -> default database).
  // Also swap query editor template when switching engine types.
  const prevConnRef = useRef<string>("");
  const prevDbTypeRef = useRef<"oracle" | "mongodb" | null>(null);
  useEffect(() => {
    if (!selectedConn || prevConnRef.current === selectedConn) return;
    const conn = connections.find((c) => c.name === selectedConn);
    if (!conn) return;
    prevConnRef.current = selectedConn;
    const nextType: "oracle" | "mongodb" = conn.db_type === "mongodb" ? "mongodb" : "oracle";
    setOwnerFilter(
      nextType === "mongodb"
        ? conn.service_name ?? ""
        : conn.username
        ? conn.username.toUpperCase()
        : ""
    );
    if (prevDbTypeRef.current !== nextType) {
      setSql((cur) => {
        const trimmed = cur.trim();
        if (
          !trimmed ||
          trimmed === DEFAULT_ORACLE_QUERY.trim() ||
          trimmed === DEFAULT_MONGO_QUERY.trim() ||
          prevDbTypeRef.current !== null
        ) {
          return nextType === "mongodb" ? DEFAULT_MONGO_QUERY : DEFAULT_ORACLE_QUERY;
        }
        return cur;
      });
      prevDbTypeRef.current = nextType;
    }
    setColumnsByTable({});
    setMongoVisual(createInitialMongoVisualState());
    fetchingColsRef.current.clear();
  }, [selectedConn, connections]);

  useEffect(() => {
    if (running) loadConnections();
  }, [running, loadConnections]);

  useEffect(() => {
    if (running && selectedConn) loadExplorer(selectedConn, ownerFilter);
  }, [running, selectedConn, ownerFilter, loadExplorer]);

  async function runSql(overrideSql?: string) {
    const q = (overrideSql ?? sql).trim();
    if (!q) {
      toast.warning(
        isMongo
          ? "Enter a MongoDB JSON query (find, aggregate, count, or distinct)."
          : "Enter a SELECT or WITH query."
      );
      return;
    }
    setRunningQuery(true);
    setResult(null);
    setResultTitle("Query result");
    try {
      const res = await dbRunQuery(q, selectedConn || undefined, limit);
      setResult(res);
      if (res.success === false) toast.error(String(res.error ?? "Query failed"));
    } catch (e) {
      setResult({ success: false, error: String(e) });
      toast.error("Query failed");
    } finally {
      setRunningQuery(false);
    }
  }

  async function inspectTable(t: TableEntry) {
    const targetOwner = t.owner || ownerFilter.trim() || undefined;
    if (isMongo) {
      setMongoVisual((prev) => ({ ...prev, collection: t.name }));
    }
    setRunningQuery(true);
    setResult(null);
    setResultTitle(`Schema · ${targetOwner ? `${targetOwner}.${t.name}` : t.name}`);
    try {
      const res = await dbDescribeTable(t.name, selectedConn || undefined, targetOwner);
      setResult(res);
      cacheColumnsFromDescribe(t.name, res);
    } catch (e) {
      setResult({ success: false, error: String(e) });
    } finally {
      setRunningQuery(false);
    }
  }

  function cacheColumnsFromDescribe(tableName: string, res: QueryResult) {
    if (!res || res.success === false || !res.columns || !res.rows) return;
    const cols = res.columns.map((c) => c.toUpperCase());
    const nameIdx =
      cols.indexOf("COLUMN_NAME") >= 0 ? cols.indexOf("COLUMN_NAME") : cols.indexOf("FIELD_NAME");
    const typeIdx = cols.indexOf("DATA_TYPE");
    if (nameIdx < 0) return;
    const parsed: SqlColumnRef[] = res.rows
      .map((r) => ({
        name: String(r[nameIdx] ?? "").trim(),
        type: typeIdx >= 0 ? String(r[typeIdx] ?? "").trim() : "",
        table: tableName.toUpperCase(),
      }))
      .filter((c) => Boolean(c.name));
    if (parsed.length > 0) {
      setColumnsByTable((prev) => ({ ...prev, [tableName.toUpperCase()]: parsed }));
    }
  }

  const fetchingColsRef = useRef<Set<string>>(new Set());
  const requestTableColumns = useCallback(
    (tableName: string) => {
      const key = `${selectedConn}:${tableName.toUpperCase()}`;
      if (!running || !selectedConn || fetchingColsRef.current.has(key)) return;
      fetchingColsRef.current.add(key);
      const match = tables.find((t) => t.name.toUpperCase() === tableName.toUpperCase());
      const owner = match?.owner || ownerFilter.trim() || undefined;
      dbDescribeTable(tableName, selectedConn, owner)
        .then((res) => cacheColumnsFromDescribe(tableName, res))
        .catch(() => {});
    },
    [running, selectedConn, tables, ownerFilter]
  );

  // Auto-select first MongoDB collection and load its inferred fields for the visual builder
  useEffect(() => {
    if (!isMongo || tables.length === 0) return;
    const exists =
      mongoVisual.collection &&
      tables.some((t) => t.name === mongoVisual.collection);
    const target = exists ? mongoVisual.collection : tables[0].name;
    if (!exists) {
      setMongoVisual((prev) => ({ ...prev, collection: target }));
    }
    if (!columnsByTable[target.toUpperCase()]) {
      requestTableColumns(target);
    }
  }, [isMongo, tables, mongoVisual.collection, columnsByTable, requestTableColumns]);

  function runVisualMongo(overrideState?: MongoVisualState) {
    const st = overrideState ?? mongoVisual;
    const fields = st.collection ? columnsByTable[st.collection.toUpperCase()] ?? [] : [];
    const built = buildMongoQueryFromVisual(st, {
      database: ownerFilter.trim() || undefined,
      limit,
      fields,
    });
    if (built.error) {
      toast.warning(built.error);
      return;
    }
    setSql(built.json);
    runSql(built.json);
  }

  function handleFormatSql() {
    if (!sql.trim()) return;
    try {
      setSql(isMongo ? formatJsonQuery(sql) : formatOracleSql(sql));
      toast.success(isMongo ? "Formatted JSON" : "Formatted SQL");
    } catch (e) {
      toast.error(`Format error: ${String(e)}`);
    }
  }

  function previewTable(t: TableEntry) {
    const targetOwner = t.owner || ownerFilter.trim();
    if (isMongo) {
      const nextVisual = createInitialMongoVisualState(t.name);
      setMongoVisual(nextVisual);
      requestTableColumns(t.name);
      const payload: Record<string, unknown> = {
        collection: t.name,
        operation: "find",
        filter: {},
        limit,
      };
      if (targetOwner) payload.database = targetOwner;
      const q = JSON.stringify(payload, null, 2);
      setSql(q);
      runSql(q);
      return;
    }
    const qualified = targetOwner ? `${targetOwner}.${t.name}` : t.name;
    const q = `SELECT * FROM ${qualified} FETCH FIRST ${limit} ROWS ONLY`;
    setSql(q);
    runSql(q);
  }

  async function onSetActive(name: string) {
    setActivatingConn(name);
    try {
      const res = await dbSetActiveConnection(name);
      if (res && res.success === false) {
        toast.error(String(res.error ?? `Failed to activate ${name}`));
        return;
      }
      setConnections((prev) =>
        prev.map((c) => ({ ...c, active: c.name === name }))
      );
      setSelectedConn(name);
      toast.success(`Active connection: ${name}`);
      await loadConnections();
    } catch (e) {
      toast.error(String(e));
    } finally {
      setActivatingConn(null);
    }
  }

  async function onRemoveConn(name: string) {
    const ok = await confirm({
      title: `Remove “${name}”?`,
      body: "Deletes the saved read-only database connection credentials from the hub.",
      confirmText: "Remove",
      danger: true,
    });
    if (!ok) return;
    try {
      await dbRemoveConnection(name);
      toast.success(`Removed ${name}`);
      loadConnections();
    } catch (e) {
      toast.error(String(e));
    }
  }

  function copyResult(mode: "csv" | "json") {
    if (!result || !result.columns || !result.rows) return;
    let text = "";
    if (mode === "json") {
      const objs = result.rows.map((r) => {
        const o: Record<string, unknown> = {};
        result.columns!.forEach((c, i) => {
          o[c] = r[i];
        });
        return o;
      });
      text = JSON.stringify(objs, null, 2);
    } else {
      const esc = (v: unknown) => {
        const s = formatCellValue(v);
        return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
      };
      text = [
        result.columns.map(esc).join(","),
        ...result.rows.map((r) => r.map(esc).join(",")),
      ].join("\n");
    }
    navigator.clipboard
      .writeText(text)
      .then(() => {
        setCopiedMode(mode);
        toast.success(`Copied as ${mode.toUpperCase()}`);
        window.setTimeout(() => setCopiedMode(null), 1500);
      })
      .catch(() => toast.error("Copy failed"));
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <EngineHeaderBar
        title="Database"
        status={status}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
        meta={
          selectedConn ? (
            <>
              <span style={{ color: "var(--border-strong)" }}>·</span>
              <span className="font-mono" style={{ color: "var(--text-primary)" }}>
                {selectedConn}
              </span>
              <Tag tone="neutral">{isMongo ? "MongoDB · read-only" : "Oracle · read-only"}</Tag>
            </>
          ) : (
            <Tag tone="neutral">Oracle & MongoDB · read-only</Tag>
          )
        }
        extra={
          running && (
            <Button size="xs" icon={<Plus size={12} />} onClick={() => setAddOpen(true)}>
              New connection
            </Button>
          )
        }
      />

      {!running ? (
        <EmptyState
          icon={<Database size={28} />}
          title="Database engine is stopped"
          description="Start the read-only database connector above to browse Oracle schemas / MongoDB databases and run read-only queries."
        />
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left Rail: Connections + Schema/Table Explorer */}
          <aside
            className="flex w-[224px] shrink-0 flex-col border-r overflow-hidden"
            style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
          >
            {/* Connections */}
            <div className="border-b px-3 py-2 shrink-0" style={{ borderColor: "var(--border-hairline)" }}>
              <div className="mb-1.5 flex items-center justify-between">
                <SectionLabel>Connections</SectionLabel>
                <div className="flex items-center gap-0.5">
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<RotateCw size={10} />}
                    loading={connLoading}
                    aria-label="Refresh connections"
                    onClick={loadConnections}
                  />
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<Plus size={11} />}
                    aria-label="Add connection"
                    onClick={() => setAddOpen(true)}
                  />
                </div>
              </div>

              {connError && <InlineAlert tone="error" title={connError} className="mb-2" />}

              {connections.length === 0 ? (
                <div className="py-2 text-[11.5px]" style={{ color: "var(--text-muted)" }}>
                  No saved connections yet.
                </div>
              ) : (
                <div className="flex flex-col gap-0.5 max-h-[176px] overflow-y-auto">
                  {connections.map((c) => {
                    const sel = selectedConn === c.name;
                    const busyAct = activatingConn === c.name;
                    return (
                      <div
                        key={c.name}
                        onClick={() => setSelectedConn(c.name)}
                        className="wb-ease group flex items-center gap-2 rounded-[5px] px-2 py-1.5 cursor-pointer hover:bg-[var(--bg-hover)]"
                        style={{ background: sel ? "var(--bg-active)" : undefined }}
                      >
                        <StatusDot state={c.active ? "running" : "stopped"} size={5} />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono truncate text-[11.5px] font-medium">
                              {c.name}
                            </span>
                            <span
                              className="font-mono text-[8.5px] font-semibold uppercase tracking-[0.04em] shrink-0 rounded px-1 py-px"
                              style={{
                                background: "var(--bg-subtle)",
                                color: c.db_type === "mongodb" ? "var(--led-green)" : "var(--text-muted)",
                              }}
                            >
                              {c.db_type === "mongodb" ? "MONGO" : "ORA"}
                            </span>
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
                            {c.host ? `${c.host}:${c.port ?? (c.db_type === "mongodb" ? 27017 : 1521)}` : c.masked_uri ?? "—"}
                          </div>
                        </div>
                        <div
                          className={`wb-ease flex shrink-0 items-center gap-0.5 ${busyAct ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"}`}
                          onClick={(e) => e.stopPropagation()}
                        >
                          {!c.active && (
                            <button
                              type="button"
                              title="Set active"
                              disabled={busyAct}
                              onClick={() => onSetActive(c.name)}
                              className="px-1.5 py-0.5 rounded text-[10px] font-medium hover:bg-[var(--led-green-soft)] cursor-pointer disabled:opacity-50"
                              style={{ color: "var(--led-green)" }}
                            >
                              {busyAct ? "…" : "use"}
                            </button>
                          )}
                          <button
                            type="button"
                            title="Remove connection"
                            onClick={() => onRemoveConn(c.name)}
                            className="p-1 rounded hover:bg-[var(--led-red-soft)] cursor-pointer"
                            style={{ color: "var(--led-red)" }}
                          >
                            <Trash2 size={10} />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Schema filter + Tables tree */}
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden px-3 py-2">
              <div className="mb-1.5 flex items-center justify-between shrink-0">
                <button
                  type="button"
                  onClick={() => setTablesOpen((v) => !v)}
                  className="inline-flex items-center gap-1 cursor-pointer"
                >
                  {tablesOpen ? <ChevronDown size={11} style={{ color: "var(--text-muted)" }} /> : <ChevronRight size={11} style={{ color: "var(--text-muted)" }} />}
                  <SectionLabel>
                    {isMongo ? "Collections" : "Tables"} ({tables.length})
                  </SectionLabel>
                </button>
                {explorerLoading && <Spinner size={10} />}
              </div>

              {schemas.length > 0 && (
                <Select
                  aria-label={isMongo ? "Filter database" : "Filter schema owner"}
                  value={ownerFilter}
                  onChange={(e) => setOwnerFilter(e.target.value)}
                  className="mb-2 w-full shrink-0"
                  mono
                >
                  <option value="">{isMongo ? "All databases" : "All schemas"}</option>
                  {schemas.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </Select>
              )}

              {tablesOpen && (
                <>
                  <Input
                    aria-label={isMongo ? "Filter collections" : "Filter tables"}
                    prefixIcon={<Search size={11} />}
                    placeholder={isMongo ? "Filter collections…" : "Filter tables…"}
                    value={tableFilter}
                    onChange={(e) => setTableFilter(e.target.value)}
                    className="mb-1.5 w-full shrink-0"
                    mono
                  />
                  <div className="min-h-0 flex-1 overflow-y-auto flex flex-col gap-0.5">
                    {tables.filter((t) => !tableFilter.trim() || t.name.toLowerCase().includes(tableFilter.trim().toLowerCase())).length === 0 ? (
                      <div className="py-2 text-[11px]" style={{ color: "var(--text-muted)" }}>
                        {selectedConn
                          ? isMongo
                            ? "No matching collections."
                            : "No matching tables."
                          : "Select a connection."}
                      </div>
                    ) : (
                      tables
                        .filter(
                          (t) =>
                            !tableFilter.trim() ||
                            t.name.toLowerCase().includes(tableFilter.trim().toLowerCase())
                        )
                        .map((t) => {
                          const key = t.owner ? `${t.owner}.${t.name}` : t.name;
                          return (
                            <div
                              key={key}
                              className="group flex items-center gap-1.5 rounded-[4px] px-1.5 py-1 text-[11.5px] cursor-pointer hover:bg-[var(--bg-hover)]"
                              onClick={() => inspectTable(t)}
                              title={`${key}\nClick to describe · ▶ to preview rows`}
                            >
                              <Table2 size={11} className="shrink-0" style={{ color: "var(--text-muted)" }} />
                              <div className="min-w-0 flex-1 truncate font-mono">
                                {!ownerFilter && t.owner && (
                                  <span style={{ color: "var(--text-muted)" }}>{t.owner}.</span>
                                )}
                                <span>{t.name}</span>
                              </div>
                              <button
                                type="button"
                                title={`SELECT * FROM ${key}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  previewTable(t);
                                }}
                                className="hidden group-hover:inline-flex p-0.5 rounded hover:bg-[var(--bg-active)] cursor-pointer"
                                style={{ color: "var(--text-secondary)" }}
                              >
                                <Play size={9} />
                              </button>
                            </div>
                          );
                        })
                    )}
                  </div>
                </>
              )}
            </div>
          </aside>

          {/* Right Split Pane: SQL Editor (top) + Results Data Grid (bottom) */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {/* Top: Visual MongoDB Builder or SQL/JSON Editor */}
            <div className="flex h-[38%] min-h-[180px] shrink-0 flex-col border-b" style={{ borderColor: "var(--border-hairline)" }}>
              {isMongo && mongoMode === "visual" ? (
                <MongoVisualBuilder
                  state={mongoVisual}
                  onChange={setMongoVisual}
                  collections={tables}
                  fields={mongoActiveFields}
                  database={ownerFilter.trim() || undefined}
                  limit={limit}
                  onSelectCollection={(name) => requestTableColumns(name)}
                  onRun={runVisualMongo}
                  onOpenRawJson={(generatedJson) => {
                    setSql(generatedJson);
                    setMongoMode("json");
                  }}
                />
              ) : (
                <SqlEditor
                  value={sql}
                  onChange={setSql}
                  onRun={(snippet) => runSql(snippet)}
                  onFormat={handleFormatSql}
                  tables={tables}
                  columnsByTable={columnsByTable}
                  onRequestTableColumns={isMongo ? undefined : requestTableColumns}
                  mode={isMongo ? "json" : "sql"}
                />
              )}

              {/* Compact query toolbar */}
              <div
                className="flex h-[38px] shrink-0 items-center justify-between gap-3 border-t px-3"
                style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
              >
                <div className="flex items-center gap-2">
                  <Button
                    variant="primary"
                    size="xs"
                    icon={<Play size={11} />}
                    loading={runningQuery}
                    onClick={() =>
                      isMongo && mongoMode === "visual" ? runVisualMongo() : runSql()
                    }
                  >
                    Run
                  </Button>
                  {isMongo ? (
                    <div
                      className="inline-flex items-center rounded-[5px] border p-0.5"
                      style={{ borderColor: "var(--border-hairline)", background: "var(--bg-canvas)" }}
                    >
                      <button
                        type="button"
                        onClick={() => setMongoMode("visual")}
                        className="rounded-[3px] px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                        style={{
                          background: mongoMode === "visual" ? "var(--bg-active)" : "transparent",
                          color: mongoMode === "visual" ? "var(--text-primary)" : "var(--text-muted)",
                        }}
                      >
                        Visual
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          if (mongoMode === "visual") {
                            const built = buildMongoQueryFromVisual(mongoVisual, {
                              database: ownerFilter.trim() || undefined,
                              limit,
                              fields: mongoActiveFields,
                            });
                            setSql(built.json);
                          }
                          setMongoMode("json");
                        }}
                        className="rounded-[3px] px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                        style={{
                          background: mongoMode === "json" ? "var(--bg-active)" : "transparent",
                          color: mongoMode === "json" ? "var(--text-primary)" : "var(--text-muted)",
                        }}
                      >
                        JSON
                      </button>
                    </div>
                  ) : (
                    <Kbd>Ctrl ↵</Kbd>
                  )}
                  {(!isMongo || mongoMode === "json") && (
                    <Button
                      variant="default"
                      size="xs"
                      icon={<Wand2 size={11} />}
                      disabled={!sql.trim()}
                      onClick={handleFormatSql}
                      title={isMongo ? "Format JSON (Shift+Alt+F)" : "Format Oracle SQL (Shift+Alt+F)"}
                    >
                      Format
                    </Button>
                  )}
                  {!isMongo && (
                    <div className="hidden lg:flex items-center gap-1 text-[10.5px]" style={{ color: "var(--text-muted)" }}>
                      <Kbd>Ctrl Space</Kbd>
                      <span>suggest</span>
                    </div>
                  )}
                  <div className="ml-1 flex items-center gap-1.5 text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
                    <span>Limit</span>
                    <Select
                      aria-label="Row limit"
                      value={limit}
                      onChange={(e) => setLimit(Number(e.target.value))}
                      className="w-[74px]"
                      mono
                    >
                      {[50, 100, 250, 500, 1000].map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </Select>
                  </div>
                </div>

                <div className="flex items-center gap-3 font-mono tabular-nums text-[11px]" style={{ color: "var(--text-muted)" }}>
                  {resultTitle && <span className="hidden sm:inline">{resultTitle}</span>}
                  {result?.duration_ms != null && <span>{result.duration_ms}ms</span>}
                  {result?.row_count != null && <span>{result.row_count} rows</span>}
                  {result?.columns && result.rows && (
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="xs"
                        icon={copiedMode === "csv" ? <Check size={10} /> : <Copy size={10} />}
                        onClick={() => copyResult("csv")}
                      >
                        CSV
                      </Button>
                      <Button
                        variant="ghost"
                        size="xs"
                        icon={copiedMode === "json" ? <Check size={10} /> : <Copy size={10} />}
                        onClick={() => copyResult("json")}
                      >
                        JSON
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Bottom: Full-bleed Spreadsheet Data Grid */}
            <div className="min-h-0 flex-1 overflow-auto" style={{ background: "var(--bg-canvas)" }}>
              {runningQuery ? (
                <div className="flex h-full items-center justify-center gap-2 text-[12px]" style={{ color: "var(--text-muted)" }}>
                  <Spinner size={14} /> Running query…
                </div>
              ) : !result ? (
                <EmptyState
                  icon={<Layers size={22} />}
                  title="Ready to query"
                  description={
                    isMongo
                      ? "Pick a collection from the left rail or run a JSON query (find / aggregate / count / distinct) with Ctrl+Enter."
                      : "Pick a table from the left rail or run a SELECT statement with Ctrl+Enter."
                  }
                />
              ) : result.success === false ? (
                <div className="p-4">
                  <InlineAlert tone="error" title="Query failed" description={String(result.error ?? "Unknown error")} />
                </div>
              ) : result.columns && result.columns.length > 0 ? (
                <>
                  {result.truncated && (
                    <div className="border-b px-4 py-1.5 text-[11px]" style={{ borderColor: "var(--border-hairline)", background: "var(--led-amber-soft)", color: "var(--led-amber)" }}>
                      Results truncated at {result.row_count ?? result.rows?.length ?? 0} rows.
                    </div>
                  )}
                  <table className="w-full border-collapse text-left font-mono text-[11.5px]">
                    <thead
                      className="sticky top-0 z-10 border-b"
                      style={{ background: "var(--bg-rail)", borderColor: "var(--border-hairline)" }}
                    >
                      <tr>
                        <th
                          className="h-[28px] w-[42px] border-r px-2 text-right text-[10px] font-medium"
                          style={{ borderColor: "var(--border-hairline)", color: "var(--text-muted)" }}
                        >
                          #
                        </th>
                        {result.columns.map((c, i) => (
                          <th
                            key={i}
                            className="h-[28px] whitespace-nowrap border-r px-2.5 text-[10.5px] font-semibold uppercase tracking-[0.04em]"
                            style={{ borderColor: "var(--border-hairline)", color: "var(--text-secondary)" }}
                          >
                            {c}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {(result.rows ?? []).map((row, ri) => (
                        <tr
                          key={ri}
                          className="border-b hover:bg-[var(--bg-hover)]"
                          style={{ borderColor: "var(--border-hairline)" }}
                        >
                          <td
                            className="h-[27px] border-r px-2 text-right tabular-nums text-[10.5px]"
                            style={{ borderColor: "var(--border-hairline)", color: "var(--text-muted)", background: "var(--bg-subtle)" }}
                          >
                            {ri + 1}
                          </td>
                          {row.map((cell, ci) => {
                            const formatted = cell == null ? "" : formatCellValue(cell);
                            return (
                              <td
                                key={ci}
                                className="h-[27px] max-w-[360px] truncate whitespace-nowrap border-r px-2.5 tabular-nums"
                                style={{ borderColor: "var(--border-hairline)" }}
                                title={cell == null ? "NULL" : formatted}
                              >
                                {cell == null ? (
                                  <span className="italic" style={{ color: "var(--text-muted)" }}>
                                    NULL
                                  </span>
                                ) : (
                                  formatted
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              ) : (
                <pre className="font-mono whitespace-pre-wrap p-4 text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
                  {JSON.stringify(result, null, 2)}
                </pre>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Save Connection Modal */}
      <SaveDbConnModal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        onSaved={(name) => {
          setAddOpen(false);
          setSelectedConn(name);
          loadConnections();
        }}
      />
    </div>
  );
}

function SaveDbConnModal({
  open,
  onClose,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: (name: string) => void;
}) {
  const { toast } = useOverlay();
  const [dbType, setDbType] = useState<"oracle" | "mongodb">("oracle");
  const [mongoMode, setMongoMode] = useState<"host" | "uri">("host");
  const [name, setName] = useState("");
  const [host, setHost] = useState("");
  const [port, setPort] = useState("1521");
  const [serviceName, setServiceName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [connectionUri, setConnectionUri] = useState("");
  const [authSource, setAuthSource] = useState("");
  const [tls, setTls] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  function handleDbTypeChange(next: "oracle" | "mongodb") {
    setDbType(next);
    setErr(null);
    if (next === "mongodb" && port === "1521") setPort("27017");
    if (next === "oracle" && port === "27017") setPort("1521");
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setErr("Enter a connection name.");
      return;
    }

    if (dbType === "oracle") {
      if (!host.trim() || !serviceName.trim() || !username.trim()) {
        setErr("Fill in host, service name, and username.");
        return;
      }
    } else if (mongoMode === "uri") {
      if (!connectionUri.trim()) {
        setErr("Enter a MongoDB connection URI (mongodb:// or mongodb+srv://).");
        return;
      }
    } else if (!host.trim()) {
      setErr("Enter a MongoDB host.");
      return;
    }

    setSaving(true);
    setErr(null);
    try {
      const payload =
        dbType === "mongodb"
          ? mongoMode === "uri"
            ? {
                name: name.trim(),
                dbType: "mongodb" as const,
                connectionUri: connectionUri.trim(),
                serviceName: serviceName.trim() || undefined,
                setActive: true,
                testNow: true,
              }
            : {
                name: name.trim(),
                dbType: "mongodb" as const,
                host: host.trim(),
                port: Number(port) || 27017,
                serviceName: serviceName.trim() || undefined,
                username: username.trim() || undefined,
                password: password || undefined,
                authSource: authSource.trim() || undefined,
                tls,
                setActive: true,
                testNow: true,
              }
          : {
              name: name.trim(),
              dbType: "oracle" as const,
              host: host.trim(),
              port: Number(port) || 1521,
              serviceName: serviceName.trim(),
              username: username.trim(),
              password,
              setActive: true,
              testNow: true,
            };

      const res = await dbSaveConnection(payload);
      if (res && res.saved === false) {
        setErr(String(res.error ?? "Failed to save connection."));
        return;
      }
      toast.success(String(res?.message ?? `Saved ${name.trim()}`));
      setPassword("");
      setConnectionUri("");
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
      title={dbType === "mongodb" ? "New MongoDB Connection (read-only)" : "New Oracle Connection (read-only)"}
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
        <div className="grid grid-cols-2 gap-3">
          <Field label="Engine" htmlFor="db-type">
            <Select
              id="db-type"
              value={dbType}
              onChange={(e) => handleDbTypeChange(e.target.value as "oracle" | "mongodb")}
            >
              <option value="oracle">Oracle</option>
              <option value="mongodb">MongoDB</option>
            </Select>
          </Field>
          <Field label="Connection name" htmlFor="db-name">
            <Input
              id="db-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={dbType === "mongodb" ? "mongo-ro" : "prod-ro"}
              mono
            />
          </Field>
        </div>

        {dbType === "mongodb" && (
          <div className="flex items-center gap-2 text-[11.5px]">
            <Button
              type="button"
              size="xs"
              variant={mongoMode === "host" ? "primary" : "default"}
              onClick={() => setMongoMode("host")}
            >
              Host & Port
            </Button>
            <Button
              type="button"
              size="xs"
              variant={mongoMode === "uri" ? "primary" : "default"}
              onClick={() => setMongoMode("uri")}
            >
              Connection URI
            </Button>
          </div>
        )}

        {dbType === "mongodb" && mongoMode === "uri" ? (
          <>
            <Field label="Connection URI" htmlFor="db-uri">
              <Input
                id="db-uri"
                type="password"
                value={connectionUri}
                onChange={(e) => setConnectionUri(e.target.value)}
                placeholder="mongodb+srv://user:pass@cluster.example.net/db"
                mono
              />
            </Field>
            <Field label="Default database (optional)" htmlFor="db-svc">
              <Input
                id="db-svc"
                value={serviceName}
                onChange={(e) => setServiceName(e.target.value)}
                placeholder="app_db"
                mono
              />
            </Field>
          </>
        ) : (
          <>
            <div className="grid grid-cols-3 gap-3">
              <Field label="Host" htmlFor="db-host" className="col-span-2">
                <Input
                  id="db-host"
                  value={host}
                  onChange={(e) => setHost(e.target.value)}
                  placeholder={dbType === "mongodb" ? "mongo.internal.local" : "db.internal.local"}
                  mono
                />
              </Field>
              <Field label="Port" htmlFor="db-port">
                <Input id="db-port" type="number" value={port} onChange={(e) => setPort(e.target.value)} mono />
              </Field>
            </div>
            <Field label={dbType === "mongodb" ? "Default database (optional)" : "Service name"} htmlFor="db-svc">
              <Input
                id="db-svc"
                value={serviceName}
                onChange={(e) => setServiceName(e.target.value)}
                placeholder={dbType === "mongodb" ? "app_db" : "ORCLPDB1"}
                mono
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={dbType === "mongodb" ? "Username (optional)" : "Username"} htmlFor="db-user">
                <Input id="db-user" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="ro_user" mono />
              </Field>
              <Field label={dbType === "mongodb" ? "Password (optional)" : "Password"} htmlFor="db-pass">
                <Input id="db-pass" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
              </Field>
            </div>
            {dbType === "mongodb" && (
              <div className="grid grid-cols-2 gap-3 items-end">
                <Field label="Auth source (optional)" htmlFor="db-auth-src">
                  <Input
                    id="db-auth-src"
                    value={authSource}
                    onChange={(e) => setAuthSource(e.target.value)}
                    placeholder="admin"
                    mono
                  />
                </Field>
                <label className="flex h-[32px] items-center gap-2 text-[12px] cursor-pointer">
                  <input type="checkbox" checked={tls} onChange={(e) => setTls(e.target.checked)} />
                  <span>Use TLS/SSL</span>
                </label>
              </div>
            )}
          </>
        )}
      </form>
    </Modal>
  );
}
