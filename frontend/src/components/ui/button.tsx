import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface BaseButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  children?: ReactNode;
  loading?: boolean;
  loadingLabel?: string;
}

const basePill =
  "inline-flex items-center justify-center gap-2 rounded-full font-label text-label-lg " +
  "transition-transform duration-state-change ease-state-change active:scale-[0.97] " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-surface " +
  "disabled:bg-surface-container-high disabled:text-on-surface-variant disabled:border-outline-variant disabled:opacity-60 disabled:cursor-not-allowed disabled:active:scale-100";

function ButtonSpinner() {
  return (
    <span
      aria-hidden="true"
      className="w-4 h-4 rounded-full border-2 border-current border-t-transparent animate-spin shrink-0"
    />
  );
}

export function PrimaryButton({
  children,
  className = "",
  type = "button",
  loading = false,
  loadingLabel,
  disabled,
  ...props
}: BaseButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        basePill,
        "min-h-11 px-6 py-3 bg-primary text-on-primary hover:opacity-95 focus-visible:ring-primary",
        className,
      )}
      {...props}
    >
      {loading ? <ButtonSpinner /> : null}
      <span>{loading && loadingLabel ? loadingLabel : children}</span>
    </button>
  );
}

export function SecondaryButton({
  children,
  className = "",
  type = "button",
  loading = false,
  loadingLabel,
  disabled,
  ...props
}: BaseButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        basePill,
        "min-h-11 px-6 py-3 bg-surface-container-lowest text-on-surface border border-outline-variant transition-colors hover:bg-surface-container-low focus-visible:ring-primary",
        className,
      )}
      {...props}
    >
      {loading ? <ButtonSpinner /> : null}
      <span>{loading && loadingLabel ? loadingLabel : children}</span>
    </button>
  );
}

export function TextButton({
  children,
  className = "",
  type = "button",
  loading = false,
  loadingLabel,
  disabled,
  ...props
}: BaseButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        basePill,
        "min-h-11 px-4 py-2.5 bg-transparent text-primary hover:bg-primary-container/50 focus-visible:ring-primary disabled:bg-transparent",
        className,
      )}
      {...props}
    >
      {loading ? <ButtonSpinner /> : null}
      <span>{loading && loadingLabel ? loadingLabel : children}</span>
    </button>
  );
}

export function DestructiveButton({
  children,
  className = "",
  type = "button",
  loading = false,
  loadingLabel,
  disabled,
  ...props
}: BaseButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        basePill,
        "min-h-11 px-5 py-2.5 bg-error text-on-error transition-opacity hover:opacity-90 focus-visible:ring-error",
        className,
      )}
      {...props}
    >
      {loading ? <ButtonSpinner /> : null}
      <span>{loading && loadingLabel ? loadingLabel : children}</span>
    </button>
  );
}

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  children?: ReactNode;
  loading?: boolean;
}

export function IconButton({
  label,
  children,
  className = "",
  type = "button",
  loading = false,
  disabled,
  ...props
}: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        "relative inline-flex items-center justify-center w-10 h-10 rounded-full bg-surface-container-lowest text-on-surface border border-outline-variant transition-colors duration-state-change ease-state-change hover:bg-surface-container-low active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50 disabled:cursor-not-allowed after:content-[''] after:absolute after:-inset-0.5",
        className,
      )}
      {...props}
    >
      {loading ? <ButtonSpinner /> : children}
    </button>
  );
}
