import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { format } from "sql-formatter";
import { Table2, Columns3, Code2, Sparkles } from "lucide-react";

export interface SqlTableRef {
  owner: string;
  name: string;
}

export interface SqlColumnRef {
  name: string;
  type: string;
  table: string;
}

export function formatOracleSql(sql: string): string {
  return format(sql, {
    language: "plsql",
    keywordCase: "upper",
    tabWidth: 2,
    linesBetweenQueries: 2,
  });
}

export function formatJsonQuery(text: string): string {
  return JSON.stringify(JSON.parse(text), null, 2);
}

/* ---- Lightweight JSON syntax highlighter (for MongoDB queries) ---- */
function highlightJson(text: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  const re =
    /("(?:\\.|[^"\\])*"\s*:)|("(?:\\.|[^"\\])*")|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g;
  let last = 0;
  let idx = 0;
  let m: RegExpExecArray | null;

  while ((m = re.exec(text)) !== null) {
    if (m.index > last) {
      nodes.push(<span key={idx++}>{text.slice(last, m.index)}</span>);
    }
    const tok = m[0];
    let color: string | undefined;
    let fontWeight: number | undefined;
    if (m[1]) {
      // Split key string from trailing colon/whitespace
      const colonIdx = tok.lastIndexOf(":");
      nodes.push(
        <span key={idx++} style={{ color: "var(--sql-kw)", fontWeight: 500 }}>
          {tok.slice(0, colonIdx)}
        </span>
      );
      nodes.push(<span key={idx++}>{tok.slice(colonIdx)}</span>);
      last = re.lastIndex;
      continue;
    } else if (m[2]) {
      color = "var(--sql-str)";
    } else if (m[3]) {
      color = "var(--sql-fn)";
      fontWeight = 500;
    } else if (m[4]) {
      color = "var(--sql-num)";
    }
    nodes.push(
      <span key={idx++} style={{ color, fontWeight }}>
        {tok}
      </span>
    );
    last = re.lastIndex;
  }
  if (last < text.length) {
    nodes.push(<span key={idx++}>{text.slice(last)}</span>);
  }
  if (text.endsWith("\n")) nodes.push(<span key={idx++}> </span>);
  return nodes;
}

const SQL_KEYWORDS = [
  "SELECT", "DISTINCT", "FROM", "WHERE", "AND", "OR", "NOT", "IN", "EXISTS",
  "BETWEEN", "LIKE", "IS", "NULL", "AS", "JOIN", "INNER JOIN", "LEFT JOIN",
  "RIGHT JOIN", "FULL OUTER JOIN", "CROSS JOIN", "ON", "USING", "GROUP BY",
  "HAVING", "ORDER BY", "ASC", "DESC", "NULLS FIRST", "NULLS LAST",
  "FETCH FIRST", "ROWS ONLY", "OFFSET", "UNION", "UNION ALL", "INTERSECT",
  "MINUS", "WITH", "CASE", "WHEN", "THEN", "ELSE", "END", "OVER", "PARTITION BY",
  "ROWNUM", "SYSDATE", "SYSTIMESTAMP", "DUAL", "CAST", "ESCAPE",
];

const SQL_FUNCTIONS = [
  "COUNT", "SUM", "AVG", "MIN", "MAX", "NVL", "NVL2", "COALESCE", "DECODE",
  "NULLIF", "UPPER", "LOWER", "TRIM", "LTRIM", "RTRIM", "SUBSTR", "INSTR",
  "LENGTH", "REPLACE", "TO_CHAR", "TO_DATE", "TO_NUMBER", "TO_TIMESTAMP",
  "TRUNC", "ROUND", "FLOOR", "CEIL", "MOD", "ADD_MONTHS", "MONTHS_BETWEEN",
  "LISTAGG", "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD", "REGEXP_LIKE",
  "REGEXP_REPLACE", "REGEXP_SUBSTR",
];

const KW_SET = new Set(
  SQL_KEYWORDS.flatMap((k) => k.split(/\s+/))
);
const FN_SET = new Set(SQL_FUNCTIONS);

