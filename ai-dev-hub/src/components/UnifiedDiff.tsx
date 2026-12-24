/**
 * Renders a GitLab unified diff with crisp Graphite Workbench colors and line markers.
 */
export function UnifiedDiff({ diff }: { diff: string }) {
  if (!diff || !diff.trim()) {
    return (
      <div className="px-4 py-3 text-[11.5px]" style={{ color: "var(--text-muted)" }}>
        No text diff (binary file or no textual changes).
      </div>
    );
  }

  const lines = diff.split("\n");

  return (
    <pre
      className="font-mono m-0 overflow-x-auto text-[11.5px] leading-[1.6]"
      style={{ background: "var(--bg-canvas)" }}
    >
      {lines.map((line, i) => {
        const isHunk = line.startsWith("@@");
        const isMeta = line.startsWith("+++") || line.startsWith("---");
        const isAdd = !isMeta && line.startsWith("+");
        const isDel = !isMeta && line.startsWith("-");

        return (
          <div
            key={i}
            className="flex whitespace-pre px-3"
            style={{
              background: isHunk
                ? "var(--bg-subtle)"
                : isAdd
                ? "var(--diff-add-bg)"
                : isDel
                ? "var(--diff-del-bg)"
                : undefined,
              color: isHunk || isMeta
                ? "var(--text-muted)"
                : isAdd
                ? "var(--diff-add-fg)"
                : isDel
                ? "var(--diff-del-fg)"
                : "var(--text-primary)",
            }}
          >
            <span
              className="mr-3 w-[34px] shrink-0 select-none text-right tabular-nums opacity-40"
            >
              {i + 1}
            </span>
            <span>{line || " "}</span>
          </div>
        );
      })}
    </pre>
  );
}
