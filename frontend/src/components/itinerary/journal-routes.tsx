"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { SiteHeader } from "@/components/layout/site-header";
import { SiteFooter } from "@/components/layout/site-footer";
import { SecondaryButton } from "@/components/ui/button";
import { RequestReference } from "@/components/generation/request-reference";
import { getCurrentPlan, getLatestPlan, hasItinerary, safeRequestId, validId } from "@/components/generation/planning";
import { isRecord } from "@/components/planner/planner-model";
import type { PlanResponse, SavedTrip } from "@/lib/api/types";
import { toJournal } from "./journal-model";
import { JournalExperience } from "./journal";

function StatusFrame({ children, route = "trips" }: { children: ReactNode; route?: "plan" | "trips" }) {
  return <div className="flex min-h-screen flex-col bg-surface text-on-surface">
    <SiteHeader activeRoute={route} variant="editorial" />
    <main id="main-content" className="mx-auto w-full max-w-3xl flex-1 px-5 py-12 md:px-10 md:py-20">
      <div className="journal-card space-y-4">{children}</div>
    </main>
    <SiteFooter />
  </div>;
}

export function CurrentItinerary() {
  const [state, setState] = useState<{ plan: PlanResponse | null } | null>(null);
  useEffect(() => {
    const timer = window.setTimeout(() => setState({ plan: getCurrentPlan() }), 0);
    return () => window.clearTimeout(timer);
  }, []);
  const model = useMemo(() => state?.plan ? toJournal({ kind: "current", response: state.plan }) : null, [state]);
  if (model) return <JournalExperience journal={model} />;
  return <StatusFrame route="plan">{state === null ? <p role="status">Opening your itinerary…</p> :
    <>
      <h1 className="type-headline-md">No current itinerary in this tab</h1>
      <p>Return to your review or check recent saved trips to find a journey.</p>
      <div className="flex flex-wrap gap-x-5"><Link className="journal-underlined" href="/plan/review">Return to Review</Link>
        <Link className="journal-underlined" href="/trips/check">Check My Trips</Link></div>
    </>}
  </StatusFrame>;
}

type SavedState =
  | { kind: "loading" }
  | { kind: "saved"; trip: SavedTrip; response?: PlanResponse }
  | { kind: "missing" | "denied" | "unavailable"; requestId?: string; previous?: PlanResponse };

export function SavedItinerary({ id }: { id: string }) {
  const [state, setState] = useState<SavedState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [preview, setPreview] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    function temporaryFailure(requestId?: string) {
      const plan = getLatestPlan();
      setState({ kind: "unavailable", requestId,
        ...(plan?.itinerary_id === id && plan.outcome === "draft" ? { previous: plan } : {}) });
    }

    async function load() {
      try {
        if (!validId(id)) { setState({ kind: "missing" }); return; }
        const response = await fetch("/api/bff/itineraries/saved/" + id, { cache: "no-store", signal: controller.signal });
        const requestId = safeRequestId(response.headers.get("x-request-id"));
        if (controller.signal.aborted) return;
        if (response.status === 404 || response.status === 410) { setState({ kind: "missing", requestId }); return; }
        if (response.status === 401 || response.status === 403) { setState({ kind: "denied", requestId }); return; }
        const data: unknown = await response.json().catch(() => null);
        if (controller.signal.aborted) return;
        if (response.ok && isRecord(data) && data.itinerary_id === id && isRecord(data.draft) &&
          hasItinerary(data.draft.itinerary) && isRecord(data.draft.normalized_requirements)) {
          const plan = getLatestPlan();
          setState({ kind: "saved", trip: data as SavedTrip, ...(plan?.itinerary_id === id ? { response: plan } : {}) });
        } else {
          temporaryFailure(requestId);
        }
      } catch {
        if (!controller.signal.aborted) temporaryFailure();
      }
    }
    void load();
    return () => controller.abort();
  }, [id, attempt]);

  const model = useMemo(() => {
    if (state.kind === "saved") return toJournal(state);
    if (state.kind === "unavailable" && preview && state.previous) return toJournal({ kind: "preview", response: state.previous });
    return null;
  }, [state, preview]);
  if (model) return <JournalExperience journal={model} />;
  if (state.kind === "loading") return <StatusFrame><p role="status">Opening your saved itinerary…</p></StatusFrame>;
  if (state.kind === "saved") return null;

  const title = state.kind === "denied" ? "This itinerary is private" :
    state.kind === "missing" ? "Saved itinerary not found" : "Could not open the saved itinerary";
  return <StatusFrame>
    <h1 className="type-headline-md">{title}</h1>
    <p className="text-on-surface-variant">{state.kind === "denied" ? "The current local session does not have access to this itinerary." :
      state.kind === "missing" ? "The trip may have been removed, or this address may be incorrect." :
      "The saved itinerary service is temporarily unavailable. Try loading it again."}</p>
    <RequestReference requestId={state.requestId} />
    <div className="flex flex-wrap gap-3">
      {state.kind === "unavailable" && <>
        <SecondaryButton onClick={() => { setPreview(false); setState({ kind: "loading" }); setAttempt(attempt + 1); }}>Try again</SecondaryButton>
        {state.previous && <SecondaryButton onClick={() => setPreview(true)}>View earlier draft without photographs</SecondaryButton>}
      </>}
      <Link href="/trips/check" className="journal-underlined">Check My Trips</Link>
    </div>
  </StatusFrame>;
}