/* ---- Lightweight Oracle SQL syntax highlighter ---- */
function highlightSql(sql: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  const re =
    /(--[^\n]*|\/\*[\s\S]*?\*\/|'(?:''|[^'])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_$#]*\b)/g;
  let last = 0;
  let idx = 0;
  let m: RegExpExecArray | null;

  while ((m = re.exec(sql)) !== null) {
    if (m.index > last) {
      nodes.push(<span key={idx++}>{sql.slice(last, m.index)}</span>);
    }
    const tok = m[0];
    const upper = tok.toUpperCase();
    let color: string | undefined;
    let fontWeight: number | undefined;

    if (tok.startsWith("--") || tok.startsWith("/*")) {
      color = "var(--sql-cmt)";
    } else if (tok.startsWith("'")) {
      color = "var(--sql-str)";
    } else if (/^\d/.test(tok)) {
      color = "var(--sql-num)";
    } else if (FN_SET.has(upper) && sql[re.lastIndex] === "(") {
      color = "var(--sql-fn)";
    } else if (KW_SET.has(upper)) {
      color = "var(--sql-kw)";
      fontWeight = 500;
    }

    nodes.push(
      <span key={idx++} style={{ color, fontWeight }}>
        {tok}
      </span>
    );
    last = re.lastIndex;
  }
  if (last < sql.length) {
    nodes.push(<span key={idx++}>{sql.slice(last)}</span>);
  }
  // Ensure trailing newline renders identically in pre and textarea
  if (sql.endsWith("\n")) nodes.push(<span key={idx++}> </span>);
  return nodes;
}

interface Suggestion {
  label: string;
  insert: string;
  kind: "table" | "column" | "keyword" | "function";
  detail?: string;
}

