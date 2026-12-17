import * as React from "react";

/**
 * Canonical Stitch Design System motion tokens and Emil Kowalski timing constants.
 * Mirrors stitch-exports/design-system/DESIGN.md and emil-design-eng standards.
 */

export const MOTION_TOKENS = {
  stateChange: {
    durationMs: 150,
    delayMs: 0,
    easing: "ease-out",
    cssVarDuration: "var(--duration-state-change)",
  },
  surfaceEnter: {
    durationMs: 320,
    delayMs: 0,
    easing: "cubic-bezier(0.22, 1, 0.36, 1)",
    cssVarDuration: "var(--duration-surface-enter)",
  },
  cinematicReveal: {
    durationMs: 700,
    delayMs: 0,
    easing: "cubic-bezier(0.16, 1, 0.3, 1)",
    cssVarDuration: "var(--duration-cinematic-reveal)",
  },
  kenBurns: {
    durationMs: 18000,
    delayMs: 0,
    easing: "ease-in-out",
    cssVarDuration: "var(--duration-ken-burns)",
  },
} as const;

export const MOTION_CURVES = {
  easeOutStrong: [0.23, 1, 0.32, 1] as const,
  easeSurfaceEnter: [0.22, 1, 0.36, 1] as const,
  easeCinematicReveal: [0.16, 1, 0.3, 1] as const,
  easeInOut: [0.77, 0, 0.175, 1] as const,
  easeDrawer: [0.32, 0.72, 0, 1] as const,
} as const;

export const SPRING_CONFIGS = {
  snappy: { type: "spring" as const, duration: 0.32, bounce: 0.12 },
  sheet: { type: "spring" as const, duration: 0.45, bounce: 0.15 },
  gentle: { type: "spring" as const, duration: 0.55, bounce: 0.18 },
} as const;

export function supportsNativeViewTransition(): boolean {
  return (
    typeof document !== "undefined" &&
    "startViewTransition" in document &&
    typeof document.startViewTransition === "function"
  );
}

export function supportsReactViewTransition(): boolean {
  return "ViewTransition" in React && Boolean(React.ViewTransition);
}

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
