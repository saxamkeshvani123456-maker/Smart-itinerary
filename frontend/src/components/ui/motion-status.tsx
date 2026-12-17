"use client";

import { useEffect, useState } from "react";

export function MotionPreferenceStatus() {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);

  return (
    <span
      data-testid="reduced-motion-status"
      className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-surface-container-low border border-outline-variant type-label-md text-on-surface"
    >
      <span
        aria-hidden="true"
        className={`w-2 h-2 rounded-full ${reduced ? "bg-warning" : "bg-primary"}`}
      />
      <span>
        {reduced
          ? "prefers-reduced-motion: reduce (motion dampened)"
          : "prefers-reduced-motion: no-preference (cinematic motion active)"}
      </span>
    </span>
  );
}
