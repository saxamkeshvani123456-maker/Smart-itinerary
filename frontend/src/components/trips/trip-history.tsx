"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { forgetSavedPlan, validId } from "@/components/generation/planning";
import { RequestReference } from "@/components/generation/request-reference";
import { SiteHeader } from "@/components/layout/site-header";
import { SiteFooter } from "@/components/layout/site-footer";
import { SharedImageFrame } from "@/components/motion/motion-primitives";
import { isRecord, type Draft } from "@/components/planner/planner-model";
import { clearPlannerSubmission, hasPlannerDraft, seedPlannerDraft } from "@/components/planner/planner-state";
import { SecondaryButton } from "@/components/ui/button";
import { ConfirmationDialog, editorialToast, InlineAlert, SkeletonCard } from "@/components/ui/feedback";
import { MaterialIcon } from "@/components/ui/icon";
import { JournalRequestError, journalRequest, recoveryMessage } from "@/lib/api/journal-client";
import type { HydratedTripSummary } from "@/lib/api/saved-cards";
import type { SavedTrip } from "@/lib/api/types";
import { draftFromSavedRequirements, usableCover } from "./history-model";
import "@/components/galleries/gallery-manager.css";

const pageSize = 9;
type Page = { items: HydratedTripSummary[]; next_offset: number | null };
type Request = { offset: number; mode: "initial" | "more" | "refresh" };
type Failure = { message: string; requestId?: string };

function readPage(value: unknown): Page {
  if (!isRecord(value) || !Array.isArray(value.items) || !(value.next_offset === null ||
    (typeof value.next_offset === "number" && Number.isInteger(value.next_offset) && value.next_offset >= 0 && value.next_offset <= 10000)))
    throw new JournalRequestError(502, "invalid_trip_history");
  const items = value.items.filter((item): item is HydratedTripSummary =>
    isRecord(item) && validId(item.itinerary_id) && typeof item.trip_title === "string");
  return { items, next_offset: value.next_offset };
}

function TripCard({ trip, action, onRemove, onReuse }: { trip: HydratedTripSummary; action: boolean; onRemove: () => void; onReuse: () => void }) {
  const reduced = useReducedMotion();
  const cover = usableCover(trip.coverImage);
  const placeholder = <span className="flex min-h-28 flex-col items-center justify-center gap-2 type-body-sm text-on-surface-variant">
    <MaterialIcon name="landscape" className="text-headline-sm text-primary" /> No cover photograph
  </span>;
  const date = (value: string) => {
    const selected = new Date(value);
    return Number.isNaN(selected.getTime()) ? null : new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" }).format(selected);
  };
  const created = date(trip.created_at);
  const modified = date(trip.modified_at);
  return <motion.article layout={!reduced ? "position" : false} initial={reduced ? false : { y: 5 }}
    animate={{ y: 0 }} exit={reduced ? undefined : { opacity: 0, y: -5 }} transition={{ duration: .24 }}
    className="f19-trip-card">
    <div className="f19-trip-cover overflow-hidden bg-surface-container">
      {cover ? <SharedImageFrame src={cover} alt={trip.coverImage?.imageTitle ?? `Cover photograph for ${trip.trip_title}`}
        className="h-full w-full" fallback={placeholder} /> : <div className="flex h-full items-center justify-center">{placeholder}</div>}
    </div>
    <div className="f19-trip-body">
      <div className="space-y-2">
        <p className="journal-kicker">Saved to My Trips</p>
        <h2 className="type-headline-sm wrap-anywhere">{trip.trip_title}</h2>
        <p className="type-body-md wrap-anywhere">
          {[trip.durationDays != null ? `${trip.durationDays} ${trip.durationDays === 1 ? "day" : "days"}` : null,
            trip.travellerCount != null ? `${trip.travellerCount} ${trip.travellerCount === 1 ? "traveller" : "travellers"}` : null,
            (trip.destinations ?? []).join(" · ")].filter(Boolean).join(" · ")}
        </p>
        <p className="f19-trip-date type-body-sm text-on-surface-variant">
          {[created ? "Created " + created : null, modified && modified !== created ? "Updated " + modified : null].filter(Boolean).join(" · ")}
        </p>
        {trip.hydrationStatus === "fallback" && <p className="type-body-sm text-on-surface-variant">Trip details are temporarily unavailable.</p>}
        {cover && trip.coverImage?.attribution && <p className="type-body-sm text-on-surface-variant wrap-anywhere">{trip.coverImage.attribution}</p>}
      </div>
      <div className="f19-actions border-t border-outline-variant pt-3">
        <Link href={"/itineraries/" + trip.itinerary_id} className="inline-flex min-h-11 items-center rounded-full bg-primary px-4 type-label-lg text-on-primary focus-visible:ring-2 focus-visible:ring-primary">
          Open Itinerary
        </Link>
        <button className="journal-underlined type-body-sm" disabled={action} type="button" onClick={onReuse}>Use as starting point</button>
        <button className="min-h-11 text-error underline underline-offset-4 type-body-sm" disabled={action} type="button"
          aria-label={"Delete " + trip.trip_title} onClick={onRemove}>Delete</button>
      </div>
    </div>
  </motion.article>;
}

