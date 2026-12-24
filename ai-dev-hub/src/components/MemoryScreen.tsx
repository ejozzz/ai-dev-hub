import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Brain,
  Search,
  Sparkles,
  FolderKanban,
  RotateCw,
  Code2,
  CornerDownLeft,
  Check,
  X,
  ChevronRight,
  ChevronDown,
  AlertTriangle,
  Info,
  Folder,
} from "lucide-react";
import {
  EngineStatus,
  memoryGetStyleProfile,
  memoryListProjects,
  memoryRecall,
} from "../api/backend";
import { EngineHeaderBar } from "./ui/EngineHeaderBar";
import {
  Button,
  EmptyState,
  InlineAlert,
  Input,
  SectionLabel,
  Spinner,
  StatusDot,
  Tag,
  type TagTone,
  cn,
} from "./ui/primitives";

/* ---- Exact mcp-memory schemas (mirrors mcp_memory/models.py) ---- */
interface MemoryRecord {
  id?: string;
  project_name?: string | null;
  memory_type?: string;
  category?: string;
  trigger_pattern?: string;
  content?: string;
  correction?: string | null;
  severity?: number;
  confidence?: number;
  times_triggered?: number;
  status?: string;
  source?: string;
  updated_at?: string;
}

interface StyleRecord {
  id?: string;
  category?: string;
  aspect?: string;
  preferred_pattern?: string;
  avoid_pattern?: string | null;
  confidence?: number;
  evidence_count?: number;
  source?: string;
  project_name?: string | null;
  updated_at?: string;
}

interface ProjectRecord {
  id?: string;
  name?: string;
  root_path?: string | null;
  tech_stack?: string[];
  summary?: string;
  core_functionality?: string[];
  key_modules?: string[];
  architecture_notes?: string | null;
  last_active_at?: string;
  updated_at?: string;
}

function unwrapPayload(val: unknown): { parsed: unknown; text: string; rawText: string } {
  if (val === null || val === undefined) return { parsed: null, text: "", rawText: "" };
  let cur: unknown = val;
  if (typeof cur === "object" && cur !== null && "text" in cur && typeof (cur as { text: unknown }).text === "string") {
    cur = (cur as { text: string }).text;
  }

  // Unwrap single/double-encoded JSON strings and FastMCP { result: ... } envelopes
  for (let i = 0; i < 3; i++) {
    if (typeof cur === "string") {
      const t = cur.trim();
      if (t.startsWith("{") || t.startsWith("[")) {
        try {
          cur = JSON.parse(t);
          continue;
        } catch {
          break;
        }
      }
      break;
    }
    if (
      cur &&
      typeof cur === "object" &&
      !Array.isArray(cur) &&
      "result" in cur &&
      Object.keys(cur as Record<string, unknown>).length === 1
    ) {
      cur = (cur as { result: unknown }).result;
      continue;
    }
    break;
  }

  const rawText = typeof val === "string" ? val : JSON.stringify(val, null, 2);
  if (typeof cur === "string") {
    return { parsed: null, text: cur, rawText: cur };
  }
  return { parsed: cur, text: "", rawText };
}

