import { useEffect, useState } from "react";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { Minus, Square, Copy, X } from "lucide-react";

/**
 * Custom frameless window controls (Minimize / Maximize-Restore / Close)
 * aligned to the right side of the unified 44px top header bar.
 */
export function WindowControls() {
  const [maximized, setMaximized] = useState(false);

  useEffect(() => {
    const win = getCurrentWindow();
    let active = true;
    win
      .isMaximized()
      .then((m) => {
        if (active) setMaximized(m);
      })
      .catch(() => {});

    let unlisten: (() => void) | null = null;
    win
      .onResized(() => {
        win
          .isMaximized()
          .then((m) => {
            if (active) setMaximized(m);
          })
          .catch(() => {});
      })
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});

    return () => {
      active = false;
      unlisten?.();
    };
  }, []);

  const win = getCurrentWindow();

  return (
    <div
      className="fixed top-0 right-0 z-40 flex h-[43px] items-center select-none"
      style={{ background: "transparent" }}
    >
      <div
        aria-hidden="true"
        className="mr-1 h-4 w-px"
        style={{ background: "var(--border-hairline)" }}
      />
      <button
        type="button"
        aria-label="Minimize window"
        title="Minimize"
        onClick={() => win.minimize().catch(() => {})}
        className="wb-ease flex h-full w-[40px] items-center justify-center cursor-pointer hover:bg-[var(--bg-hover)]"
        style={{ color: "var(--text-secondary)" }}
      >
        <Minus size={13} strokeWidth={1.75} />
      </button>
      <button
        type="button"
        aria-label={maximized ? "Restore window" : "Maximize window"}
        title={maximized ? "Restore" : "Maximize"}
        onClick={() => win.toggleMaximize().catch(() => {})}
        className="wb-ease flex h-full w-[40px] items-center justify-center cursor-pointer hover:bg-[var(--bg-hover)]"
        style={{ color: "var(--text-secondary)" }}
      >
        {maximized ? (
          <Copy size={11} strokeWidth={1.75} />
        ) : (
          <Square size={11} strokeWidth={1.75} />
        )}
      </button>
      <button
        type="button"
        aria-label="Close window"
        title="Close"
        onClick={() => win.close().catch(() => {})}
        className="wb-ease flex h-full w-[42px] items-center justify-center cursor-pointer hover:bg-[#e81123] hover:text-white"
        style={{ color: "var(--text-secondary)" }}
      >
        <X size={14} strokeWidth={1.75} />
      </button>
    </div>
  );
}