export function TripHistory() {
  const router = useRouter();
  const [trips, setTrips] = useState<HydratedTripSummary[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [request, setRequest] = useState<Request>({ offset: 0, mode: "initial" });
  const [status, setStatus] = useState<"loading" | "ready" | "unavailable" | "denied">("loading");
  const [problem, setProblem] = useState<Failure | null>(null);
  const [actionProblem, setActionProblem] = useState<Failure | null>(null);
  const [deletion, setDeletion] = useState<HydratedTripSummary | null>(null);
  const [reuse, setReuse] = useState<{ draft: Draft; title: string } | null>(null);
  const [acting, setActing] = useState(false);
  const lock = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const result = readPage(await journalRequest<unknown>(`/api/bff/itineraries/saved?limit=${pageSize}&offset=${request.offset}&hydrate=true`,
          { signal: controller.signal }));
        if (controller.signal.aborted) return;
        setTrips((current) => request.mode === "more" ?
          [...new Map([...current, ...result.items].map((item) => [item.itinerary_id, item])).values()] : result.items);
        setNext(result.next_offset === request.offset ? null : result.next_offset);
        setStatus("ready");
      } catch (error) {
        if (controller.signal.aborted) return;
        const denied = error instanceof JournalRequestError && [401, 403].includes(error.status);
        if (denied) { setTrips([]); setNext(null); }
        setProblem({ message: recoveryMessage(error), requestId: error instanceof JournalRequestError ? error.requestId : undefined });
        setStatus(denied ? "denied" : "unavailable");
      }
    }
    void load();
    return () => controller.abort();
  }, [request]);

  function load(offset: number, mode: Request["mode"]) {
    setProblem(null); setStatus("loading"); setRequest({ offset, mode });
  }

  function reportAction(error: unknown) {
    if (error instanceof JournalRequestError && [401, 403].includes(error.status)) {
      setTrips([]); setNext(null); setStatus("denied");
      setProblem({ message: recoveryMessage(error), requestId: error.requestId });
      return;
    }
    setActionProblem({ message: recoveryMessage(error), requestId: error instanceof JournalRequestError ? error.requestId : undefined });
  }

  async function remove(trip: HydratedTripSummary) {
    if (lock.current) return;
    lock.current = true; setActing(true); setActionProblem(null);
    try {
      await journalRequest(`/api/bff/itineraries/saved/${trip.itinerary_id}`, { method: "DELETE" }, 204);
      clearPlannerSubmission(forgetSavedPlan(trip.itinerary_id));
      setTrips((current) => current.filter((row) => row.itinerary_id !== trip.itinerary_id));
      heading.current?.focus({ preventScroll: true });
      editorialToast.success("Saved itinerary deleted");
      load(0, "refresh");
    } catch (error) { reportAction(error); trigger.current?.focus(); }
    finally { lock.current = false; setActing(false); }
  }

  function start(draft: Draft) { seedPlannerDraft(draft); router.push("/plan"); }

  async function prepare(trip: HydratedTripSummary) {
    if (lock.current) return;
    lock.current = true; setActing(true); setActionProblem(null);
    try {
      const detail = await journalRequest<SavedTrip>(`/api/bff/itineraries/saved/${trip.itinerary_id}`);
      const draft = detail.itinerary_id === trip.itinerary_id ? draftFromSavedRequirements(detail.original_requirements) : null;
      if (!draft) { setActionProblem({ message: "The original travel requirements are incomplete or exceed current planner limits." }); return; }
      if (hasPlannerDraft()) setReuse({ draft, title: trip.trip_title });
      else start(draft);
    } catch (error) { reportAction(error); }
    finally { lock.current = false; setActing(false); }
  }

  return <div className="min-h-screen flex flex-col bg-surface text-on-surface">
    <SiteHeader variant="editorial" activeRoute="trips" />
    <main id="main-content" className="journal-wrap flex-1 space-y-6 py-10 md:py-14">
      <header className="space-y-2 max-w-2xl">
        <p className="journal-kicker">Personal travel journal</p>
        <h1 ref={heading} tabIndex={-1} className="type-display-lg">My Trips</h1>
        <p className="type-body-lg text-on-surface-variant">Revisit your saved journeys or use their travel details to start a new plan.</p>
      </header>
      {status === "loading" && trips.length === 0 && <div role="status" className="f19-trip-grid">
        <span className="sr-only">Loading saved trips</span>
        {[0, 1, 2].map((value) => <SkeletonCard key={value} />)}
      </div>}
      {problem && <section className="journal-card space-y-4">
        <h2 className="type-headline-sm">{status === "denied" ? "Saved trip history is private" :
          trips.length ? "Could not load more saved trips" : "Saved trip history is currently unavailable"}</h2>
        <p>{problem.message}</p>
        <RequestReference requestId={problem.requestId} />
        <SecondaryButton onClick={() => load(request.offset, request.mode)}>Retry history</SecondaryButton>
      </section>}
      {actionProblem && <div><InlineAlert tone="error" title="Could not complete this action" message={actionProblem.message} />
        <RequestReference requestId={actionProblem.requestId} /></div>}
      {status === "ready" && trips.length === 0 && <section className="journal-card flex flex-col items-center gap-4 py-14 text-center">
        <MaterialIcon name="explore" className="text-headline-lg text-primary" />
        <h2 className="type-headline-md">Every great adventure begins with an idea.</h2>
        <p className="type-body-md text-on-surface-variant">Plan your first journey to start your travel journal.</p>
        <Link href="/plan" className="rounded-full bg-primary px-5 py-3 type-label-lg text-on-primary">Plan a Trip</Link>
      </section>}
      {trips.length > 0 && <div className="f19-trip-grid">
        <AnimatePresence initial={false}>
          {trips.map((trip) => <TripCard key={trip.itinerary_id} trip={trip} action={acting}
            onRemove={() => { trigger.current = document.activeElement as HTMLElement; setDeletion(trip); }}
            onReuse={() => { trigger.current = document.activeElement as HTMLElement; void prepare(trip); }} />)}
        </AnimatePresence>
      </div>}
      {next !== null && status !== "denied" && trips.length > 0 && <div className="text-center">
        <SecondaryButton loading={status === "loading"} loadingLabel="Loading saved trips…" onClick={() => load(next, "more")}>
          Load More Saved Trips
        </SecondaryButton>
      </div>}
    </main>
    <SiteFooter />
    <ConfirmationDialog open={Boolean(deletion)} onOpenChange={(open) => { if (!open) setDeletion(null); }}
      title="Delete saved itinerary?" description={deletion ? `${deletion.trip_title} will be removed from My Trips. Independently stored traveller photographs remain in their galleries.` : ""}
      confirmLabel="Delete saved trip" onConfirm={() => { if (deletion) void remove(deletion); }} />
    <ConfirmationDialog open={Boolean(reuse)} onOpenChange={(open) => { if (!open) setReuse(null); }}
      title="Replace your current planner draft?" description={reuse ? `Use the original requirements from ${reuse.title} to start a new itinerary. Your existing saved journey stays as it is.` : ""}
      confirmLabel="Use these requirements" cancelLabel="Keep my draft" destructive={false} onConfirm={() => { if (reuse) start(reuse.draft); }} />
  </div>;
}