/* ---- Parsers for bundled mcp_memory.exe markdown format ---- */
function parseRecallMarkdown(md: string): MemoryRecord[] {
  const lines = md.split(/\r?\n/);
  const items: MemoryRecord[] = [];
  let cur: MemoryRecord | null = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line || line.startsWith("###")) continue;

    // Header: 🚨 [CRITICAL MISTAKE TO AVOID] (Category: database | Learned in: db-connector)
    const hdr = line.match(/^(?:[^\w[]+\s*)?\[([^\]]+)\](?:\s*\(([^)]+)\))?/);
    if (hdr) {
      if (cur) items.push(cur);
      const badge = hdr[1].toUpperCase();
      const meta = hdr[2] ?? "";
      const catMatch = meta.match(/Category:\s*([^|)]+)/i);
      const projMatch = meta.match(/Learned in:\s*([^|)]+)/i);
      const severity = badge.includes("CRITICAL") ? 3 : badge.includes("WARN") || badge.includes("MISTAKE") ? 2 : 1;
      const memory_type = badge.includes("MISTAKE")
        ? "mistake"
        : badge.includes("RULE")
        ? "rule"
        : badge.includes("SOLUTION")
        ? "solution"
        : badge.includes("PROJECT")
        ? "project_fact"
        : "episode";
      cur = {
        memory_type,
        severity,
        category: catMatch ? catMatch[1].trim() : "general",
        project_name: projMatch ? projMatch[1].trim() : null,
      };
      continue;
    }

    if (!cur) continue;
    const trig = line.match(/^-\s*\*\*Trigger Context:\*\*\s*(.*)$/i);
    if (trig) {
      cur.trigger_pattern = trig[1].trim();
      continue;
    }
    const ins = line.match(/^-\s*\*\*Insight:\*\*\s*(.*)$/i);
    if (ins) {
      cur.content = ins[1].trim();
      continue;
    }
    const fix = line.match(/^-\s*\*\*What To Do Instead:\*\*\s*(.*)$/i);
    if (fix) {
      cur.correction = fix[1].trim();
      continue;
    }
    // Continuation lines append to last populated field
    if (cur.correction) cur.correction += ` ${line}`;
    else if (cur.content) cur.content += ` ${line}`;
    else if (cur.trigger_pattern) cur.trigger_pattern += ` ${line}`;
  }
  if (cur) items.push(cur);
  return items;
}

function parseStylesMarkdown(md: string): StyleRecord[] {
  const lines = md.split(/\r?\n/);
  const styles: StyleRecord[] = [];

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line.startsWith("- **")) continue;
    // - **aspect** (Confidence: 100%): preferred | Avoid: `avoid`
    const m = line.match(/^-\s*\*\*([^*]+)\*\*\s*(?:\(Confidence:\s*(\d+)%\))?:\s*(.*)$/i);
    if (!m) continue;
    const aspect = m[1].trim();
    const confidence = m[2] ? Number(m[2]) / 100 : undefined;
    const rest = m[3].trim();
    const avoidSplit = rest.split(/\s*\|\s*Avoid:\s*/i);
    const preferred = avoidSplit[0].trim();
    const avoidRaw = avoidSplit[1]?.trim() ?? "";
    const avoid = avoidRaw.replace(/^`/, "").replace(/`$/, "").trim() || null;

    styles.push({
      id: `${aspect}-${styles.length}`,
      category: "preferences",
      aspect,
      preferred_pattern: preferred,
      avoid_pattern: avoid,
      confidence,
    });
  }
  return styles;
}

