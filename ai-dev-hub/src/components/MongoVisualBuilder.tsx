import { useMemo } from "react";
import { Plus, Search, X, Code2 } from "lucide-react";
import type { SqlColumnRef, SqlTableRef } from "./SqlEditor";
import { Button, Input, Select, Tag } from "./ui/primitives";

export type MongoVisualOp = "find" | "count" | "distinct" | "group_count";

export type MongoFilterOp =
  | "eq"
  | "ne"
  | "contains"
  | "starts_with"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "in"
  | "is_null"
  | "not_null"
  | "exists"
  | "not_exists";

export interface MongoFilterRow {
  id: string;
  field: string;
  op: MongoFilterOp;
  value: string;
}

export interface MongoVisualState {
  collection: string;
  operation: MongoVisualOp;
  quickSearch: string;
  matchMode: "and" | "or";
  filters: MongoFilterRow[];
  sortField: string;
  sortDir: -1 | 1;
  targetField: string;
}

const FILTER_OPS: { value: MongoFilterOp; label: string; needsValue: boolean }[] = [
  { value: "eq", label: "equals", needsValue: true },
  { value: "ne", label: "not equals", needsValue: true },
  { value: "contains", label: "contains", needsValue: true },
  { value: "starts_with", label: "starts with", needsValue: true },
  { value: "gt", label: ">", needsValue: true },
  { value: "gte", label: ">=", needsValue: true },
  { value: "lt", label: "<", needsValue: true },
  { value: "lte", label: "<=", needsValue: true },
  { value: "in", label: "in list (comma)", needsValue: true },
  { value: "is_null", label: "is null", needsValue: false },
  { value: "not_null", label: "is not null", needsValue: false },
  { value: "exists", label: "exists", needsValue: false },
  { value: "not_exists", label: "does not exist", needsValue: false },
];

const NO_VALUE_OPS = new Set<MongoFilterOp>(["is_null", "not_null", "exists", "not_exists"]);
const OBJECT_ID_RE = /^[0-9a-fA-F]{24}$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$/;

let filterSeq = 1;
function nextFilterId(): string {
  return `mf-${filterSeq++}`;
}

export function createInitialMongoVisualState(collection = ""): MongoVisualState {
  return {
    collection,
    operation: "find",
    quickSearch: "",
    matchMode: "and",
    filters: [],
    sortField: "",
    sortDir: -1,
    targetField: "",
  };
}

