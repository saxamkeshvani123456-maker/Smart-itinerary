"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { motion, useReducedMotion } from "motion/react";
import { SiteHeader } from "@/components/layout/site-header";
import { SiteFooter } from "@/components/layout/site-footer";
import { InlineAlert } from "@/components/ui/feedback";
import type { ItineraryResult, PlanResponse, SavedTrip, TripSummary } from "@/lib/api/types";
import { isRecord } from "@/components/planner/planner-model";
import { getCurrentPlan, getLatestPlan, hasItinerary, safeRequestId, validId } from "./planning";

function RecoveryFrame({ activeRoute, children }: { activeRoute: "plan" | "trips"; children: React.ReactNode }) {
  const reduced = useReducedMotion();
  return <div className="flex min-h-screen flex-col bg-surface text-on-surface">
    <SiteHeader variant="editorial" activeRoute={activeRoute} />
    <motion.main id="main-content" initial={reduced ? false : { y: 8 }} animate={{ y: 0 }} transition={{ duration: 0.25 }}
      className="mx-auto w-full max-w-4xl flex-1 space-y-5 px-5 py-12 sm:px-10 sm:py-16">{children}</motion.main>
    <SiteFooter />
  </div>;
}

function ItinerarySummary({ itinerary, plan, saved }: { itinerary: ItineraryResult; plan?: PlanResponse; saved?: SavedTrip }) {
  const persistence = plan?.outcome === "persistence_failed";
  return <>
    <p className="type-label-md text-primary">{saved ? "Saved itinerary" : persistence ? "Saving unconfirmed" : "Current itinerary"}</p>
    <h1 className="type-display-lg wrap-anywhere">{itinerary.trip_title}</h1>
    <p className="type-body-lg wrap-anywhere">{itinerary.trip_summary}</p>
    <section className="space-y-3 rounded-xl border border-outline-variant bg-surface-container-lowest p-5">
      <h2 className="type-headline-sm">Your itinerary draft</h2>
      <p className="type-body-sm text-on-surface-variant">Times are local planning estimates.</p>
      <div className="divide-y divide-outline-variant">
        {itinerary.days.map((day) => <details key={day.day_number} className="wrap-anywhere">
          <summary className="min-h-11 cursor-pointer py-3 type-label-lg">Day {day.day_number} · {day.title}</summary>
          <ul className="space-y-2 pb-4 pl-5">
            {day.activities.map((activity, index) => <li key={index}>{activity.estimated_start_time} · {activity.name}</li>)}
          </ul>
        </details>)}
      </div>
    </section>
    {persistence && <InlineAlert tone="warning" title="Saving could not be confirmed" message="This draft is available in this tab. Check My Trips for a saved copy." />}
    {(plan?.image_availability === "partial" || plan?.image_availability === "unavailable") &&
      <InlineAlert tone="info" title="Some photographs are unavailable" message="The itinerary is available with the photographs the planning service returned." />}
    <div className="flex flex-wrap gap-5">
      <Link href="/trips/check" className="underline underline-offset-4">Check My Trips</Link>
      <Link href="/plan" className="underline underline-offset-4">Back to Planner</Link>
    </div>
  </>;
}

export function CurrentItinerary() {
  const [state, setState] = useState<{ plan: PlanResponse | null } | null>(null);
  useEffect(() => {
    const refresh = window.setTimeout(() => setState({ plan: getCurrentPlan() }), 0);
    return () => window.clearTimeout(refresh);
  }, []);
  return <RecoveryFrame activeRoute="plan">
    {state === null ? <p role="status">Opening your itinerary…</p> : state.plan ?
      <ItinerarySummary itinerary={state.plan.itinerary} plan={state.plan} /> :
      <><h1 className="type-headline-md">No current itinerary in this tab</h1><Link className="underline" href="/plan/review">Return to Review</Link></>}
  </RecoveryFrame>;
}

type ReadResult = { kind: "loading" } | { kind: "failure"; requestId?: string; plan?: PlanResponse } | { kind: "saved"; trip: SavedTrip; plan?: PlanResponse };

export function SavedItinerary({ id }: { id: string }) {
  const [state, setState] = useState<ReadResult>({ kind: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    function fail(requestId?: string) {
      const plan = getLatestPlan();
      setState({ kind: "failure", requestId, ...(plan?.itinerary_id === id && plan.outcome === "draft" ? { plan } : {}) });
    }
    async function read() {
      try {
        if (!validId(id)) { setState({ kind: "failure" }); return; }
        const response = await fetch("/api/bff/itineraries/saved/" + id, { signal: controller.signal, cache: "no-store" });
        const data: unknown = await response.json().catch(() => null);
        if (controller.signal.aborted) return;
        if (response.ok && isRecord(data) && data.itinerary_id === id && isRecord(data.draft) && hasItinerary(data.draft.itinerary)) {
          const plan = getLatestPlan();
          setState({ kind: "saved", trip: data as SavedTrip, ...(plan?.itinerary_id === id ? { plan } : {}) });
        } else {
          fail(safeRequestId(response.headers.get("x-request-id")));
        }
      } catch {
        if (!controller.signal.aborted) fail();
      }
    }
    void read();
    return () => controller.abort();
  }, [id]);
  return <RecoveryFrame activeRoute="trips">
    {state.kind === "loading" && <p role="status">Opening your saved itinerary…</p>}
    {state.kind === "saved" && <ItinerarySummary itinerary={state.trip.draft.itinerary} saved={state.trip} plan={state.plan} />}
    {state.kind === "failure" && <>
      <InlineAlert tone="warning" title="Could not open the saved itinerary" message={state.plan ?
        "Showing the itinerary returned by your planning request." : "Check recent saved trips to try opening your journey again."} />
      {state.requestId && <p>Support request ID: <code>{state.requestId}</code></p>}
      {state.plan ? <ItinerarySummary itinerary={state.plan.itinerary} plan={state.plan} /> :
        <><h1 className="type-headline-md">Saved itinerary unavailable</h1><Link className="underline" href="/trips/check">Check My Trips</Link></>}
    </>}
  </RecoveryFrame>;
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
