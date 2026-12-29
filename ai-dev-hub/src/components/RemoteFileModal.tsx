import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RotateCw, Save, Terminal, X, FileWarning, FileText } from "lucide-react";
import { RemoteFileContent, rhelReadFile, rhelWriteFile } from "../api/backend";
import { Button, InlineAlert, Spinner, Tag } from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

function fmtSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

interface Props {
  open: boolean;
  alias: string;
  path: string;
  onClose: () => void;
  onOpenInTerminal: (path: string, useSudo?: boolean) => void;
  onSaved?: (path: string) => void;
}

/**
 * MobaXterm-style remote file viewer and editor modal.
 * Reads/writes via native `russh` stdin/stdout streaming (preserves perms/SELinux).
 */
export function RemoteFileModal({
  open,
  alias,
  path,
  onClose,
  onOpenInTerminal,
  onSaved,
}: Props) {
  const { toast, confirm } = useOverlay();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [meta, setMeta] = useState<RemoteFileContent | null>(null);
  const [text, setText] = useState("");
  const [savedText, setSavedText] = useState("");
  const gutterRef = useRef<HTMLPreElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const dirty = !meta?.is_binary && !meta?.tail_mode && text !== savedText;
  const readOnly = Boolean(meta?.is_binary || meta?.tail_mode);

  const lineEnding = useMemo(() => {
    if (text.includes("\r\n")) return "CRLF";
    return "LF";
  }, [text]);

  const lineCount = useMemo(() => {
    if (!text) return 1;
    let n = 1;
    for (let i = 0; i < text.length; i++) {
      if (text.charCodeAt(i) === 10) n++;
    }
    return n;
  }, [text]);

  const lineNumbers = useMemo(() => {
    const out: string[] = new Array(lineCount);
    for (let i = 0; i < lineCount; i++) out[i] = String(i + 1);
    return out.join("\n");
  }, [lineCount]);

  const loadFile = useCallback(async () => {
    if (!open || !alias || !path) return;
    setLoading(true);
    setErr(null);
    try {
      const res = await rhelReadFile(alias, path);
      setMeta(res);
      setText(res.content);
      setSavedText(res.content);
    } catch (e) {
      setErr(String(e));
    } finally {
      setLoading(false);
    }
  }, [open, alias, path]);

  useEffect(() => {
    if (open) {
      setMeta(null);
      setText("");
      setSavedText("");
      loadFile();
    }
  }, [open, loadFile]);

  const handleSave = useCallback(async () => {
    if (readOnly || saving || !dirty) return;
    setSaving(true);
    setErr(null);
    try {
      const written = await rhelWriteFile(alias, path, text);
      setSavedText(text);
      setMeta((m) => (m ? { ...m, size: written } : m));
      toast.success(`Saved ${path.split("/").pop() || path}`);
      onSaved?.(path);
    } catch (e) {
      setErr(String(e));
    } finally {
      setSaving(false);
    }
  }, [readOnly, saving, dirty, alias, path, text, toast, onSaved]);

  const handleAttemptClose = useCallback(async () => {
    if (dirty) {
      const ok = await confirm({
        title: "Discard unsaved changes?",
        body: `You have unsaved edits in ${path}.`,
        confirmText: "Discard",
        danger: true,
      });
      if (!ok) return;
    }
    onClose();
  }, [dirty, confirm, path, onClose]);

  // Esc closes (with dirty check); Ctrl+S saves
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && (e.key === "s" || e.key === "S")) {
        e.preventDefault();
        handleSave();
      } else if (e.key === "Escape") {
        e.preventDefault();
        handleAttemptClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, handleSave, handleAttemptClose]);

  function handleEditorKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Tab" && !readOnly) {
      e.preventDefault();
      const el = e.currentTarget;
      const start = el.selectionStart;
      const end = el.selectionEnd;
      const next = text.slice(0, start) + "  " + text.slice(end);
      setText(next);
      requestAnimationFrame(() => {
        el.selectionStart = el.selectionEnd = start + 2;
      });
    }
  }

  function handleScroll(e: React.UIEvent<HTMLTextAreaElement>) {
    if (gutterRef.current) {
      gutterRef.current.scrollTop = e.currentTarget.scrollTop;
    }
  }

  if (!open) return null;
  const fileName = path.split("/").pop() || path;
  const isPermError = err != null && /permission denied/i.test(err);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: "rgba(0, 0, 0, 0.55)" }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) handleAttemptClose();
      }}
    >
      <div
        className="flex h-[84vh] w-[90vw] max-w-[1120px] flex-col overflow-hidden rounded-[8px] border shadow-2xl"
        style={{ background: "var(--bg-elevated)", borderColor: "var(--border-strong)" }}
      >
        {/* Header */}
        <div
          className="flex h-[44px] shrink-0 items-center justify-between gap-3 border-b px-3.5"
          style={{ background: "var(--bg-subtle)", borderColor: "var(--border-hairline)" }}
        >
          <div className="flex min-w-0 items-center gap-2">
            <FileText size={14} style={{ color: "var(--text-secondary)" }} />
            <span className="font-mono text-[12.5px] font-semibold truncate">{fileName}</span>
            <Tag tone="neutral">{alias}</Tag>
            {dirty && <Tag tone="amber">Modified</Tag>}
            {meta?.tail_mode && <Tag tone="neutral">Read-only tail</Tag>}
            {meta?.is_binary && <Tag tone="amber">Binary</Tag>}
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <Button
              size="xs"
              variant="ghost"
              icon={<Terminal size={11} />}
              onClick={() => onOpenInTerminal(path, isPermError)}
              title={isPermError ? "Open with sudo vi in terminal" : "Open with vi in terminal"}
            >
              {isPermError ? "Open with sudo vi" : "Open in vi"}
            </Button>
            <Button
              size="xs"
              variant="ghost"
              icon={<RotateCw size={11} />}
              loading={loading}
              onClick={loadFile}
              title="Reload from server"
            >
              Reload
            </Button>
            {!readOnly && (
              <Button
                size="xs"
                variant="primary"
                icon={<Save size={11} />}
                loading={saving}
                disabled={!dirty || loading}
                onClick={handleSave}
                title="Save (Ctrl+S)"
              >
                Save
              </Button>
            )}
            <button
              type="button"
              aria-label="Close editor"
              onClick={handleAttemptClose}
              className="ml-1 rounded p-1 hover:bg-[var(--bg-hover)] cursor-pointer"
              style={{ color: "var(--text-secondary)" }}
            >
              <X size={14} />
            </button>
          </div>
        </div>

        {/* Full path bar */}
        <div
          className="flex h-[28px] shrink-0 items-center justify-between border-b px-3.5 font-mono text-[11px]"
          style={{
            background: "var(--bg-rail)",
            borderColor: "var(--border-hairline)",
            color: "var(--text-muted)",
          }}
        >
          <span className="truncate">{path}</span>
          {meta && (
            <span className="shrink-0 ml-3 tabular-nums">
              {fmtSize(meta.size)}
              {meta.permissions ? ` · ${meta.permissions}` : ""}
              {meta.owner ? ` · ${meta.owner}` : ""}
              {!meta.is_binary ? ` · ${lineEnding}` : ""}
            </span>
          )}
        </div>

        {/* Error / notice strip */}
        {err && (
          <div className="shrink-0 px-3.5 pt-2.5">
            <InlineAlert
              tone="error"
              title={
                isPermError
                  ? `${err} — click "Open with sudo vi" above to edit with elevated privileges.`
                  : err
              }
            />
          </div>
        )}
        {meta?.tail_mode && !err && (
          <div
            className="flex shrink-0 items-center gap-2 border-b px-3.5 py-1.5 text-[11.5px]"
            style={{
              background: "var(--led-amber-soft)",
              borderColor: "var(--border-hairline)",
              color: "var(--led-amber)",
            }}
          >
            <FileWarning size={13} />
            <span>
              File is {fmtSize(meta.size)} — showing the last 200 KB in read-only mode. Use{" "}
              <strong>Open in vi</strong> for full navigation.
            </span>
          </div>
        )}

        {/* Body */}
        <div
          className="relative flex min-h-0 flex-1 overflow-hidden"
          style={{ background: "var(--bg-canvas)" }}
        >
          {loading ? (
            <div className="flex flex-1 items-center justify-center gap-2 text-[12px]" style={{ color: "var(--text-muted)" }}>
              <Spinner size={14} /> Loading {fileName}…
            </div>
          ) : meta?.is_binary ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-[12.5px]" style={{ color: "var(--text-muted)" }}>
              <FileWarning size={24} style={{ color: "var(--led-amber)" }} />
              <div style={{ color: "var(--text-primary)" }}>Binary file cannot be edited as text</div>
              <div className="text-[11.5px]">Size: {fmtSize(meta.size)}. Open it in the terminal with xxd / file / less.</div>
            </div>
          ) : (
            <>
              <pre
                ref={gutterRef}
                aria-hidden="true"
                className="m-0 shrink-0 select-none overflow-hidden border-r px-2.5 py-3 text-right font-mono text-[12px] leading-[1.55] tabular-nums"
                style={{
                  minWidth: 46,
                  background: "var(--bg-rail)",
                  borderColor: "var(--border-hairline)",
                  color: "var(--text-muted)",
                }}
              >
                {lineNumbers}
              </pre>
              <textarea
                ref={textareaRef}
                value={text}
                readOnly={readOnly}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={handleEditorKeyDown}
                onScroll={handleScroll}
                spellCheck={false}
                autoCapitalize="off"
                autoComplete="off"
                wrap="off"
                className="min-w-0 flex-1 resize-none overflow-auto bg-transparent px-3 py-3 font-mono text-[12px] leading-[1.55] outline-none"
                style={{ color: "var(--text-primary)" }}
              />
            </>
          )}
        </div>

        {/* Footer */}
        <div
          className="flex h-[26px] shrink-0 items-center justify-between border-t px-3.5 font-mono text-[10.5px]"
          style={{
            background: "var(--bg-subtle)",
            borderColor: "var(--border-hairline)",
            color: "var(--text-muted)",
          }}
        >
          <span>{lineCount} lines · {text.length} chars</span>
          <span>{readOnly ? "Read-only" : "Ctrl+S to save · Tab = 2 spaces · Esc to close"}</span>
        </div>
      </div>
    </div>
  );
}
