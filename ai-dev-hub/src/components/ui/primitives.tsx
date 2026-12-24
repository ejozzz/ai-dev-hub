import React from "react";
import { Loader2, AlertCircle, AlertTriangle, Info, CheckCircle2, ChevronDown } from "lucide-react";

export function cn(...classes: (string | false | null | undefined)[]) {
  return classes.filter(Boolean).join(" ");
}

/* ---- Status LED Dot ---- */
export type LedState = "running" | "stopped" | "error" | "warning" | "info" | "busy";

export function StatusDot({
  state,
  size = 6,
  className,
}: {
  state: LedState;
  size?: number;
  className?: string;
}) {
  const bg =
    state === "running"
      ? "var(--led-green)"
      : state === "error"
      ? "var(--led-red)"
      : state === "warning" || state === "busy"
      ? "var(--led-amber)"
      : state === "info"
      ? "var(--led-blue)"
      : "var(--text-muted)";

  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-block shrink-0 rounded-full",
        state === "running" && "led-glow",
        className
      )}
      style={{ width: size, height: size, background: bg }}
    />
  );
}

/* ---- Spinner ---- */
export function Spinner({ size = 13, className }: { size?: number; className?: string }) {
  return <Loader2 size={size} className={cn("animate-spin shrink-0", className)} />;
}

/* ---- Button ---- */
export type ButtonVariant = "primary" | "default" | "ghost" | "danger" | "danger-solid";
export type ButtonSize = "xs" | "sm" | "md";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  icon?: React.ReactNode;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = "default",
      size = "sm",
      loading = false,
      icon,
      disabled,
      className,
      children,
      type = "button",
      style,
      ...rest
    },
    ref
  ) => {
    const heightClass =
      size === "xs"
        ? "h-[24px] px-2 text-[11.5px] gap-1"
        : size === "md"
        ? "h-[32px] px-3 text-[12.5px] gap-1.5"
        : "h-[27px] px-2.5 text-[12px] gap-1.5";

    const iconOnly = Boolean(!children && (icon || loading));
    const padOverride = iconOnly ? "px-0 w-[27px]" : "";

    const variantStyle: React.CSSProperties =
      variant === "primary"
        ? {
            background: "var(--btn-primary-bg)",
            color: "var(--btn-primary-fg)",
            border: "1px solid transparent",
          }
        : variant === "danger-solid"
        ? {
            background: "var(--led-red)",
            color: "#ffffff",
            border: "1px solid transparent",
          }
        : variant === "danger"
        ? {
            background: "transparent",
            color: "var(--led-red)",
            border: "1px solid var(--border-hairline)",
          }
        : variant === "ghost"
        ? {
            background: "transparent",
            color: "var(--text-secondary)",
            border: "1px solid transparent",
          }
        : {
            background: "var(--bg-elevated)",
            color: "var(--text-primary)",
            border: "1px solid var(--border-hairline)",
          };

    return (
      <button
        ref={ref}
        type={type}
        disabled={disabled || loading}
        style={{ ...variantStyle, ...style }}
        className={cn(
          "wb-ease inline-flex items-center justify-center rounded-[5px] font-medium whitespace-nowrap select-none cursor-pointer",
          "disabled:opacity-45 disabled:cursor-not-allowed",
          variant === "primary" && "hover:brightness-95 active:scale-[0.985]",
          variant === "danger-solid" && "hover:brightness-110 active:scale-[0.985]",
          variant === "default" && "hover:border-[var(--border-strong)] hover:bg-[var(--bg-hover)]",
          variant === "danger" && "hover:bg-[var(--led-red-soft)] hover:border-[var(--led-red)]",
          variant === "ghost" && "hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]",
          heightClass,
          size === "xs" && iconOnly && "w-[24px] px-0",
          size === "md" && iconOnly && "w-[32px] px-0",
          size === "sm" && padOverride,
          className
        )}
        {...rest}
      >
        {loading ? <Spinner size={size === "xs" ? 11 : 12} /> : icon}
        {children}
      </button>
    );
  }
);
Button.displayName = "Button";

