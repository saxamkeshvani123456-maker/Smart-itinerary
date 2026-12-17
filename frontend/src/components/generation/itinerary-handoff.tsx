"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { motion, useReducedMotion } from "motion/react";
import { SiteHeader } from "@/components/layout/site-header";
import { SiteFooter } from "@/components/layout/site-footer";
import { InlineAlert } from "@/components/ui/feedback";
import type { TripSummary } from "@/lib/api/types";
import { isRecord } from "@/components/planner/planner-model";
import { validId } from "./planning";

function RecoveryFrame({ activeRoute, children }: { activeRoute: "plan" | "trips"; children: React.ReactNode }) {
  const reduced = useReducedMotion();
  return <div className="flex min-h-screen flex-col bg-surface text-on-surface">
    <SiteHeader variant="editorial" activeRoute={activeRoute} />
    <motion.main id="main-content" initial={reduced ? false : { y: 8 }} animate={{ y: 0 }} transition={{ duration: 0.25 }}
      className="mx-auto w-full max-w-4xl flex-1 space-y-5 px-5 py-12 sm:px-10 sm:py-16">{children}</motion.main>
    <SiteFooter />
  </div>;
}

type Recent = { kind: "loading" } | { kind: "error" } | { kind: "ready"; trips: TripSummary[] };

export function RecentTrips() {
  const [state, setState] = useState<Recent>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function read() {
      try {
        const response = await fetch("/api/bff/itineraries/saved?limit=10", { signal: controller.signal, cache: "no-store" });
        const data: unknown = await response.json().catch(() => null);
        if (controller.signal.aborted) return;
        setState(response.ok && isRecord(data) && Array.isArray(data.items) ?
          { kind: "ready", trips: data.items.filter((trip) => isRecord(trip) && validId(trip.itinerary_id) && typeof trip.trip_title === "string") } :
          { kind: "error" });
      } catch {
        if (!controller.signal.aborted) setState({ kind: "error" });
      }
    }
    void read();
    return () => controller.abort();
  }, [attempt]);
  return <RecoveryFrame activeRoute="trips">
    <h1 className="type-display-lg">Check My Trips</h1>
    <p className="type-body-lg">Look for your journey among the latest saved itineraries. It may appear here after the planning request finishes.</p>
    {state.kind === "loading" && <p role="status">Checking recent trips…</p>}
    {state.kind === "error" && <InlineAlert tone="error" title="Could not check your saved trips" message="Check the local service and try again." />}
    {state.kind === "ready" && (state.trips.length ?
      <ul className="divide-y divide-outline-variant rounded-xl border border-outline-variant bg-surface-container-lowest px-5">
        {state.trips.map((trip) => <li key={trip.itinerary_id}>
          <Link className="flex min-h-11 items-center py-3 underline underline-offset-4 wrap-anywhere" href={"/itineraries/" + trip.itinerary_id}>{trip.trip_title}</Link>
        </li>)}
      </ul> : <p>No recent saved trips were returned.</p>)}
    <div className="flex flex-wrap gap-5">
      <button className="min-h-11 underline" type="button" onClick={() => { setState({ kind: "loading" }); setAttempt(attempt + 1); }}>Check again</button>
      <Link className="inline-flex min-h-11 items-center underline" href="/plan/generating">Back to planning status</Link>
    </div>
  </RecoveryFrame>;
}
