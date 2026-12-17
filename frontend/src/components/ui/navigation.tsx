"use client";

import { Dialog } from "@base-ui/react/dialog";
import { Tabs } from "@base-ui/react/tabs";
import { Fragment, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { SecondaryButton } from "./button";
import { MaterialIcon } from "./icon";

export interface EditorialTabItem {
  value: string;
  label: string;
  icon?: string;
  content: ReactNode;
}

/**
 * Accessible tabs with animated sliding underline indicator matching Stitch `tabs-horizontal` / `tabs-with-icon`.
 */
export function EditorialTabs({
  items,
  value,
  defaultValue,
  onValueChange,
  ariaLabel = "Section tabs",
  className = "",
}: {
  items: readonly EditorialTabItem[];
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  ariaLabel?: string;
  className?: string;
}) {
  return (
    <Tabs.Root
      value={value}
      defaultValue={defaultValue ?? items[0]?.value}
      onValueChange={(next) => {
        if (typeof next === "string" && onValueChange) {
          onValueChange(next);
        }
      }}
      className={cn("w-full", className)}
    >
      <Tabs.List
        aria-label={ariaLabel}
        activateOnFocus
        className="relative flex items-center gap-6 border-b border-outline-variant overflow-x-auto"
      >
        {items.map((item) => (
          <Tabs.Tab
            key={item.value}
            value={item.value}
            className="relative inline-flex items-center gap-2 pb-3 pt-1 font-label text-label-lg whitespace-nowrap text-on-surface-variant hover:text-on-surface data-[active]:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm cursor-pointer transition-colors duration-state-change ease-state-change"
          >
            {item.icon ? (
              <MaterialIcon name={item.icon} className="text-title-md" />
            ) : null}
            <span>{item.label}</span>
          </Tabs.Tab>
        ))}
        <Tabs.Indicator className="absolute bottom-0 left-0 h-0.5 bg-primary rounded-full transition-all duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] motion-reduce:transition-none [width:var(--active-tab-width)] [transform:translateX(var(--active-tab-left))]" />
      </Tabs.List>

      {items.map((item) => (
        <Tabs.Panel
          key={item.value}
          value={item.value}
          className="pt-6 focus-visible:outline-none"
        >
          {item.content}
        </Tabs.Panel>
      ))}
    </Tabs.Root>
  );
}

export interface DayPillItem {
  dayNumber: number;
  label: string;
  dateLabel?: string | null;
}

export function DayPills({
  days,
  activeDay,
  onSelectDay,
  className = "",
}: {
  days: readonly DayPillItem[];
  activeDay: number;
  onSelectDay: (dayNumber: number) => void;
  className?: string;
}) {
  return (
    <nav
      aria-label="Itinerary days"
      className={cn("flex items-center gap-2 overflow-x-auto pb-1", className)}
    >
      {days.map((day) => {
        const active = day.dayNumber === activeDay;
        return (
          <button
            key={day.dayNumber}
            type="button"
            aria-current={active ? "true" : undefined}
            onClick={() => onSelectDay(day.dayNumber)}
            className={cn(
              "inline-flex flex-col items-start px-4 py-2 rounded-full border shrink-0 transition-colors duration-state-change ease-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary cursor-pointer",
              active
                ? "bg-primary text-on-primary border-primary"
                : "bg-surface-container-lowest text-on-surface border-outline-variant hover:bg-surface-container-low",
            )}
          >
            <span className="type-label-md tabular-nums">
              Day {day.dayNumber}
              {day.dateLabel ? ` · ${day.dateLabel}` : ""}
            </span>
          </button>
        );
      })}
    </nav>
  );
}

export interface WizardStep {
  id: string;
  label: string;
}

export function WizardStepper({
  steps,
  activeStepId,
  completedIds = [],
  className = "",
}: {
  steps: readonly WizardStep[];
  activeStepId: string;
  completedIds?: readonly string[];
  className?: string;
}) {
  return (
    <nav aria-label="Planning steps" className={cn("w-full", className)}>
      <ol className="flex flex-wrap items-center gap-3">
        {steps.map((step, index) => {
          const isCurrent = step.id === activeStepId;
          const isDone = completedIds.includes(step.id);
          return (
            <li
              key={step.id}
              aria-current={isCurrent ? "step" : undefined}
              className="flex items-center gap-2.5"
            >
              <span
                className={cn(
                  "inline-flex items-center justify-center w-7 h-7 rounded-full border type-label-md tabular-nums",
                  isCurrent
                    ? "bg-primary text-on-primary border-primary"
                    : isDone
                      ? "bg-primary-container text-on-primary-container border-primary/40"
                      : "bg-surface-container-lowest text-on-surface-variant border-outline-variant",
                )}
              >
                {isDone && !isCurrent ? (
                  <MaterialIcon name="check" className="text-body-md" />
                ) : (
                  index + 1
                )}
              </span>
              <span
                className={cn(
                  "type-label-lg",
                  isCurrent ? "text-on-surface" : "text-on-surface-variant",
                )}
              >
                {step.label}
              </span>
              {index < steps.length - 1 ? (
                <span
                  aria-hidden="true"
                  className="hidden sm:inline-block w-6 h-px bg-outline-variant mx-1"
                />
              ) : null}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export function Breadcrumbs({
  items,
  className = "",
}: {
  items: readonly BreadcrumbItem[];
  className?: string;
}) {
  return (
    <nav aria-label="Breadcrumb" className={className}>
      <ol className="flex flex-wrap items-center gap-1.5 type-body-sm text-on-surface-variant">
        {items.map((item, idx) => {
          const isLast = idx === items.length - 1;
          return (
            <Fragment key={`${item.label}-${idx}`}>
              <li>
                {item.href && !isLast ? (
                  <a
                    href={item.href}
                    className="hover:text-on-surface underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
                  >
                    {item.label}
                  </a>
                ) : (
                  <span
                    aria-current={isLast ? "page" : undefined}
                    className={isLast ? "text-on-surface font-medium" : undefined}
                  >
                    {item.label}
                  </span>
                )}
              </li>
              {!isLast ? (
                <li aria-hidden="true" className="text-outline">
                  /
                </li>
              ) : null}
            </Fragment>
          );
        })}
      </ol>
    </nav>
  );
}

export function PaginationControls({
  offset,
  limit,
  nextOffset,
  onPrevious,
  onNext,
  className = "",
}: {
  offset: number;
  limit: number;
  nextOffset: number | null;
  onPrevious: () => void;
  onNext: () => void;
  className?: string;
}) {
  const currentPage = Math.floor(offset / Math.max(1, limit)) + 1;
  return (
    <div
      className={cn(
        "flex flex-wrap items-center justify-between gap-4 pt-4 border-t border-outline-variant",
        className,
      )}
    >
      <span className="type-body-sm text-on-surface-variant tabular-nums">
        Page {currentPage}
      </span>
      <div className="flex items-center gap-3">
        <SecondaryButton
          onClick={onPrevious}
          disabled={offset <= 0}
          className="px-4 py-2 min-h-10"
        >
          Previous
        </SecondaryButton>
        <SecondaryButton
          onClick={onNext}
          disabled={nextOffset === null}
          className="px-4 py-2 min-h-10"
        >
          Next
        </SecondaryButton>
      </div>
    </div>
  );
}

export function NavigationDrawer({
  open,
  onOpenChange,
  title = "Smart Itinerary",
  trigger,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title?: string;
  trigger?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      {trigger ? <Dialog.Trigger render={<span className="inline-flex" />}>{trigger}</Dialog.Trigger> : null}
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-charcoal/45 transition-opacity duration-200 data-[starting-style]:opacity-0 data-[ending-style]:opacity-0 motion-reduce:transition-none" />
        <Dialog.Popup className="fixed inset-y-0 left-0 z-50 w-80 max-w-[85vw] bg-surface text-on-surface p-6 border-r border-outline-variant shadow-[var(--shadow-editorial)] flex flex-col transition-transform duration-300 ease-[cubic-bezier(0.32,0.72,0,1)] data-[starting-style]:-translate-x-full data-[ending-style]:-translate-x-full motion-reduce:transition-none focus-visible:outline-none">
          <header className="flex items-center justify-between mb-6 pb-4 border-b border-outline-variant">
            <Dialog.Title className="type-title-lg text-on-surface">
              {title}
            </Dialog.Title>
            <Dialog.Close
              aria-label="Close navigation drawer"
              className="relative inline-flex items-center justify-center w-9 h-9 rounded-full border border-outline-variant hover:bg-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary after:content-[''] after:absolute after:-inset-1"
            >
              <MaterialIcon name="close" className="text-title-md" />
            </Dialog.Close>
          </header>
          <div className="flex-1 overflow-y-auto">{children}</div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
