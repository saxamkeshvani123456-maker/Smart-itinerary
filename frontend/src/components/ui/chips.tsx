"use client";

import { motion, useReducedMotion } from "motion/react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";
import { MOTION_CURVES, SPRING_CONFIGS } from "@/lib/motion/tokens";
import { MaterialIcon } from "./icon";

export interface ActionChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  children: ReactNode;
  icon?: string;
}

export function ActionChip({
  children,
  icon,
  className = "",
  type = "button",
  ...props
}: ActionChipProps) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center gap-1.5 min-h-9 px-3.5 py-1.5 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-md transition-colors duration-state-change ease-state-change hover:bg-surface-container-low active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
        className,
      )}
      {...props}
    >
      {icon ? <MaterialIcon name={icon} className="text-body-md" /> : null}
      <span>{children}</span>
    </button>
  );
}

export interface FilterChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  selected: boolean;
  children: ReactNode;
}

export function FilterChip({
  selected,
  children,
  className = "",
  type = "button",
  ...props
}: FilterChipProps) {
  return (
    <button
      type={type}
      aria-pressed={selected}
      className={cn(
        "inline-flex items-center gap-1.5 min-h-9 px-3.5 py-1.5 rounded-full font-label text-label-md transition-colors duration-state-change ease-state-change active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
        selected
          ? "bg-primary text-on-primary"
          : "bg-surface-container-lowest border border-outline-variant text-on-surface hover:bg-surface-container-low",
        className,
      )}
      {...props}
    >
      {selected ? <MaterialIcon name="check" className="text-body-md" /> : null}
      <span>{children}</span>
    </button>
  );
}

export function IconChip({
  children,
  icon = "auto_awesome",
  className = "",
  type = "button",
  ...props
}: ActionChipProps) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center gap-1.5 min-h-9 px-3.5 py-1.5 rounded-full bg-secondary-container text-on-secondary-container font-label text-label-md transition-opacity duration-state-change ease-state-change hover:opacity-90 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
        className,
      )}
      {...props}
    >
      <MaterialIcon name={icon} className="text-body-md" />
      <span>{children}</span>
    </button>
  );
}

export interface DestinationChipProps {
  label: string;
  orderIndex?: number;
  onRemove?: () => void;
  onMoveUp?: () => void;
  onMoveDown?: () => void;
  canMoveUp?: boolean;
  canMoveDown?: boolean;
  className?: string;
}

/**
 * Ordered or removable destination chip matching Stitch `chip-input`.
 * Designed for use inside Motion `<AnimatePresence mode="popLayout">`.
 */
export function DestinationChip({
  label,
  orderIndex,
  onRemove,
  onMoveUp,
  onMoveDown,
  canMoveUp = false,
  canMoveDown = false,
  className = "",
}: DestinationChipProps) {
  const reduce = useReducedMotion();

  return (
    <motion.span
      layout={!reduce}
      initial={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.94 }}
      animate={reduce ? { opacity: 1 } : { opacity: 1, scale: 1 }}
      exit={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.92 }}
      transition={
        reduce
          ? { duration: 0.14 }
          : { ...SPRING_CONFIGS.snappy, ease: MOTION_CURVES.easeOutStrong }
      }
      className={cn(
        "inline-flex items-center gap-1.5 pl-3.5 pr-1.5 py-1.5 rounded-full bg-tertiary-container text-on-tertiary-container border border-tertiary font-label text-label-md",
        className,
      )}
    >
      <span className="tabular-nums">
        {orderIndex !== undefined ? `${orderIndex + 1}. ` : ""}
        {label}
      </span>

      {onMoveUp ? (
        <button
          type="button"
          onClick={onMoveUp}
          disabled={!canMoveUp}
          aria-label={`Move ${label} earlier`}
          className="relative inline-flex items-center justify-center w-6 h-6 rounded-full hover:bg-surface-container-lowest disabled:opacity-35 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary after:content-[''] after:absolute after:-inset-2"
        >
          <MaterialIcon name="arrow_upward" className="text-body-sm" />
        </button>
      ) : null}

      {onMoveDown ? (
        <button
          type="button"
          onClick={onMoveDown}
          disabled={!canMoveDown}
          aria-label={`Move ${label} later`}
          className="relative inline-flex items-center justify-center w-6 h-6 rounded-full hover:bg-surface-container-lowest disabled:opacity-35 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary after:content-[''] after:absolute after:-inset-2"
        >
          <MaterialIcon name="arrow_downward" className="text-body-sm" />
        </button>
      ) : null}

      {onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          aria-label={`Remove ${label}`}
          className="relative inline-flex items-center justify-center w-6 h-6 rounded-full hover:bg-surface-container-lowest focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary after:content-[''] after:absolute after:-inset-2"
        >
          <MaterialIcon name="close" className="text-body-md" />
        </button>
      ) : null}
    </motion.span>
  );
}

export type ProvenanceKind =
  | "user-provided"
  | "default"
  | "derived"
  | "ai-decided"
  | "requested-attraction"
  | "optional-discovery";

const PROVENANCE_CONFIG: Record<
  ProvenanceKind,
  { label: string; icon: string; classes: string }
> = {
  "user-provided": {
    label: "User-provided",
    icon: "person",
    classes: "bg-primary-container text-on-primary-container border-primary/30",
  },
  default: {
    label: "Default",
    icon: "tune",
    classes: "bg-surface-container text-on-surface-variant border-outline-variant",
  },
  derived: {
    label: "Derived",
    icon: "calculate",
    classes: "bg-info-container text-on-info-container border-info/30",
  },
  "ai-decided": {
    label: "AI-decided",
    icon: "auto_awesome",
    classes: "bg-secondary-container text-on-secondary-container border-secondary/40",
  },
  "requested-attraction": {
    label: "Mandatory visit",
    icon: "flag",
    classes: "bg-primary text-on-primary border-primary",
  },
  "optional-discovery": {
    label: "Optional discovery",
    icon: "explore",
    classes: "bg-tertiary-container text-on-tertiary-container border-tertiary",
  },
};

export function ProvenanceBadge({
  kind,
  labelOverride,
  className = "",
}: {
  kind: ProvenanceKind;
  labelOverride?: string;
  className?: string;
}) {
  const cfg = PROVENANCE_CONFIG[kind];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full border font-label text-label-sm whitespace-nowrap",
        cfg.classes,
        className,
      )}
    >
      <MaterialIcon name={cfg.icon} className="text-[13px]" />
      <span>{labelOverride ?? cfg.label}</span>
    </span>
  );
}
