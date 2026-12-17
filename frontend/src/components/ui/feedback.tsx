"use client";

import { AlertDialog } from "@base-ui/react/alert-dialog";
import { Dialog } from "@base-ui/react/dialog";
import { Tooltip } from "@base-ui/react/tooltip";
import type { ReactNode } from "react";
import { Toaster, toast } from "sonner";
import { cn } from "@/lib/cn";
import { DestructiveButton, PrimaryButton, SecondaryButton } from "./button";
import { MaterialIcon } from "./icon";

/**
 * Single root Sonner toaster mounted once in layout.tsx (Warm Ivory editorial styling).
 */
export function EditorialToaster() {
  return (
    <Toaster
      position="bottom-right"
      theme="light"
      toastOptions={{
        style: {
          background: "#FEFCF6",
          color: "#202522",
          border: "1px solid #C8C6C1",
          borderRadius: "12px",
          boxShadow: "0 12px 32px -8px rgba(32, 37, 34, 0.08)",
          fontFamily: "var(--font-inter), system-ui, sans-serif",
        },
      }}
    />
  );
}

export const editorialToast = {
  info: (title: string, description?: string) =>
    toast(title, description ? { description } : undefined),
  success: (title: string, description?: string) =>
    toast.success(title, description ? { description } : undefined),
  warning: (title: string, description?: string) =>
    toast.warning(title, description ? { description } : undefined),
  error: (title: string, description?: string) =>
    toast.error(title, description ? { description } : undefined),
  loading: (title: string, id?: string | number) =>
    toast.loading(title, id !== undefined ? { id } : undefined),
  dismiss: (id?: string | number) => toast.dismiss(id),
};

export type AlertTone = "info" | "success" | "warning" | "error";

const ALERT_STYLES: Record<
  AlertTone,
  { icon: string; container: string }
> = {
  info: {
    icon: "info",
    container: "bg-info-container text-on-info-container border-info/30",
  },
  success: {
    icon: "check_circle",
    container: "bg-success-container text-on-success-container border-primary/30",
  },
  warning: {
    icon: "warning",
    container: "bg-warning-container text-on-warning-container border-warning/30",
  },
  error: {
    icon: "error",
    container: "bg-error-container text-on-error-container border-error/30",
  },
};

export function InlineAlert({
  tone = "info",
  title,
  message,
  action,
  className = "",
}: {
  tone?: AlertTone;
  title: string;
  message: string;
  action?: ReactNode;
  className?: string;
}) {
  const style = ALERT_STYLES[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        "rounded-lg border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3",
        style.container,
        className,
      )}
    >
      <div className="flex items-start gap-3">
        <MaterialIcon name={style.icon} className="text-title-lg shrink-0 mt-0.5" />
        <div>
          <p className="type-title-md">{title}</p>
          <p className="type-body-md mt-0.5">{message}</p>
        </div>
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "rounded bg-surface-container animate-pulse motion-reduce:animate-none",
        className,
      )}
    />
  );
}

export function SkeletonCard({ className = "" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "rounded-lg bg-surface-container-lowest border border-outline-variant p-5 flex flex-col gap-3",
        className,
      )}
    >
      <Skeleton className="h-6 w-2/3" />
      <Skeleton className="h-4 w-1/3" />
      <Skeleton className="h-36 w-full rounded-md" />
      <Skeleton className="h-4 w-5/6" />
    </div>
  );
}

/**
 * Calm, honest editorial loading indicator.
 * Never displays fabricated percentages or fake progress steps.
 */
export function IndeterminateLoader({
  label = "Preparing your itinerary",
  detail,
  className = "",
}: {
  label?: string;
  detail?: string;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "inline-flex items-center gap-3 px-4 py-3 rounded-lg bg-surface-container-lowest border border-outline-variant",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className="w-5 h-5 rounded-full border-2 border-primary border-t-transparent animate-spin shrink-0 motion-reduce:animate-none"
      />
      <div>
        <p className="type-label-lg text-on-surface">{label}</p>
        {detail ? (
          <p className="type-body-sm text-on-surface-variant">{detail}</p>
        ) : null}
      </div>
    </div>
  );
}