function parseProjectsMarkdown(md: string): ProjectRecord[] {
  const blocks = md.split(/\r?\n(?=####\s+)/);
  const projects: ProjectRecord[] = [];

  for (const block of blocks) {
    const trimmed = block.trim();
    if (!trimmed.startsWith("####")) continue;
    const lines = trimmed.split(/\r?\n/);
    const header = lines[0].replace(/^####\s*/, "").replace(/^[^\w]+/, "").trim();
    const hm = header.match(/^(.*?)\s*\(Last Active:\s*([^)]+)\)\s*$/i);
    const name = hm ? hm[1].trim() : header;
    const last_active_at = hm ? hm[2].trim() : undefined;

    const proj: ProjectRecord = { id: name, name, last_active_at, tech_stack: [], core_functionality: [] };
    for (let i = 1; i < lines.length; i++) {
      const l = lines[i].trim();
      if (!l) continue;
      const kv = l.match(/^-\s*\*\*([^*:]+):\*\*\s*(.*)$/);
      if (!kv) continue;
      const key = kv[1].trim().toLowerCase();
      const val = kv[2].trim();
      if (key.includes("stack")) {
        proj.tech_stack = val.split(/,\s*/).map((s) => s.trim()).filter(Boolean);
      } else if (key.includes("summary")) {
        proj.summary = val;
      } else if (key.includes("feature") || key.includes("capabilit")) {
        proj.core_functionality = val.split(/,\s*/).map((s) => s.trim()).filter(Boolean);
      } else if (key.includes("module")) {
        proj.key_modules = val.split(/,\s*/).map((s) => s.trim()).filter(Boolean);
      } else if (key.includes("arch")) {
        proj.architecture_notes = val;
      } else if (key.includes("path") || key.includes("root")) {
        proj.root_path = val;
      }
    }
    projects.push(proj);
  }
  return projects;
}

function humanizeLabel(s?: string): string {
  if (!s) return "";
  return s
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function fmtRelative(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  const diffMin = Math.floor((Date.now() - d.getTime()) / 60000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay}d ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function pct(v?: number): string {
  if (typeof v !== "number" || isNaN(v)) return "";
  return `${Math.round(v * 100)}%`;
}

function RawToggle({ raw, onToggle }: { raw: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className="wb-ease inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11px] cursor-pointer hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
      style={{ color: "var(--text-muted)" }}
    >
      <Code2 size={11} />
      {raw ? "Readable view" : "Raw JSON"}
    </button>
  );
}

/* ---- Structured Recall Results ---- */
function RecallList({ payload, text, rawText }: { payload: unknown; text: string; rawText: string }) {
  const obj = payload && typeof payload === "object" && !Array.isArray(payload)
    ? (payload as Record<string, unknown>)
    : null;
  const items: MemoryRecord[] = Array.isArray(payload)
    ? (payload as MemoryRecord[])
    : obj && Array.isArray(obj.items)
    ? (obj.items as MemoryRecord[])
    : text
    ? parseRecallMarkdown(text)
    : [];
  const notice = typeof obj?.notice === "string" ? obj.notice : null;

  if (!items.length) {
    if (rawText && !obj && !/no (relevant )?memor/i.test(text)) {
      return (
        <pre className="font-mono whitespace-pre-wrap break-words text-[12px] leading-[1.65]" style={{ color: "var(--text-primary)" }}>
          {text || rawText}
        </pre>
      );
    }
    return (
      <EmptyState
        icon={<Search size={22} />}
        title="No matching memories"
        description="Try broader keywords or a different technical term."
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between text-[11.5px]" style={{ color: "var(--text-muted)" }}>
        <span className="tabular-nums">{items.length} result{items.length === 1 ? "" : "s"}</span>
        {notice && <span className="truncate ml-4">{notice}</span>}
      </div>

      <div className="divide-y rounded-[6px] border" style={{ borderColor: "var(--border-hairline)" }}>
        {items.map((m, i) => {
          const sev = m.severity ?? 1;
          const isCrit = sev >= 3;
          const isWarn = sev === 2;
          const typeTone: TagTone =
            m.memory_type === "mistake"
              ? "red"
              : m.memory_type === "rule"
              ? "amber"
              : m.memory_type === "solution"
              ? "green"
              : "neutral";

          return (
            <div
              key={m.id ?? i}
              className="flex flex-col gap-2 px-4 py-3.5"
              style={{ borderColor: "var(--border-hairline)" }}
            >
              {/* Header badges + metadata */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {m.memory_type && (
                    <Tag tone={typeTone}>
                      {isCrit && <AlertTriangle size={10} />}
                      {humanizeLabel(m.memory_type)}
                    </Tag>
                  )}
                  {m.category && m.category !== "general" && (
                    <Tag tone="neutral">{humanizeLabel(m.category)}</Tag>
                  )}
                  <Tag tone={m.project_name ? "blue" : "neutral"}>
                    {m.project_name || "global"}
                  </Tag>
                  {m.status && m.status !== "active" && (
                    <Tag tone="amber">{m.status}</Tag>
                  )}
                </div>

                <div
                  className="flex items-center gap-2.5 font-mono tabular-nums text-[10.5px]"
                  style={{ color: "var(--text-muted)" }}
                >
                  {isCrit && <span style={{ color: "var(--led-red)" }}>critical</span>}
                  {isWarn && <span style={{ color: "var(--led-amber)" }}>warning</span>}
                  {typeof m.confidence === "number" && (
                    <span>{pct(m.confidence)}</span>
                  )}
                  {typeof m.times_triggered === "number" && m.times_triggered > 0 && (
                    <span>{m.times_triggered}× hit</span>
                  )}
                  {m.updated_at && <span>{fmtRelative(m.updated_at)}</span>}
                </div>
              </div>

              {/* Trigger pattern */}
              {m.trigger_pattern && (
                <div className="text-[13px] font-medium leading-[1.4]">
                  {m.trigger_pattern}
                </div>
              )}

              {/* Content */}
              {m.content && (
                <p
                  className="text-[12.5px] leading-[1.6] max-w-[74ch]"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {m.content}
                </p>
              )}

              {/* Correction guardrail */}
              {m.correction && (
                <div
                  className="mt-0.5 flex items-start gap-2 rounded-[5px] px-3 py-2 text-[12px] leading-[1.55]"
                  style={{
                    background: "var(--led-green-soft)",
                    borderLeft: "2px solid var(--led-green)",
                    color: "var(--text-primary)",
                  }}
                >
                  <Check size={13} className="mt-[2px] shrink-0" style={{ color: "var(--led-green)" }} />
                  <div>
                    <span className="font-medium" style={{ color: "var(--led-green)" }}>
                      Do instead:{" "}
                    </span>
                    {m.correction}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ---- Structured Style Profile (grouped by category) ---- */
function StyleProfileList({
  payload,
  text,
  rawText,
  filter,
}: {
  payload: unknown;
  text: string;
  rawText: string;
  filter: string;
}) {
  const obj = payload && typeof payload === "object" && !Array.isArray(payload)
    ? (payload as Record<string, unknown>)
    : null;
  const allStyles: StyleRecord[] = Array.isArray(payload)
    ? (payload as StyleRecord[])
    : obj && Array.isArray(obj.styles)
    ? (obj.styles as StyleRecord[])
    : text
    ? parseStylesMarkdown(text)
    : [];

  const q = filter.trim().toLowerCase();
  const styles = useMemo(
    () =>
      q
        ? allStyles.filter(
            (s) =>
              (s.aspect ?? "").toLowerCase().includes(q) ||
              (s.preferred_pattern ?? "").toLowerCase().includes(q) ||
              (s.avoid_pattern ?? "").toLowerCase().includes(q) ||
              (s.category ?? "").toLowerCase().includes(q) ||
              (s.project_name ?? "").toLowerCase().includes(q)
          )
        : allStyles,
    [allStyles, q]
  );

  const grouped = useMemo(() => {
    const map = new Map<string, StyleRecord[]>();
    for (const s of styles) {
      const cat = s.category || "code_style";
      const list = map.get(cat) ?? [];
      list.push(s);
      map.set(cat, list);
    }
    return Array.from(map.entries());
  }, [styles]);

  if (!allStyles.length) {
    if (rawText && !obj) {
      return (
        <pre className="font-mono whitespace-pre-wrap break-words text-[12px] leading-[1.65]">
          {rawText}
        </pre>
      );
    }
    return (
      <EmptyState
        icon={<Sparkles size={22} />}
        title="No learned style preferences yet"
        description="As you correct or instruct agents across tasks, your preferences will appear here."
      />
    );
  }

  if (!styles.length) {
    return (
      <EmptyState
        icon={<Search size={20} />}
        title="No matching preferences"
        description={`Nothing matches “${filter}”.`}
      />
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {grouped.map(([category, items]) => (
        <section key={category}>
          <div className="mb-2 flex items-center justify-between">
            <SectionLabel>{humanizeLabel(category)}</SectionLabel>
            <span className="font-mono tabular-nums text-[10.5px]" style={{ color: "var(--text-muted)" }}>
              {items.length}
            </span>
          </div>

          <div className="border-t" style={{ borderColor: "var(--border-hairline)" }}>
            {items.map((s, i) => (
              <div
                key={s.id ?? i}
                className="grid gap-3 border-b py-3 sm:grid-cols-[190px_1fr] items-start"
                style={{ borderColor: "var(--border-hairline)" }}
              >
                {/* Aspect + meta */}
                <div className="flex flex-col gap-1 min-w-0">
                  <span className="text-[12.5px] font-medium truncate">
                    {humanizeLabel(s.aspect)}
                  </span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Tag tone={s.source === "explicit" ? "accent" : "neutral"}>
                      {s.source || "implicit"}
                    </Tag>
                    {s.project_name && <Tag tone="blue">{s.project_name}</Tag>}
                  </div>
                </div>

                {/* Prefer / Avoid */}
                <div className="flex flex-col gap-1.5 min-w-0">
                  {s.preferred_pattern && (
                    <div className="flex items-start gap-2 text-[12.5px] leading-[1.55]">
                      <Check size={13} className="mt-[3px] shrink-0" style={{ color: "var(--led-green)" }} />
                      <span className="min-w-0 break-words">{s.preferred_pattern}</span>
                    </div>
                  )}
                  {s.avoid_pattern && (
                    <div
                      className="flex items-start gap-2 text-[12px] leading-[1.55]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      <X size={13} className="mt-[3px] shrink-0" style={{ color: "var(--led-red)" }} />
                      <span className="min-w-0 break-words">
                        <span style={{ color: "var(--led-red)" }}>Avoid: </span>
                        {s.avoid_pattern}
                      </span>
                    </div>
                  )}
                  <div
                    className="flex items-center gap-3 pt-0.5 font-mono tabular-nums text-[10.5px]"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {typeof s.confidence === "number" && (
                      <span>{pct(s.confidence)} confidence</span>
                    )}
                    {typeof s.evidence_count === "number" && (
                      <span>{s.evidence_count} observation{s.evidence_count === 1 ? "" : "s"}</span>
                    )}
                    {s.updated_at && <span>{fmtRelative(s.updated_at)}</span>}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

/* ---- Structured Known Projects (expandable hairline catalog) ---- */
function ProjectsList({
  payload,
  text,
  rawText,
  filter,
}: {
  payload: unknown;
  text: string;
  rawText: string;
  filter: string;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const obj = payload && typeof payload === "object" && !Array.isArray(payload)
    ? (payload as Record<string, unknown>)
    : null;
  const allProjects: ProjectRecord[] = Array.isArray(payload)
    ? (payload as ProjectRecord[])
    : obj && Array.isArray(obj.projects)
    ? (obj.projects as ProjectRecord[])
    : text
    ? parseProjectsMarkdown(text)
    : [];

  const q = filter.trim().toLowerCase();
  const projects = useMemo(
    () =>
      q
        ? allProjects.filter(
            (p) =>
              (p.name ?? "").toLowerCase().includes(q) ||
              (p.summary ?? "").toLowerCase().includes(q) ||
              (p.tech_stack ?? []).some((t) => t.toLowerCase().includes(q)) ||
              (p.root_path ?? "").toLowerCase().includes(q)
          )
        : allProjects,
    [allProjects, q]
  );

  function toggle(key: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  if (!allProjects.length) {
    if (rawText && !obj) {
      return (
        <pre className="font-mono whitespace-pre-wrap break-words text-[12px] leading-[1.65]">
          {rawText}
        </pre>
      );
    }
    return (
      <EmptyState
        icon={<FolderKanban size={22} />}
        title="No known projects yet"
        description="Projects indexed or recorded by agents will show up in this catalog."
      />
    );
  }

  if (!projects.length) {
    return (
      <EmptyState
        icon={<Search size={20} />}
        title="No matching projects"
        description={`Nothing matches “${filter}”.`}
      />
    );
  }

  return (
    <div className="border-t" style={{ borderColor: "var(--border-hairline)" }}>
      {projects.map((p, i) => {
        const key = p.id ?? p.name ?? String(i);
        const isOpen = expanded.has(key);
        const stack = p.tech_stack ?? [];
        const features = p.core_functionality ?? [];
        const modules = p.key_modules ?? [];
        const hasDetails = Boolean(features.length || modules.length || p.architecture_notes || p.root_path);

        return (
          <div key={key} className="border-b" style={{ borderColor: "var(--border-hairline)" }}>
            <button
              type="button"
              onClick={() => hasDetails && toggle(key)}
              className={cn(
                "wb-ease flex w-full items-start gap-2.5 py-3.5 text-left",
                hasDetails && "cursor-pointer hover:bg-[var(--bg-hover)] px-2 -mx-2 rounded-[5px]"
              )}
            >
              <span className="mt-[3px] w-[14px] shrink-0" style={{ color: "var(--text-muted)" }}>
                {hasDetails ? (
                  isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />
                ) : (
                  <StatusDot state="stopped" size={5} className="ml-1" />
                )}
              </span>
              <div className="min-w-0 flex-1 flex flex-col gap-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[13px] font-semibold">{p.name ?? p.id ?? "Untitled"}</span>
                  <span className="font-mono tabular-nums text-[10.5px]" style={{ color: "var(--text-muted)" }}>
                    {fmtRelative(p.last_active_at ?? p.updated_at)}
                  </span>
                </div>
                {p.summary && (
                  <p
                    className={cn("text-[12px] leading-[1.55] max-w-[76ch]", !isOpen && "line-clamp-2")}
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {p.summary}
                  </p>
                )}
                {stack.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {stack.slice(0, isOpen ? 30 : 8).map((t) => (
                      <Tag key={t} tone="neutral">
                        {t}
                      </Tag>
                    ))}
                    {!isOpen && stack.length > 8 && (
                      <Tag tone="neutral">+{stack.length - 8}</Tag>
                    )}
                  </div>
                )}
              </div>
            </button>

            {isOpen && (
              <div
                className="mb-3 ml-6 flex flex-col gap-3 rounded-[6px] border px-4 py-3 text-[12px]"
                style={{
                  background: "var(--bg-subtle)",
                  borderColor: "var(--border-hairline)",
                }}
              >
                {p.root_path && (
                  <div className="flex items-start gap-2">
                    <Folder size={12} className="mt-[2px] shrink-0" style={{ color: "var(--text-muted)" }} />
                    <code className="text-[11.5px] break-all" style={{ color: "var(--text-secondary)" }}>
                      {p.root_path}
                    </code>
                  </div>
                )}

                {features.length > 0 && (
                  <div>
                    <SectionLabel className="mb-1.5">Capabilities</SectionLabel>
                    <ul className="m-0 list-disc pl-4 space-y-0.5" style={{ color: "var(--text-secondary)" }}>
                      {features.map((f, fi) => (
                        <li key={fi}>{f}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {modules.length > 0 && (
                  <div>
                    <SectionLabel className="mb-1.5">Key modules</SectionLabel>
                    <div className="flex flex-wrap gap-1">
                      {modules.map((m) => (
                        <code
                          key={m}
                          className="rounded border px-1.5 py-0.5 text-[11px]"
                          style={{
                            background: "var(--bg-canvas)",
                            borderColor: "var(--border-hairline)",
                            color: "var(--text-primary)",
                          }}
                        >
                          {m}
                        </code>
                      ))}
                    </div>
                  </div>
                )}

                {p.architecture_notes && (
                  <div>
                    <SectionLabel className="mb-1">Architecture notes</SectionLabel>
                    <div className="flex items-start gap-2 leading-[1.55]" style={{ color: "var(--text-secondary)" }}>
                      <Info size={12} className="mt-[3px] shrink-0" style={{ color: "var(--led-blue)" }} />
                      <p className="m-0 whitespace-pre-wrap">{p.architecture_notes}</p>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

/**
 * Memory Engine screen — human-readable structured views for Recall, Style Profile,
 * and Known Projects, with an optional Raw JSON toggle for inspection.
 */
export function MemoryScreen({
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
  const running = status.status === "running";
  const [tab, setTab] = useState<"recall" | "style" | "projects">("recall");
  const [showRaw, setShowRaw] = useState(false);

  const [query, setQuery] = useState("");
  const [recallRaw, setRecallRaw] = useState<string>("");
  const [recallErr, setRecallErr] = useState<string | null>(null);
  const [recallBusy, setRecallBusy] = useState(false);

  const [styleRaw, setStyleRaw] = useState<string>("");
  const [styleFilter, setStyleFilter] = useState("");
  const [styleErr, setStyleErr] = useState<string | null>(null);
  const [styleBusy, setStyleBusy] = useState(false);

  const [projRaw, setProjRaw] = useState<string>("");
  const [projFilter, setProjFilter] = useState("");
  const [projErr, setProjErr] = useState<string | null>(null);
  const [projBusy, setProjBusy] = useState(false);

  const fetchStyle = useCallback(async () => {
    if (!running) return;
    setStyleBusy(true);
    setStyleErr(null);
    try {
      const res = await memoryGetStyleProfile();
      setStyleRaw(typeof res === "string" ? res : JSON.stringify(res, null, 2));
    } catch (e) {
      setStyleErr(String(e));
    } finally {
      setStyleBusy(false);
    }
  }, [running]);

  const fetchProjects = useCallback(async () => {
    if (!running) return;
    setProjBusy(true);
    setProjErr(null);
    try {
      const res = await memoryListProjects();
      setProjRaw(typeof res === "string" ? res : JSON.stringify(res, null, 2));
    } catch (e) {
      setProjErr(String(e));
    } finally {
      setProjBusy(false);
    }
  }, [running]);

  useEffect(() => {
    if (running) {
      fetchStyle();
      fetchProjects();
    }
  }, [running, fetchStyle, fetchProjects]);

  async function runRecall() {
    if (!query.trim()) return;
    setRecallBusy(true);
    setRecallErr(null);
    try {
      const res = await memoryRecall(query.trim());
      setRecallRaw(typeof res === "string" ? res : JSON.stringify(res, null, 2));
    } catch (e) {
      setRecallErr(String(e));
    } finally {
      setRecallBusy(false);
    }
  }

  const recallData = useMemo(() => unwrapPayload(recallRaw), [recallRaw]);
  const styleData = useMemo(() => unwrapPayload(styleRaw), [styleRaw]);
  const projData = useMemo(() => unwrapPayload(projRaw), [projRaw]);

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <EngineHeaderBar
        title="Memory Engine"
        status={status}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
      />

      {!running ? (
        <EmptyState
          icon={<Brain size={28} />}
          title="Memory Engine is stopped"
          description="Start the engine in the top bar to recall past mistakes, guardrails, developer style, and known projects."
        />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {/* Sub-view bar */}
          <div
            className="flex h-[38px] shrink-0 items-center justify-between border-b px-4"
            style={{ borderColor: "var(--border-hairline)", background: "var(--bg-subtle)" }}
          >
            <div className="flex items-center gap-1">
              {(
                [
                  ["recall", "Recall", <Search size={12} />],
                  ["style", "Style Profile", <Sparkles size={12} />],
                  ["projects", "Projects", <FolderKanban size={12} />],
                ] as const
              ).map(([id, label, icon]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setTab(id)}
                  className={cn("wb-ease inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-1 text-[12px] font-medium cursor-pointer")}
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

            <div className="flex items-center gap-2">
              <RawToggle raw={showRaw} onToggle={() => setShowRaw((v) => !v)} />
              {tab === "style" && (
                <Button variant="ghost" size="xs" icon={<RotateCw size={11} />} loading={styleBusy} onClick={fetchStyle}>
                  Refresh
                </Button>
              )}
              {tab === "projects" && (
                <Button variant="ghost" size="xs" icon={<RotateCw size={11} />} loading={projBusy} onClick={fetchProjects}>
                  Refresh
                </Button>
              )}
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
            <div className="mx-auto max-w-[820px]">
              {/* RECALL */}
              {tab === "recall" && (
                <div className="flex flex-col gap-5">
                  <div
                    className="wb-ease flex h-[44px] items-center gap-2.5 rounded-[8px] border px-3.5 focus-within:border-[var(--accent)]"
                    style={{
                      background: "var(--bg-elevated)",
                      borderColor: "var(--border-strong)",
                    }}
                  >
                    <Search size={15} style={{ color: "var(--text-muted)" }} />
                    <input
                      aria-label="Search memory"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") runRecall();
                      }}
                      placeholder="Ask memory: “oracle cursor”, “subprocess timeout”, “css rule”…"
                      className="w-full bg-transparent text-[13px] outline-none placeholder:text-[var(--text-muted)]"
                    />
                    <Button
                      size="xs"
                      variant="primary"
                      loading={recallBusy}
                      disabled={!query.trim()}
                      icon={<CornerDownLeft size={11} />}
                      onClick={runRecall}
                    >
                      Recall
                    </Button>
                  </div>

                  {recallErr && <InlineAlert tone="error" title={recallErr} />}
                  {recallBusy ? (
                    <div className="flex items-center justify-center gap-2 py-12 text-[12px]" style={{ color: "var(--text-muted)" }}>
                      <Spinner /> Searching episodic memory…
                    </div>
                  ) : !recallRaw ? (
                    !recallErr && (
                      <div className="py-10 text-center text-[12px]" style={{ color: "var(--text-muted)" }}>
                        Search across recorded mistakes, lessons learned, and project facts.
                      </div>
                    )
                  ) : showRaw ? (
                    <pre className="font-mono whitespace-pre-wrap break-words text-[11.5px] leading-[1.6] rounded-[6px] border p-4" style={{ background: "var(--bg-subtle)", borderColor: "var(--border-hairline)" }}>
                      {recallData.rawText}
                    </pre>
                  ) : (
                    <RecallList payload={recallData.parsed} text={recallData.text} rawText={recallData.rawText} />
                  )}
                </div>
              )}

              {/* STYLE PROFILE */}
              {tab === "style" && (
                <div className="flex flex-col gap-4">
                  <div className="flex items-center justify-between gap-3">
                    <Input
                      prefixIcon={<Search size={12} />}
                      value={styleFilter}
                      onChange={(e) => setStyleFilter(e.target.value)}
                      placeholder="Filter style preferences…"
                      className="max-w-[280px]"
                    />
                  </div>
                  {styleErr && <InlineAlert tone="error" title={styleErr} />}
                  {styleBusy ? (
                    <div className="flex items-center justify-center gap-2 py-12 text-[12px]" style={{ color: "var(--text-muted)" }}>
                      <Spinner /> Loading style profile…
                    </div>
                  ) : showRaw ? (
                    <pre className="font-mono whitespace-pre-wrap break-words text-[11.5px] leading-[1.6] rounded-[6px] border p-4" style={{ background: "var(--bg-subtle)", borderColor: "var(--border-hairline)" }}>
                      {styleData.rawText}
                    </pre>
                  ) : (
                    <StyleProfileList
                      payload={styleData.parsed}
                      text={styleData.text}
                      rawText={styleData.rawText}
                      filter={styleFilter}
                    />
                  )}
                </div>
              )}

              {/* PROJECTS */}
              {tab === "projects" && (
                <div className="flex flex-col gap-4">
                  <div className="flex items-center justify-between gap-3">
                    <Input
                      prefixIcon={<Search size={12} />}
                      value={projFilter}
                      onChange={(e) => setProjFilter(e.target.value)}
                      placeholder="Filter projects or tech stack…"
                      className="max-w-[280px]"
                    />
                  </div>
                  {projErr && <InlineAlert tone="error" title={projErr} />}
                  {projBusy ? (
                    <div className="flex items-center justify-center gap-2 py-12 text-[12px]" style={{ color: "var(--text-muted)" }}>
                      <Spinner /> Loading known projects…
                    </div>
                  ) : showRaw ? (
                    <pre className="font-mono whitespace-pre-wrap break-words text-[11.5px] leading-[1.6] rounded-[6px] border p-4" style={{ background: "var(--bg-subtle)", borderColor: "var(--border-hairline)" }}>
                      {projData.rawText}
                    </pre>
                  ) : (
                    <ProjectsList
                      payload={projData.parsed}
                      text={projData.text}
                      rawText={projData.rawText}
                      filter={projFilter}
                    />
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