/* ---- Toggle Switch (OrbStack inline engine control) ---- */
export function ToggleSwitch({
  checked,
  loading = false,
  disabled = false,
  onChange,
  label,
}: {
  checked: boolean;
  loading?: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
  label: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled || loading}
      onClick={(e) => {
        e.stopPropagation();
        onChange(!checked);
      }}
      className={cn(
        "wb-ease relative inline-flex h-[18px] w-[32px] shrink-0 items-center rounded-full border cursor-pointer",
        "disabled:opacity-50 disabled:cursor-not-allowed"
      )}
      style={{
        background: checked ? "var(--led-green-soft)" : "var(--bg-elevated)",
        borderColor: checked ? "rgba(61,214,140,0.45)" : "var(--border-strong)",
      }}
    >
      {loading ? (
        <span className="flex w-full justify-center">
          <Spinner size={10} />
        </span>
      ) : (
        <span
          className="wb-ease inline-block h-[12px] w-[12px] rounded-full"
          style={{
            background: checked ? "var(--led-green)" : "var(--text-muted)",
            transform: checked ? "translateX(16px)" : "translateX(2px)",
          }}
        />
      )}
    </button>
  );
}

/* ---- Tag / Micro Chip ---- */
export type TagTone = "neutral" | "green" | "amber" | "red" | "blue" | "purple" | "accent";

export function Tag({
  tone = "neutral",
  icon,
  children,
  className,
}: {
  tone?: TagTone;
  icon?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  const styles: Record<TagTone, React.CSSProperties> = {
    neutral: {
      background: "var(--bg-hover)",
      color: "var(--text-secondary)",
      borderColor: "var(--border-hairline)",
    },
    green: {
      background: "var(--led-green-soft)",
      color: "var(--led-green)",
      borderColor: "transparent",
    },
    amber: {
      background: "var(--led-amber-soft)",
      color: "var(--led-amber)",
      borderColor: "transparent",
    },
    red: {
      background: "var(--led-red-soft)",
      color: "var(--led-red)",
      borderColor: "transparent",
    },
    blue: {
      background: "var(--led-blue-soft)",
      color: "var(--led-blue)",
      borderColor: "transparent",
    },
    purple: {
      background: "var(--led-purple-soft)",
      color: "var(--led-purple)",
      borderColor: "transparent",
    },
    accent: {
      background: "var(--accent-soft)",
      color: "var(--accent)",
      borderColor: "var(--accent-border)",
    },
  };

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-[4px] border px-1.5 py-[1px] text-[11px] font-medium leading-[1.4] whitespace-nowrap",
        className
      )}
      style={styles[tone]}
    >
      {icon}
      {children}
    </span>
  );
}

/* ---- Input / Textarea / Select ---- */
export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  mono?: boolean;
  prefixIcon?: React.ReactNode;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ mono, prefixIcon, className, style, ...rest }, ref) => {
    if (prefixIcon) {
      return (
        <div
          className={cn(
            "wb-ease flex h-[28px] items-center gap-1.5 rounded-[5px] border px-2 focus-within:border-[var(--accent)]",
            className
          )}
          style={{
            background: "var(--bg-elevated)",
            borderColor: "var(--border-hairline)",
            ...style,
          }}
        >
          <span style={{ color: "var(--text-muted)" }} className="shrink-0">
            {prefixIcon}
          </span>
          <input
            ref={ref}
            className={cn(
              "w-full min-w-0 bg-transparent text-[12px] outline-none placeholder:text-[var(--text-muted)]",
              mono && "font-mono"
            )}
            {...rest}
          />
        </div>
      );
    }
    return (
      <input
        ref={ref}
        className={cn(
          "wb-ease h-[28px] w-full min-w-0 rounded-[5px] border px-2.5 text-[12px] outline-none",
          "placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] disabled:opacity-45",
          mono && "font-mono",
          className
        )}
        style={{
          background: "var(--bg-elevated)",
          borderColor: "var(--border-hairline)",
          ...style,
        }}
        {...rest}
      />
    );
  }
);
Input.displayName = "Input";

export interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  mono?: boolean;
}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ mono, className, style, ...rest }, ref) => (
    <textarea
      ref={ref}
      className={cn(
        "wb-ease w-full min-w-0 rounded-[5px] border px-2.5 py-2 text-[12px] outline-none resize-y",
        "placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] disabled:opacity-45",
        mono && "font-mono",
        className
      )}
      style={{
        background: "var(--bg-elevated)",
        borderColor: "var(--border-hairline)",
        ...style,
      }}
      {...rest}
    />
  )
);
Textarea.displayName = "Textarea";

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  mono?: boolean;
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ mono, className, style, children, ...rest }, ref) => (
    <div className={cn("relative inline-flex items-center", className)}>
      <select
        ref={ref}
        className={cn(
          "wb-ease h-[28px] w-full appearance-none rounded-[5px] border pl-2.5 pr-7 text-[12px] outline-none cursor-pointer",
          "focus:border-[var(--accent)] disabled:opacity-45 disabled:cursor-not-allowed",
          mono && "font-mono"
        )}
        style={{
          background: "var(--bg-elevated)",
          borderColor: "var(--border-hairline)",
          ...style,
        }}
        {...rest}
      >
        {children}
      </select>
      <ChevronDown
        size={12}
        className="pointer-events-none absolute right-2"
        style={{ color: "var(--text-muted)" }}
      />
    </div>
  )
);
Select.displayName = "Select";

/* ---- Micro Section Label ---- */
export function SectionLabel({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn("text-[10.5px] font-semibold uppercase tracking-[0.06em]", className)}
      style={{ color: "var(--text-muted)" }}
    >
      {children}
    </div>
  );
}

/* ---- Hairline Inline Alert ---- */
export function InlineAlert({
  tone = "info",
  title,
  description,
  action,
  className,
}: {
  tone?: "info" | "warning" | "error" | "success";
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  const palette = {
    info: { bg: "var(--led-blue-soft)", fg: "var(--led-blue)", Icon: Info },
    warning: { bg: "var(--led-amber-soft)", fg: "var(--led-amber)", Icon: AlertTriangle },
    error: { bg: "var(--led-red-soft)", fg: "var(--led-red)", Icon: AlertCircle },
    success: { bg: "var(--led-green-soft)", fg: "var(--led-green)", Icon: CheckCircle2 },
  }[tone];

  const Icon = palette.Icon;

  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn("flex items-start gap-2.5 rounded-[5px] px-3 py-2 text-[12px]", className)}
      style={{ background: palette.bg, border: `1px solid color-mix(in srgb, ${palette.fg} 25%, transparent)` }}
    >
      <Icon size={14} className="mt-[2px] shrink-0" style={{ color: palette.fg }} />
      <div className="min-w-0 flex-1">
        <div className="font-medium" style={{ color: "var(--text-primary)" }}>
          {title}
        </div>
        {description && (
          <div className="mt-0.5 text-[11.5px] break-words" style={{ color: "var(--text-secondary)" }}>
            {description}
          </div>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

/* ---- Quiet Empty State ---- */
export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 px-6 py-12 text-center",
        className
      )}
    >
      {icon && (
        <div className="mb-1" style={{ color: "var(--text-muted)" }}>
          {icon}
        </div>
      )}
      <div className="text-[13px] font-medium" style={{ color: "var(--text-primary)" }}>
        {title}
      </div>
      {description && (
        <div className="max-w-[380px] text-[12px]" style={{ color: "var(--text-secondary)" }}>
          {description}
        </div>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/* ---- Keyboard shortcut hint ---- */
export function Kbd({ children }: { children: React.ReactNode }) {
  return (
    <kbd
      className="font-mono inline-flex h-[18px] items-center rounded-[4px] border px-1 text-[10px] font-medium leading-none"
      style={{
        background: "var(--bg-canvas)",
        borderColor: "var(--border-hairline)",
        color: "var(--text-muted)",
      }}
    >
      {children}
    </kbd>
  );
}

/* ---- Field wrapper ---- */
export function Field({
  label,
  htmlFor,
  hint,
  children,
  className,
}: {
  label: string;
  htmlFor?: string;
  hint?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label
        htmlFor={htmlFor}
        className="text-[11.5px] font-medium"
        style={{ color: "var(--text-secondary)" }}
      >
        {label}
      </label>
      {children}
      {hint && (
        <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
          {hint}
        </span>
      )}
    </div>
  );
}
