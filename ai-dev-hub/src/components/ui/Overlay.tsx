import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { X, AlertTriangle, CheckCircle2, AlertCircle, Info } from "lucide-react";
import { Button } from "./primitives";

/* ---- Toast system ---- */
type ToastTone = "success" | "error" | "warning" | "info";
interface ToastItem {
  id: number;
  tone: ToastTone;
  text: string;
}

interface ToastApi {
  success: (text: string) => void;
  error: (text: string) => void;
  warning: (text: string) => void;
  info: (text: string) => void;
}

/* ---- Confirm dialog system ---- */
interface ConfirmOptions {
  title: string;
  body: React.ReactNode;
  confirmText?: string;
  cancelText?: string;
  danger?: boolean;
}

interface OverlayContextValue {
  toast: ToastApi;
  confirm: (opts: ConfirmOptions) => Promise<boolean>;
}

const OverlayContext = createContext<OverlayContextValue | null>(null);

let nextToastId = 1;

export function OverlayProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [confirmState, setConfirmState] = useState<{
    opts: ConfirmOptions;
    resolve: (ok: boolean) => void;
  } | null>(null);

  const pushToast = useCallback((tone: ToastTone, text: string) => {
    const id = nextToastId++;
    setToasts((prev) => [...prev.slice(-4), { id, tone, text }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3400);
  }, []);

  const toast: ToastApi = {
    success: useCallback((t: string) => pushToast("success", t), [pushToast]),
    error: useCallback((t: string) => pushToast("error", t), [pushToast]),
    warning: useCallback((t: string) => pushToast("warning", t), [pushToast]),
    info: useCallback((t: string) => pushToast("info", t), [pushToast]),
  };

  const confirm = useCallback((opts: ConfirmOptions) => {
    return new Promise<boolean>((resolve) => {
      setConfirmState({ opts, resolve });
    });
  }, []);

  const closeConfirm = (ok: boolean) => {
    if (confirmState) {
      confirmState.resolve(ok);
      setConfirmState(null);
    }
  };

  useEffect(() => {
    if (!confirmState) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        closeConfirm(false);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  return (
    <OverlayContext.Provider value={{ toast, confirm }}>
      {children}

      {/* Toast stack */}
      <div
        aria-live="polite"
        className="pointer-events-none fixed bottom-4 right-4 z-[900] flex flex-col gap-2"
      >
        {toasts.map((t) => {
          const meta = {
            success: { color: "var(--led-green)", Icon: CheckCircle2 },
            error: { color: "var(--led-red)", Icon: AlertCircle },
            warning: { color: "var(--led-amber)", Icon: AlertTriangle },
            info: { color: "var(--led-blue)", Icon: Info },
          }[t.tone];
          const Icon = meta.Icon;
          return (
            <div
              key={t.id}
              className="animate-modal pointer-events-auto flex max-w-[380px] items-center gap-2 rounded-[6px] border px-3 py-2 text-[12px]"
              style={{
                background: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                boxShadow: "var(--shadow-float)",
                color: "var(--text-primary)",
              }}
            >
              <Icon size={14} className="shrink-0" style={{ color: meta.color }} />
              <span className="min-w-0 flex-1 break-words">{t.text}</span>
              <button
                type="button"
                aria-label="Dismiss notification"
                className="cursor-pointer opacity-60 hover:opacity-100"
                onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
              >
                <X size={12} />
              </button>
            </div>
          );
        })}
      </div>

      {/* Confirm modal */}
      {confirmState && (
        <div
          className="fixed inset-0 z-[950] flex items-center justify-center p-4"
          style={{ background: "var(--overlay-backdrop)" }}
          onClick={() => closeConfirm(false)}
        >
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="wb-confirm-title"
            className="animate-modal w-full max-w-[440px] rounded-[8px] border"
            style={{
              background: "var(--bg-elevated)",
              borderColor: "var(--border-strong)",
              boxShadow: "var(--shadow-float)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              className="flex items-start gap-2.5 border-b px-4 py-3"
              style={{ borderColor: "var(--border-hairline)" }}
            >
              {confirmState.opts.danger && (
                <AlertTriangle
                  size={15}
                  className="mt-[2px] shrink-0"
                  style={{ color: "var(--led-amber)" }}
                />
              )}
              <div id="wb-confirm-title" className="text-[13.5px] font-semibold">
                {confirmState.opts.title}
              </div>
            </div>
            <div className="px-4 py-3 text-[12.5px]" style={{ color: "var(--text-secondary)" }}>
              {confirmState.opts.body}
            </div>
            <div
              className="flex justify-end gap-2 border-t px-4 py-2.5"
              style={{ borderColor: "var(--border-hairline)" }}
            >
              <Button onClick={() => closeConfirm(false)}>
                {confirmState.opts.cancelText ?? "Cancel"}
              </Button>
              <Button
                autoFocus
                variant={confirmState.opts.danger ? "danger-solid" : "primary"}
                onClick={() => closeConfirm(true)}
              >
                {confirmState.opts.confirmText ?? "Confirm"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </OverlayContext.Provider>
  );
}

export function useOverlay() {
  const ctx = useContext(OverlayContext);
  if (!ctx) throw new Error("useOverlay must be used inside OverlayProvider");
  return ctx;
}

/* ---- Generic Modal ---- */
export function Modal({
  open,
  title,
  onClose,
  width = 520,
  footer,
  children,
}: {
  open: boolean;
  title: React.ReactNode;
  onClose: () => void;
  width?: number;
  footer?: React.ReactNode;
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[850] flex items-center justify-center p-4"
      style={{ background: "var(--overlay-backdrop)" }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="animate-modal flex max-h-[86vh] w-full flex-col rounded-[8px] border"
        style={{
          maxWidth: width,
          background: "var(--bg-elevated)",
          borderColor: "var(--border-strong)",
          boxShadow: "var(--shadow-float)",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center justify-between border-b px-4 py-2.5 shrink-0"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <div className="text-[13.5px] font-semibold">{title}</div>
          <Button variant="ghost" size="xs" icon={<X size={14} />} aria-label="Close" onClick={onClose} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3.5">{children}</div>
        {footer && (
          <div
            className="flex items-center justify-end gap-2 border-t px-4 py-2.5 shrink-0"
            style={{ borderColor: "var(--border-hairline)" }}
          >
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

/* ---- Slide-Over Inspector Drawer ---- */
export function Drawer({
  open,
  title,
  subtitle,
  onClose,
  width = 380,
  footer,
  children,
}: {
  open: boolean;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  onClose: () => void;
  width?: number;
  footer?: React.ReactNode;
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[800] flex justify-end"
      style={{ background: "rgba(0,0,0,0.28)" }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="animate-drawer flex h-full w-full flex-col border-l"
        style={{
          maxWidth: width,
          background: "var(--bg-rail)",
          borderColor: "var(--border-hairline)",
          boxShadow: "var(--shadow-float)",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-start justify-between gap-2 border-b px-4 py-3 shrink-0"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <div className="min-w-0">
            <div className="truncate text-[13.5px] font-semibold">{title}</div>
            {subtitle && (
              <div className="mt-0.5 truncate text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
                {subtitle}
              </div>
            )}
          </div>
          <Button variant="ghost" size="xs" icon={<X size={14} />} aria-label="Close drawer" onClick={onClose} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3.5">{children}</div>
        {footer && (
          <div
            className="flex items-center justify-end gap-2 border-t px-4 py-2.5 shrink-0"
            style={{ borderColor: "var(--border-hairline)" }}
          >
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