/** Extract table references + optional aliases from FROM / JOIN clauses. */
function parseTableAliases(sql: string): Map<string, string> {
  const map = new Map<string, string>();
  const re = /\b(?:FROM|JOIN)\s+((?:[A-Za-z_][A-Za-z0-9_$#]*\.)?[A-Za-z_][A-Za-z0-9_$#]*)(?:\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_$#]*))?/gi;
  let m: RegExpExecArray | null;
  while ((m = re.exec(sql)) !== null) {
    const full = m[1].toUpperCase();
    const tbl = full.includes(".") ? full.split(".")[1] : full;
    map.set(tbl, tbl);
    const alias = m[2]?.toUpperCase();
    if (alias && !KW_SET.has(alias)) {
      map.set(alias, tbl);
    }
  }
  return map;
}

/** Compute caret token context right before cursorPos. */
function getWordContext(sql: string, pos: number) {
  const before = sql.slice(0, pos);
  const dotMatch = before.match(/([A-Za-z_][A-Za-z0-9_$#]*)\.([A-Za-z0-9_$#]*)$/);
  if (dotMatch) {
    return {
      prefix: dotMatch[2],
      qualifier: dotMatch[1].toUpperCase(),
      start: pos - dotMatch[2].length,
      afterFromJoin: /\b(?:FROM|JOIN)\s+[A-Za-z0-9_$#]*\.?[A-Za-z0-9_$#]*$/i.test(before),
    };
  }
  const wordMatch = before.match(/([A-Za-z_][A-Za-z0-9_$#]*)$/);
  const prefix = wordMatch ? wordMatch[1] : "";
  const prevChunk = before.slice(0, pos - prefix.length);
  const afterFromJoin = /\b(?:FROM|JOIN|,)\s*$/i.test(prevChunk.trimEnd()) && /\b(?:FROM|JOIN)\b/i.test(prevChunk.slice(-60));
  return {
    prefix,
    qualifier: null as string | null,
    start: pos - prefix.length,
    afterFromJoin,
  };
}

export function SqlEditor({
  value,
  onChange,
  onRun,
  onFormat,
  tables,
  columnsByTable,
  onRequestTableColumns,
  mode = "sql",
  placeholder,
}: {
  value: string;
  onChange: (next: string) => void;
  onRun: (selectedOrAll?: string) => void;
  onFormat: () => void;
  tables: SqlTableRef[];
  columnsByTable: Record<string, SqlColumnRef[]>;
  onRequestTableColumns?: (tableName: string) => void;
  mode?: "sql" | "json";
  placeholder?: string;
}) {
  const isJson = mode === "json";
  const resolvedPlaceholder =
    placeholder ??
    (isJson
      ? '{\n  "collection": "orders",\n  "operation": "find",\n  "filter": {},\n  "limit": 100\n}'
      : "-- Write a read-only SELECT or WITH query… (Ctrl+Space for suggestions)");
  const taRef = useRef<HTMLTextAreaElement>(null);
  const preRef = useRef<HTMLPreElement>(null);
  const gutterRef = useRef<HTMLDivElement>(null);

  const [menuOpen, setMenuOpen] = useState(false);
  const [caretPos, setCaretPos] = useState(0);
  const [activeIdx, setActiveIdx] = useState(0);

  const lineCount = useMemo(() => Math.max(1, value.split("\n").length), [value]);
  const highlighted = useMemo(
    () => (isJson ? highlightJson(value) : highlightSql(value)),
    [value, isJson]
  );

  // Keep highlighter + line numbers scroll-locked with textarea
  const syncScroll = useCallback(() => {
    const ta = taRef.current;
    if (!ta) return;
    if (preRef.current) {
      preRef.current.scrollTop = ta.scrollTop;
      preRef.current.scrollLeft = ta.scrollLeft;
    }
    if (gutterRef.current) {
      gutterRef.current.scrollTop = ta.scrollTop;
    }
  }, []);

  // Lazily describe referenced tables so column autocomplete populates automatically
  const aliases = useMemo(
    () => (isJson ? new Map<string, string>() : parseTableAliases(value)),
    [value, isJson]
  );
  useEffect(() => {
    if (isJson || !onRequestTableColumns) return;
    const known = new Set(tables.map((t) => t.name.toUpperCase()));
    const requested = new Set<string>();
    aliases.forEach((tbl) => {
      if (known.has(tbl) && !columnsByTable[tbl] && !requested.has(tbl)) {
        requested.add(tbl);
        onRequestTableColumns(tbl);
      }
    });
  }, [isJson, aliases, tables, columnsByTable, onRequestTableColumns]);

  // Build ranked autocomplete suggestions
  const { suggestions, ctx } = useMemo(() => {
    if (isJson) {
      return {
        suggestions: [] as Suggestion[],
        ctx: { prefix: "", qualifier: null as string | null, start: caretPos, afterFromJoin: false },
      };
    }
    const c = getWordContext(value, caretPos);
    const p = c.prefix.toUpperCase();
    const list: Suggestion[] = [];
    const seen = new Set<string>();

    const push = (s: Suggestion) => {
      const k = `${s.kind}:${s.insert.toUpperCase()}`;
      if (seen.has(k)) return;
      seen.add(k);
      list.push(s);
    };

    // Case 1: Qualified `alias.` or `TABLE.` or `OWNER.`
    if (c.qualifier) {
      const mappedTable = aliases.get(c.qualifier) ?? c.qualifier;
      const cols = columnsByTable[mappedTable] ?? [];
      for (const col of cols) {
        if (!p || col.name.toUpperCase().startsWith(p)) {
          push({ label: col.name, insert: col.name, kind: "column", detail: col.type });
        }
      }
      // Also match owner.TABLE
      for (const t of tables) {
        if (
          t.owner.toUpperCase() === c.qualifier &&
          (!p || t.name.toUpperCase().startsWith(p))
        ) {
          push({ label: t.name, insert: t.name, kind: "table", detail: t.owner });
        }
      }
      return { suggestions: list.slice(0, 18), ctx: c };
    }

    // Case 2: Unqualified token
    const referencedTables = Array.from(new Set(aliases.values()));
    const colSuggestions: Suggestion[] = [];
    for (const tbl of referencedTables) {
      for (const col of columnsByTable[tbl] ?? []) {
        if (!p || col.name.toUpperCase().includes(p)) {
          colSuggestions.push({
            label: col.name,
            insert: col.name,
            kind: "column",
            detail: `${tbl} · ${col.type}`,
          });
        }
      }
    }

    const tableSuggestions: Suggestion[] = tables
      .filter((t) => !p || t.name.toUpperCase().includes(p))
      .sort((a, b) => {
        const aStarts = a.name.toUpperCase().startsWith(p) ? 0 : 1;
        const bStarts = b.name.toUpperCase().startsWith(p) ? 0 : 1;
        return aStarts - bStarts || a.name.localeCompare(b.name);
      })
      .slice(0, 12)
      .map((t) => ({
        label: t.name,
        insert: t.name,
        kind: "table",
        detail: t.owner || undefined,
      }));

    const kwSuggestions: Suggestion[] = SQL_KEYWORDS.filter(
      (k) => !p || k.startsWith(p)
    ).map((k) => ({ label: k, insert: k, kind: "keyword" }));

    const fnSuggestions: Suggestion[] = SQL_FUNCTIONS.filter(
      (f) => !p || f.startsWith(p)
    ).map((f) => ({ label: `${f}()`, insert: `${f}()`, kind: "function" }));

    if (c.afterFromJoin) {
      tableSuggestions.forEach(push);
      kwSuggestions.forEach(push);
    } else {
      // Columns first when referencing a table, then tables, keywords, functions
      colSuggestions.forEach(push);
      kwSuggestions.forEach(push);
      tableSuggestions.forEach(push);
      fnSuggestions.forEach(push);
    }

    return { suggestions: list.slice(0, 18), ctx: c };
  }, [isJson, value, caretPos, aliases, columnsByTable, tables]);

  useEffect(() => {
    setActiveIdx(0);
  }, [suggestions.length, ctx.prefix]);

  const applySuggestion = useCallback(
    (s: Suggestion) => {
      const ta = taRef.current;
      if (!ta) return;
      const before = value.slice(0, ctx.start);
      const after = value.slice(caretPos);
      const next = before + s.insert + after;
      onChange(next);
      setMenuOpen(false);
      // Place cursor inside `()` for functions
      const newPos =
        s.kind === "function" && s.insert.endsWith("()")
          ? before.length + s.insert.length - 1
          : before.length + s.insert.length;
      window.requestAnimationFrame(() => {
        ta.focus();
        ta.setSelectionRange(newPos, newPos);
        setCaretPos(newPos);
      });
    },
    [value, ctx.start, caretPos, onChange]
  );

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    const ta = e.currentTarget;

    // Ctrl+Enter / Cmd+Enter -> run selected text or full query
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      setMenuOpen(false);
      const selected =
        ta.selectionStart !== ta.selectionEnd
          ? value.slice(ta.selectionStart, ta.selectionEnd)
          : undefined;
      onRun(selected);
      return;
    }

    // Shift+Alt+F or Ctrl+Shift+F -> format SQL
    if (
      (e.shiftKey && e.altKey && e.key.toLowerCase() === "f") ||
      ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "f")
    ) {
      e.preventDefault();
      setMenuOpen(false);
      onFormat();
      return;
    }

    // Ctrl+Space -> force autocomplete popup open (SQL mode only)
    if (!isJson && e.ctrlKey && e.code === "Space") {
      e.preventDefault();
      setCaretPos(ta.selectionStart);
      setMenuOpen(true);
      return;
    }

    // Handle open autocomplete menu
    if (!isJson && menuOpen && suggestions.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((i) => (i + 1) % suggestions.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((i) => (i - 1 + suggestions.length) % suggestions.length);
        return;
      }
      if (e.key === "Tab" || e.key === "Enter") {
        e.preventDefault();
        applySuggestion(suggestions[activeIdx]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setMenuOpen(false);
        return;
      }
    }

    // Indent 2 spaces with Tab when autocomplete is closed
    if (e.key === "Tab") {
      e.preventDefault();
      const s = ta.selectionStart;
      const end = ta.selectionEnd;
      const next = value.slice(0, s) + "  " + value.slice(end);
      onChange(next);
      window.requestAnimationFrame(() => {
        ta.setSelectionRange(s + 2, s + 2);
        setCaretPos(s + 2);
      });
    }
  }

  function handleChange(e: React.ChangeEvent<HTMLTextAreaElement>) {
    const next = e.target.value;
    const pos = e.target.selectionStart;
    onChange(next);
    setCaretPos(pos);
    if (isJson) {
      setMenuOpen(false);
      return;
    }
    const c = getWordContext(next, pos);
    if (c.qualifier !== null || c.prefix.length >= 2) {
      setMenuOpen(true);
    } else {
      setMenuOpen(false);
    }
  }

  const kindMeta = (k: Suggestion["kind"]) =>
    k === "table"
      ? { Icon: Table2, color: "var(--accent)", badge: "TBL" }
      : k === "column"
      ? { Icon: Columns3, color: "var(--led-green)", badge: "COL" }
      : k === "function"
      ? { Icon: Sparkles, color: "var(--sql-fn)", badge: "FN" }
      : { Icon: Code2, color: "var(--sql-kw)", badge: "KW" };

  return (
    <div
      className="relative flex min-h-0 flex-1 overflow-hidden"
      style={{ background: "var(--bg-canvas)" }}
    >
      {/* Line number gutter */}
      <div
        ref={gutterRef}
        aria-hidden="true"
        className="font-mono w-[42px] shrink-0 overflow-hidden select-none border-r py-3 pr-2.5 text-right text-[11px] leading-[1.6] tabular-nums"
        style={{
          borderColor: "var(--border-hairline)",
          background: "var(--bg-subtle)",
          color: "var(--text-muted)",
        }}
      >
        {Array.from({ length: lineCount }, (_, i) => (
          <div key={i}>{i + 1}</div>
        ))}
      </div>

      {/* Layered syntax highlighter + transparent native textarea */}
      <div className="relative min-w-0 flex-1 overflow-hidden">
        <pre
          ref={preRef}
          aria-hidden="true"
          className="font-mono pointer-events-none absolute inset-0 m-0 overflow-hidden whitespace-pre p-3 text-[12.5px] leading-[1.6]"
          style={{ color: "var(--text-primary)" }}
        >
          {highlighted}
        </pre>

        <textarea
          ref={taRef}
          aria-label={isJson ? "Read-only MongoDB JSON query editor" : "Read-only SQL editor"}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          onScroll={syncScroll}
          onClick={(e) => setCaretPos(e.currentTarget.selectionStart)}
          onBlur={() => window.setTimeout(() => setMenuOpen(false), 120)}
          placeholder={resolvedPlaceholder}
          spellCheck={false}
          autoCapitalize="off"
          autoComplete="off"
          className="font-mono absolute inset-0 h-full w-full resize-none overflow-auto bg-transparent p-3 text-[12.5px] leading-[1.6] outline-none placeholder:text-[var(--text-muted)] whitespace-pre"
          style={{
            color: "transparent",
            caretColor: "var(--text-primary)",
          }}
        />

        {/* IDE Autocomplete Popup */}
        {!isJson && menuOpen && suggestions.length > 0 && (
          <div
            role="listbox"
            aria-label="SQL suggestions"
            className="animate-modal fixed-none absolute bottom-2 left-3 z-30 max-h-[220px] w-[360px] max-w-[calc(100%-24px)] overflow-y-auto rounded-[6px] border p-1"
            style={{
              background: "var(--bg-elevated)",
              borderColor: "var(--border-strong)",
              boxShadow: "var(--shadow-float)",
            }}
          >
            {suggestions.map((s, i) => {
              const { Icon, color, badge } = kindMeta(s.kind);
              const active = i === activeIdx;
              return (
                <button
                  key={`${s.kind}-${s.label}-${i}`}
                  type="button"
                  role="option"
                  aria-selected={active}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    applySuggestion(s);
                  }}
                  onMouseEnter={() => setActiveIdx(i)}
                  className="flex h-[26px] w-full items-center gap-2 rounded-[4px] px-2 text-left text-[11.5px] cursor-pointer"
                  style={{
                    background: active ? "var(--bg-active)" : "transparent",
                  }}
                >
                  <Icon size={11} style={{ color }} className="shrink-0" />
                  <span className="font-mono min-w-0 flex-1 truncate font-medium">
                    {s.label}
                  </span>
                  {s.detail && (
                    <span
                      className="font-mono truncate max-w-[120px] text-[10px]"
                      style={{ color: "var(--text-muted)" }}
                    >
                      {s.detail}
                    </span>
                  )}
                  <span
                    className="font-mono text-[9px] font-semibold shrink-0 opacity-70"
                    style={{ color }}
                  >
                    {badge}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