export function ModalDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  maxWidthClass = "max-w-lg",
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  maxWidthClass?: string;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-charcoal/45 transition-opacity duration-200 data-[starting-style]:opacity-0 data-[ending-style]:opacity-0 motion-reduce:transition-none" />
        <Dialog.Popup
          className={cn(
            "fixed left-1/2 top-1/2 z-50 -translate-x-1/2 -translate-y-1/2 w-[calc(100vw-2rem)] rounded-xl bg-surface-container-lowest text-on-surface border border-outline-variant p-6 shadow-[var(--shadow-editorial)] transition-[transform,opacity] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] data-[starting-style]:opacity-0 data-[starting-style]:scale-95 data-[ending-style]:opacity-0 data-[ending-style]:scale-95 motion-reduce:transition-none focus-visible:outline-none",
            maxWidthClass,
          )}
        >
          <header className="flex items-start justify-between gap-4 mb-4">
            <div>
              <Dialog.Title className="type-headline-sm text-on-surface">
                {title}
              </Dialog.Title>
              {description ? (
                <Dialog.Description className="type-body-sm text-on-surface-variant mt-1">
                  {description}
                </Dialog.Description>
              ) : null}
            </div>
            <Dialog.Close
              aria-label="Close dialog"
              className="relative inline-flex items-center justify-center w-9 h-9 rounded-full border border-outline-variant hover:bg-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary after:content-[''] after:absolute after:-inset-1 shrink-0"
            >
              <MaterialIcon name="close" className="text-title-md" />
            </Dialog.Close>
          </header>

          <div className="py-1">{children}</div>

          {footer ? (
            <footer className="flex flex-wrap items-center justify-end gap-3 mt-6 pt-4 border-t border-outline-variant">
              {footer}
            </footer>
          ) : null}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function ConfirmationDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  destructive = true,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
}) {
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Backdrop className="fixed inset-0 z-40 bg-charcoal/45 transition-opacity duration-200 data-[starting-style]:opacity-0 data-[ending-style]:opacity-0 motion-reduce:transition-none" />
        <AlertDialog.Popup className="fixed left-1/2 top-1/2 z-50 -translate-x-1/2 -translate-y-1/2 w-[calc(100vw-2rem)] max-w-md rounded-xl bg-surface-container-lowest text-on-surface border border-outline-variant p-6 shadow-[var(--shadow-editorial)] transition-[transform,opacity] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] data-[starting-style]:opacity-0 data-[starting-style]:scale-95 data-[ending-style]:opacity-0 data-[ending-style]:scale-95 motion-reduce:transition-none focus-visible:outline-none">
          <header className="mb-3">
            <AlertDialog.Title className="type-headline-sm text-on-surface">
              {title}
            </AlertDialog.Title>
          </header>
          <AlertDialog.Description className="type-body-md text-on-surface-variant mb-6">
            {description}
          </AlertDialog.Description>
          <footer className="flex flex-wrap items-center justify-end gap-3">
            <AlertDialog.Close
              render={<SecondaryButton className="px-4 py-2 min-h-10" />}
            >
              {cancelLabel}
            </AlertDialog.Close>
            {destructive ? (
              <DestructiveButton
                onClick={() => {
                  onConfirm();
                  onOpenChange(false);
                }}
                className="px-5 py-2 min-h-10"
              >
                {confirmLabel}
              </DestructiveButton>
            ) : (
              <PrimaryButton
                onClick={() => {
                  onConfirm();
                  onOpenChange(false);
                }}
                className="px-5 py-2 min-h-10"
              >
                {confirmLabel}
              </PrimaryButton>
            )}
          </footer>
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

export function ErrorState({
  title,
  message,
  requestId,
  action,
  className = "",
}: {
  title: string;
  message: string;
  requestId?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "rounded-lg bg-error-container/50 border border-error/40 p-6 flex flex-col gap-3",
        className,
      )}
    >
      <div className="flex items-start gap-3">
        <MaterialIcon name="error_outline" className="text-title-lg text-error mt-0.5" />
        <div>
          <h3 className="type-title-lg text-on-surface">{title}</h3>
          <p className="type-body-md text-on-surface-variant mt-1">{message}</p>
          {requestId ? (
            <p className="type-body-sm text-on-surface-variant mt-2 tabular-nums">
              Reference ID: <code>{requestId}</code>
            </p>
          ) : null}
        </div>
      </div>
      {action ? <div className="pt-1">{action}</div> : null}
    </div>
  );
}

export function EmptyState({
  icon = "landscape",
  title,
  description,
  action,
  className = "",
}: {
  icon?: string;
  title: string;
  description: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-lg bg-surface-container-low border border-outline-variant p-8 flex flex-col items-center text-center gap-3",
        className,
      )}
    >
      <MaterialIcon name={icon} className="text-headline-lg text-on-surface-variant" />
      <h3 className="type-headline-sm text-on-surface">{title}</h3>
      <p className="type-body-md text-on-surface-variant max-w-md">{description}</p>
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

export function EditorialTooltipProvider({ children }: { children: ReactNode }) {
  return (
    <Tooltip.Provider delay={350} closeDelay={0}>
      {children}
    </Tooltip.Provider>
  );
}

export function EditorialTooltip({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger render={<span className="inline-flex" />}>
        {children}
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner sideOffset={6} className="z-50">
          <Tooltip.Popup className="px-3 py-1.5 rounded bg-charcoal text-warm-ivory type-body-sm shadow-[var(--shadow-editorial)] [transform-origin:var(--transform-origin)] transition-[transform,opacity] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] data-[starting-style]:opacity-0 data-[starting-style]:scale-95 data-[ending-style]:opacity-0 data-[ending-style]:scale-95 data-[instant]:duration-0 motion-reduce:transition-none">
            {label}
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}