function escapeRegex(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function isStringOnlyType(fieldType: string): boolean {
  const t = fieldType.toLowerCase();
  return t.includes("string") && !t.includes("int") && !t.includes("float") && !t.includes("bool") && !t.includes("decimal");
}

function coerceMongoValue(raw: string, fieldName: string, fieldType = ""): unknown {
  const trimmed = raw.trim();
  if (
    trimmed.length >= 2 &&
    ((trimmed.startsWith('"') && trimmed.endsWith('"')) ||
      (trimmed.startsWith("'") && trimmed.endsWith("'")))
  ) {
    return trimmed.slice(1, -1);
  }
  const lowerType = fieldType.toLowerCase();
  if (
    OBJECT_ID_RE.test(trimmed) &&
    (fieldName === "_id" || lowerType.includes("objectid"))
  ) {
    return { $oid: trimmed };
  }
  if (ISO_DATE_RE.test(trimmed) && lowerType.includes("date")) {
    const parsed = new Date(trimmed);
    if (!Number.isNaN(parsed.getTime())) {
      return { $date: parsed.toISOString() };
    }
  }
  if (!isStringOnlyType(fieldType)) {
    if (trimmed.toLowerCase() === "true") return true;
    if (trimmed.toLowerCase() === "false") return false;
    if (/^-?\d+(?:\.\d+)?$/.test(trimmed)) return Number(trimmed);
  }
  return trimmed;
}

function buildFilterCondition(
  row: MongoFilterRow,
  typeByField: Map<string, string>
): Record<string, unknown> | null {
  const field = row.field.trim();
  if (!field) return null;
  const fieldType = typeByField.get(field) ?? "";

  switch (row.op) {
    case "is_null":
      return { [field]: null };
    case "not_null":
      return { [field]: { $ne: null } };
    case "exists":
      return { [field]: { $exists: true } };
    case "not_exists":
      return { [field]: { $exists: false } };
    case "contains": {
      if (!row.value.trim()) return null;
      return { [field]: { $regex: escapeRegex(row.value.trim()), $options: "i" } };
    }
    case "starts_with": {
      if (!row.value.trim()) return null;
      return { [field]: { $regex: `^${escapeRegex(row.value.trim())}`, $options: "i" } };
    }
    case "in": {
      const parts = row.value
        .split(",")
        .map((p) => p.trim())
        .filter(Boolean);
      if (parts.length === 0) return null;
      return { [field]: { $in: parts.map((p) => coerceMongoValue(p, field, fieldType)) } };
    }
    case "eq": {
      if (row.value === "") return null;
      return { [field]: coerceMongoValue(row.value, field, fieldType) };
    }
    case "ne": {
      if (row.value === "") return null;
      return { [field]: { $ne: coerceMongoValue(row.value, field, fieldType) } };
    }
    case "gt":
    case "gte":
    case "lt":
    case "lte": {
      if (row.value === "") return null;
      return { [field]: { [`$${row.op}`]: coerceMongoValue(row.value, field, fieldType) } };
    }
  }
}

export function buildMongoQueryFromVisual(
  state: MongoVisualState,
  opts: { database?: string; limit: number; fields: SqlColumnRef[] }
): { json: string; error?: string } {
  const collection = state.collection.trim();
  const typeByField = new Map<string, string>();
  for (const f of opts.fields) {
    typeByField.set(f.name, f.type);
  }

  const filterClauses: Record<string, unknown>[] = [];
  for (const row of state.filters) {
    const cond = buildFilterCondition(row, typeByField);
    if (cond) filterClauses.push(cond);
  }

  let quickClause: Record<string, unknown> | null = null;
  let error: string | undefined;
  const term = state.quickSearch.trim();
  if (term) {
    const escaped = escapeRegex(term);
    const stringFields = opts.fields
      .filter((f) => f.name !== "_id" && f.type.toLowerCase().includes("string"))
      .map((f) => f.name);
    const fallbackFields =
      stringFields.length > 0
        ? stringFields
        : opts.fields
            .filter((f) => f.name !== "_id" && !f.name.includes("."))
            .map((f) => f.name);

    const orBranches: Record<string, unknown>[] = fallbackFields.map((name) => ({
      [name]: { $regex: escaped, $options: "i" },
    }));
    if (OBJECT_ID_RE.test(term)) {
      orBranches.unshift({ _id: { $oid: term } });
    }
    if (orBranches.length === 1) {
      quickClause = orBranches[0];
    } else if (orBranches.length > 1) {
      quickClause = { $or: orBranches };
    } else {
      error = "No inferred text fields for quick search yet. Click a collection to inspect its fields, or add a field filter below.";
    }
  }

  const allClauses: Record<string, unknown>[] = [];
  if (quickClause) allClauses.push(quickClause);
  if (filterClauses.length === 1) {
    allClauses.push(filterClauses[0]);
  } else if (filterClauses.length > 1) {
    allClauses.push(
      state.matchMode === "or" ? { $or: filterClauses } : { $and: filterClauses }
    );
  }

  const filter: Record<string, unknown> =
    allClauses.length === 0
      ? {}
      : allClauses.length === 1
      ? allClauses[0]
      : { $and: allClauses };

  if (!collection && !error) {
    error = "Select a collection first.";
  }

  const payload: Record<string, unknown> = {};
  if (opts.database?.trim()) payload.database = opts.database.trim();
  payload.collection = collection;

  if (state.operation === "find") {
    payload.operation = "find";
    payload.filter = filter;
    if (state.sortField.trim()) {
      payload.sort = { [state.sortField.trim()]: state.sortDir };
    }
    payload.limit = opts.limit;
  } else if (state.operation === "count") {
    payload.operation = "count";
    payload.filter = filter;
  } else if (state.operation === "distinct") {
    const field = state.targetField.trim();
    if (!field && !error) {
      error = "Choose a field to get distinct values for.";
    }
    payload.operation = "distinct";
    payload.field = field;
    payload.filter = filter;
    payload.limit = opts.limit;
  } else {
    const field = state.targetField.trim();
    if (!field && !error) {
      error = "Choose a field to group & count by.";
    }
    const pipeline: Record<string, unknown>[] = [];
    if (Object.keys(filter).length > 0) {
      pipeline.push({ $match: filter });
    }
    pipeline.push({ $group: { _id: field ? `$${field}` : null, count: { $sum: 1 } } });
    pipeline.push({ $sort: { count: -1 } });
    payload.operation = "aggregate";
    payload.pipeline = pipeline;
    payload.limit = opts.limit;
  }

  return { json: JSON.stringify(payload, null, 2), error };
}

export function MongoVisualBuilder({
  state,
  onChange,
  collections,
  fields,
  database,
  limit,
  onSelectCollection,
  onRun,
  onOpenRawJson,
}: {
  state: MongoVisualState;
  onChange: (next: MongoVisualState) => void;
  collections: SqlTableRef[];
  fields: SqlColumnRef[];
  database?: string;
  limit: number;
  onSelectCollection: (collection: string) => void;
  onRun: (overrideState?: MongoVisualState) => void;
  onOpenRawJson: (generatedJson: string) => void;
}) {
  const uniqueCollections = useMemo(
    () => Array.from(new Set(collections.map((c) => c.name))).sort((a, b) => a.localeCompare(b)),
    [collections]
  );

  const fieldNames = useMemo(() => {
    const set = new Set<string>(["_id"]);
    for (const f of fields) {
      if (f.name) set.add(f.name);
    }
    return Array.from(set);
  }, [fields]);

  const built = useMemo(
    () => buildMongoQueryFromVisual(state, { database, limit, fields }),
    [state, database, limit, fields]
  );

  const compactPreview = useMemo(() => built.json.replace(/\s+/g, " "), [built.json]);
  const hasActiveFilters =
    Boolean(state.quickSearch.trim()) ||
    state.filters.length > 0 ||
    Boolean(state.sortField);

  function addFilter() {
    const defaultField =
      fields.find((f) => f.name !== "_id")?.name ?? fields[0]?.name ?? "";
    onChange({
      ...state,
      filters: [
        ...state.filters,
        { id: nextFilterId(), field: defaultField, op: "eq", value: "" },
      ],
    });
  }

  function updateFilter(id: string, patch: Partial<MongoFilterRow>) {
    onChange({
      ...state,
      filters: state.filters.map((r) => (r.id === id ? { ...r, ...patch } : r)),
    });
  }

  function removeFilter(id: string) {
    onChange({
      ...state,
      filters: state.filters.filter((r) => r.id !== id),
    });
  }

  function clearAll() {
    onChange({
      ...state,
      quickSearch: "",
      filters: [],
      sortField: "",
    });
  }

  const fieldListId = "mongo-visual-fields";

  return (
    <div
      className="flex min-h-0 flex-1 flex-col overflow-hidden"
      style={{ background: "var(--bg-canvas)" }}
    >
      <datalist id={fieldListId}>
        {fieldNames.map((fn) => (
          <option key={fn} value={fn} />
        ))}
      </datalist>

      {/* Row 1: Collection + Operation + Quick Search + Sort / Target Field */}
      <div
        className="flex flex-wrap items-center gap-2 border-b px-3 py-2 shrink-0"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
      >
        <div className="flex items-center gap-1.5">
          <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
            Collection
          </span>
          <Select
            aria-label="MongoDB collection"
            value={state.collection}
            onChange={(e) => {
              const name = e.target.value;
              onChange({ ...state, collection: name });
              if (name) onSelectCollection(name);
            }}
            className="w-[155px]"
            mono
          >
            {uniqueCollections.length === 0 ? (
              <option value="">No collections</option>
            ) : (
              <>
                {!state.collection && <option value="">Select…</option>}
                {uniqueCollections.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </>
            )}
          </Select>
        </div>

        <Select
          aria-label="MongoDB operation"
          value={state.operation}
          onChange={(e) => {
            const nextOp = e.target.value as MongoVisualOp;
            const defaultTarget =
              state.targetField ||
              fields.find((f) => f.name !== "_id")?.name ||
              "";
            onChange({
              ...state,
              operation: nextOp,
              targetField:
                nextOp === "distinct" || nextOp === "group_count"
                  ? defaultTarget
                  : state.targetField,
            });
          }}
          className="w-[122px]"
        >
          <option value="find">Find</option>
          <option value="count">Count</option>
          <option value="distinct">Distinct</option>
          <option value="group_count">Group & Count</option>
        </Select>

        <div className="relative min-w-[180px] flex-1">
          <Input
            aria-label="Quick search across text fields"
            prefixIcon={<Search size={11} />}
            placeholder="Quick search text fields… (Enter to run)"
            value={state.quickSearch}
            onChange={(e) => onChange({ ...state, quickSearch: e.target.value })}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                onRun();
              }
            }}
            className="w-full pr-6"
          />
          {state.quickSearch && (
            <button
              type="button"
              aria-label="Clear quick search"
              onClick={() => onChange({ ...state, quickSearch: "" })}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 cursor-pointer hover:bg-[var(--bg-hover)]"
              style={{ color: "var(--text-muted)" }}
            >
              <X size={10} />
            </button>
          )}
        </div>

        {state.operation === "find" ? (
          <div className="flex items-center gap-1">
            <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
              Sort
            </span>
            <Select
              aria-label="Sort field"
              value={state.sortField}
              onChange={(e) => onChange({ ...state, sortField: e.target.value })}
              className="w-[125px]"
              mono
            >
              <option value="">Default</option>
              {fieldNames.map((fn) => (
                <option key={fn} value={fn}>
                  {fn}
                </option>
              ))}
            </Select>
            {state.sortField && (
              <Select
                aria-label="Sort direction"
                value={String(state.sortDir)}
                onChange={(e) =>
                  onChange({
                    ...state,
                    sortDir: Number(e.target.value) === 1 ? 1 : -1,
                  })
                }
                className="w-[70px]"
              >
                <option value="-1">Desc</option>
                <option value="1">Asc</option>
              </Select>
            )}
          </div>
        ) : state.operation === "distinct" || state.operation === "group_count" ? (
          <div className="flex items-center gap-1.5">
            <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
              Field
            </span>
            <Input
              aria-label="Target field"
              list={fieldListId}
              placeholder="field_name"
              value={state.targetField}
              onChange={(e) => onChange({ ...state, targetField: e.target.value })}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  onRun();
                }
              }}
              className="w-[140px]"
              mono
            />
          </div>
        ) : null}
      </div>

      {/* Row 2: Visual Filter Rows */}
      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span
              className="text-[10.5px] font-semibold uppercase tracking-[0.04em]"
              style={{ color: "var(--text-muted)" }}
            >
              Filters
            </span>
            {state.filters.length >= 2 && (
              <Select
                aria-label="Match mode"
                value={state.matchMode}
                onChange={(e) =>
                  onChange({
                    ...state,
                    matchMode: e.target.value === "or" ? "or" : "and",
                  })
                }
                className="h-[22px] w-[108px] text-[11px]"
              >
                <option value="and">Match ALL</option>
                <option value="or">Match ANY</option>
              </Select>
            )}
            {fields.length > 0 && (
              <Tag tone="neutral">{fields.length} fields detected</Tag>
            )}
          </div>
          <div className="flex items-center gap-1.5">
            {hasActiveFilters && (
              <Button variant="ghost" size="xs" onClick={clearAll}>
                Clear all
              </Button>
            )}
            <Button size="xs" icon={<Plus size={11} />} onClick={addFilter}>
              Add filter
            </Button>
          </div>
        </div>

        {state.filters.length === 0 ? (
          <div className="py-2 text-[11.5px]" style={{ color: "var(--text-muted)" }}>
            No field filters yet — use Quick Search above, click <strong className="font-medium">+ Add filter</strong>, or press <strong className="font-medium">Run</strong> to preview documents.
          </div>
        ) : (
          <div className="flex flex-col gap-1.5">
            {state.filters.map((row) => {
              const hideValue = NO_VALUE_OPS.has(row.op);
              return (
                <div key={row.id} className="flex items-center gap-1.5">
                  <Input
                    aria-label="Filter field"
                    list={fieldListId}
                    placeholder="field or nested.path"
                    value={row.field}
                    onChange={(e) => updateFilter(row.id, { field: e.target.value })}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        onRun();
                      }
                    }}
                    className="w-[180px]"
                    mono
                  />
                  <Select
                    aria-label="Filter operator"
                    value={row.op}
                    onChange={(e) =>
                      updateFilter(row.id, { op: e.target.value as MongoFilterOp })
                    }
                    className="w-[140px]"
                  >
                    {FILTER_OPS.map((op) => (
                      <option key={op.value} value={op.value}>
                        {op.label}
                      </option>
                    ))}
                  </Select>
                  {!hideValue && (
                    <Input
                      aria-label="Filter value"
                      placeholder={
                        row.op === "in"
                          ? "OPEN, PENDING"
                          : "value (auto-parses number / bool / ObjectId)"
                      }
                      value={row.value}
                      onChange={(e) => updateFilter(row.id, { value: e.target.value })}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          onRun();
                        }
                      }}
                      className="min-w-[160px] flex-1"
                      mono
                    />
                  )}
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<X size={11} />}
                    aria-label="Remove filter"
                    onClick={() => removeFilter(row.id)}
                  />
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Footer generated JSON preview strip */}
      <div
        className="flex h-[28px] shrink-0 items-center justify-between gap-2 border-t px-3"
        style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
      >
        <div
          className="font-mono min-w-0 flex-1 truncate text-[10.5px]"
          style={{ color: built.error ? "var(--led-amber)" : "var(--text-muted)" }}
          title={built.error || built.json}
        >
          {built.error ? built.error : compactPreview}
        </div>
        <Button
          variant="ghost"
          size="xs"
          icon={<Code2 size={10} />}
          onClick={() => onOpenRawJson(built.json)}
        >
          Edit JSON
        </Button>
      </div>
    </div>
  );
}
