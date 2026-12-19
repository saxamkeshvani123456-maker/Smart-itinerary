"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { motion, useReducedMotion } from "motion/react";
import { PrimaryButton, SecondaryButton } from "@/components/ui/button";
import { ConfirmationDialog, editorialToast, ErrorState, InlineAlert } from "@/components/ui/feedback";
import { MaterialIcon } from "@/components/ui/icon";
import { usePlanner } from "@/components/planner/planner-state";
import { toRequest } from "@/components/planner/planner-model";
import { buildAutomaticPlanRequest } from "@/lib/api/guards";
import { Compass, MountainBackdrop, useCompassChoreography } from "./compass";
import { canRetry, getMissingPlanning, getPlanning, launchPlanning, preserveCurrentPlan, restorePlanning, subscribePlanning, type PlanningError } from "./planning";
import { RequestReference } from "./request-reference";
import { DebugInspector } from "./debug-inspector";
import "./generation.css";

const checkTrips = "/trips/check";

function ActionLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-2.5 type-label-lg text-primary hover:border-primary focus-visible:ring-2 focus-visible:ring-primary">{children}</Link>;
}

function PendingJourney({ submitting }: { submitting: boolean }) {
  const stage = useCompassChoreography();
  const [leave, setLeave] = useState(false);
  const router = useRouter();

  return <main id="main-content" className="journey-stage relative isolate flex flex-1 items-center justify-center overflow-hidden px-5 py-16">
    <MountainBackdrop />
    <div ref={stage} className="relative flex w-full max-w-3xl flex-col items-center text-center">
      <Compass />
      <p className="mb-3 mt-7 type-label-md uppercase tracking-[.18em] text-primary">Intelligent itinerary composition</p>
      <h1 data-compass-headline className="max-w-xl text-balance type-display-lg">Crafting your perfect journey…</h1>
      <p role="status" data-compass-support className="mt-4 type-body-lg text-on-surface-variant">
        {submitting ? "Sending your travel requirements." : "Your planning request is in progress."}
      </p>
      <div role="progressbar" aria-label="Generating itinerary" className="journey-progress mt-7 h-1.5 w-full max-w-72 overflow-hidden rounded-full bg-surface-container-high">
        <span className="block h-full w-1/3 rounded-full bg-primary" />
      </div>
      <p className="mt-4 max-w-md type-body-sm text-on-surface-variant">
        Planning a journey can take several minutes. If you leave this page, your trip may still complete and appear in My Trips.
      </p>
      <SecondaryButton className="mt-7" onClick={() => setLeave(true)}>Return to Review</SecondaryButton>
    </div>
    <ConfirmationDialog open={leave} onOpenChange={setLeave} title="Leave the planning screen?"
      description="Your request may continue and save a trip after you leave. You can check My Trips or reopen this planning status from your review."
      confirmLabel="Return to Review" cancelLabel="Keep waiting" destructive={false}
      onConfirm={() => router.push("/plan/review")} />
  </main>;
}

function RecoveryPanel({ icon, title, description, children }: { icon: string; title: string; description: string; children?: ReactNode }) {
  const reduced = useReducedMotion();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [title]);
  return <main id="main-content" className="journey-stage relative isolate flex-1 overflow-hidden px-5 py-12 sm:py-20">
    <MountainBackdrop />
    <motion.div initial={reduced ? false : { y: 8 }} animate={{ y: 0 }} transition={{ duration: 0.28 }} className="relative mx-auto max-w-2xl rounded-xl border border-outline-variant bg-surface-container-lowest p-5 shadow-[var(--shadow-editorial)] sm:p-9">
      <header className="mb-6 space-y-3">
        <span className="inline-flex size-12 items-center justify-center rounded-full border border-primary/20 bg-primary-container text-primary">
          <MaterialIcon name={icon} className="text-title-lg" />
        </span>
        <h1 ref={heading} tabIndex={-1} className="text-balance type-headline-md">{title}</h1>
        <p className="type-body-md text-on-surface-variant">{description}</p>
      </header>
      {children}
    </motion.div>
  </main>;
}

const areaLabels = {
  internal: "Schedule & route consistency",
  request: "Requested itinerary constraints",
  uncertainty: "Place recognition certainty",
} as const;

function describeErrorTitle(error: PlanningError): string {
  if (error.status === 400 || error.status === 422) return "Requirements need review";
  if (error.status === 502 && error.code === "itinerary_validation_failed") return "Draft consistency check failed";
  if (error.status === 502) return "Unexpected planner response";
  if (error.status === 503 && (error.code === "bff_config_error" || error.code.endsWith("_not_configured")))
    return "Local configuration issue";
  if (error.status === 503) return "Planning service unavailable";
  if (error.status === 504 || error.code === "itinerary_timeout" || error.code === "ai_timeout") return "Planning time limit reached";
  return "Planning request details";
}

function describeError(error: PlanningError): string {
  switch (error.status) {
    case 400:
    case 422: return "Review your travel requirements and correct any issues before submitting again.";
    case 403: return "The local planning service did not authorize this request. Return to the review after checking local access.";
    case 409: return "This submission conflicts with an existing request. Check My Trips before editing and submitting an updated request.";
    case 413: return "The planning request was too large. Shorten your travel notes or preferences and review the trip again.";
    case 502:
      if (error.code === "itinerary_validation_failed") {
        return "Your travel requirements were accepted, but the AI planner could not produce a draft that passed our route, date, or schedule consistency checks. You can retry or simplify optional preferences.";
      }
      return "The AI planning provider returned an unusable response. Your travel details are unchanged—you can check My Trips or retry.";
    case 503:
      if (error.code === "bff_config_error" || error.code.endsWith("_not_configured")) {
        return "The local planning service is missing required server configuration. Check your backend and BFF environment settings before retrying.";
      }
      if (error.code === "ai_unavailable" && error.diagnostics?.correctionCount && error.diagnostics.validationIssues.length) {
        return "The first draft had validation issues, and the AI provider became unavailable while correcting them. Review the findings below or try again shortly.";
      }
      return "The planning service is temporarily unavailable. Check My Trips or try again shortly.";
    case 504: return "The planning request reached its time limit before finishing. Check My Trips before retrying.";
    default: return "The planning service could not complete this request. Your travel details are still available.";
  }
}

const issueReasons: Record<string, string> = {
  activity_overlap: "Two activities overlap in actual elapsed time.",
  activity_order: "An activity starts before an earlier listed activity.",
  activity_duration: "The stated duration disagrees with the scheduled clocks and time zones.",
  invalid_timing: "Only transportation can change the calendar day or time zone.",
  activity_outside_trip: "The scheduled arrival falls outside the trip.",
  unexpected_requested_destination: "The planner marked an origin, transfer or discovery as a user-requested destination.",
  invalid_requested_reference: "The destination reference does not agree with the requested label.",
  duplicate_requested_reference: "A requested destination was assigned more than one record.",
  duplicate_requested_label: "A requested label was represented more than once.",
  requested_destination_missing: "A requested destination is absent from the draft.",
  requested_destination_downgraded: "A requested destination was incorrectly marked optional.",
  destination_label_unresolved: "The destination identity and geography do not match the input.",
  destination_identity_unresolved: "The destination identity could not be established.",
  required_stop_unscheduled: "A requested city or region has no scheduled stop.",
  mandatory_visit_missing: "A specifically requested attraction has no scheduled mandatory visit.",
  sightseeing_reference: "The sightseeing activity has no matching named attraction record.",
  flight_connection_unspecified: "The proposed flight connection needs a gateway and transfer details.",
  lodging_during_transit: "A hotel stay was assigned to a night spent in transit.",
  overnight_count: "The lodging count differs from the number of scheduled stays.",
  overnight_missing: "The day has neither an overnight stay nor overnight travel.",
  route_discontinuity: "One day's endpoint disagrees with the following day's starting location.",
  route_anchor: "The route endpoint differs from the requested location.",
  route_endpoint: "The day's route endpoint differs from the trip overview.",
  return_leg_missing: "The round-trip return journey is missing.",
  requested_duration: "The draft does not match the requested trip duration.",
  day_count: "The number of scheduled days differs from the trip duration.",
  daily_date: "The activity day has an inconsistent calendar date.",
};

function issueLocation(path: string) {
  const activity = /^days\[(\d+)\]\.activities\[(\d+)\]/.exec(path);
  if (activity) return `Day ${Number(activity[1]) + 1}, activity ${Number(activity[2]) + 1}`;
  const day = /^days\[(\d+)\]/.exec(path);
  if (day) return `Day ${Number(day[1]) + 1}`;
  const destination = /^destinations\[(\d+)\]/.exec(path);
  if (destination) return `Destination record ${Number(destination[1]) + 1}`;
  return "Trip summary";
}

function utcOffset(minutes: number) {
  const magnitude = Math.abs(minutes);
  return `UTC${minutes < 0 ? "-" : "+"}${Math.floor(magnitude / 60)}${magnitude % 60 ? `:${String(magnitude % 60).padStart(2, "0")}` : ""}`;
}

function TechnicalDetails({ error }: { error: PlanningError }) {
  const diagnostics = error.diagnostics;
  const categories = diagnostics?.validationAreas.map((area) => areaLabels[area]) ?? [];
  return <details open={Boolean(diagnostics?.validationIssues.length)} className="my-4 rounded-lg border border-outline-variant bg-surface-container-low px-4 py-3 text-body-sm">
    <summary className="cursor-pointer font-label text-label-lg text-on-surface select-none">Technical details</summary>
    <dl className="mt-3 space-y-1.5 text-on-surface-variant">
      <div className="flex flex-wrap gap-x-2"><dt className="font-medium text-on-surface">Error code:</dt><dd className="font-mono">{error.code} · HTTP {error.status}</dd></div>
      {diagnostics?.model && <div className="flex flex-wrap gap-x-2"><dt className="font-medium text-on-surface">Model:</dt><dd>{diagnostics.model}</dd></div>}
      {diagnostics?.providerAttemptCount !== undefined && <div className="flex flex-wrap gap-x-2"><dt className="font-medium text-on-surface">Provider attempts:</dt><dd className="tabular-nums">{diagnostics.providerAttemptCount}</dd></div>}
      {diagnostics?.correctionCount !== undefined && <div className="flex flex-wrap gap-x-2"><dt className="font-medium text-on-surface">Correction attempts:</dt><dd className="tabular-nums">{diagnostics.correctionCount}</dd></div>}
      {categories.length > 0 && <div className="flex flex-wrap gap-x-2"><dt className="font-medium text-on-surface">Issue categories:</dt><dd>{categories.join(" · ")}</dd></div>}
    </dl>
    {diagnostics && diagnostics.validationIssues.length > 0 && <ul className="mt-3 space-y-3 text-on-surface-variant">
      {diagnostics.validationIssues.map((issue, idx) => (
        <li className="border-t border-outline-variant pt-3" key={`${issue.code}-${idx}`}>
          <p className="font-medium text-on-surface">{issueLocation(issue.path)}</p>
          <p>{issueReasons[issue.code] ?? issue.code.replaceAll("_", " ")}</p>
          {issue.schedule && <div className="mt-1 space-y-1 tabular-nums">
            {[issue.schedule.activity, issue.schedule.conflicting_activity].filter((window) => window !== undefined).map((window, index) => <p key={index}>
              Day {window.day_number}, activity {window.activity_number}: {window.start_time} ({utcOffset(window.start_utc_offset_minutes)}) to {window.end_day_number !== window.day_number && `Day ${window.end_day_number}, `}{window.end_time} ({utcOffset(window.end_utc_offset_minutes)})
            </p>)}
            {issue.schedule.overlap_minutes !== undefined && <p className="font-medium text-error">Overlap: {issue.schedule.overlap_minutes} minutes</p>}
            {issue.schedule.elapsed_minutes !== undefined && <p>Stated duration: {issue.schedule.activity.duration_minutes} min | Calculated: {issue.schedule.elapsed_minutes} min</p>}
            {issue.code === "activity_duration" && issue.schedule.elapsed_minutes === 0 && <p className="font-medium text-error">This entry starts and ends at the exact same time (0 elapsed minutes).</p>}
          </div>}
          <p className="mt-1 font-mono text-xs wrap-anywhere">{issue.code}{issue.path ? ` (${issue.path})` : ""}</p>
        </li>
      ))}
    </ul>}
  </details>;
}

export function GenerationScreen() {
  const { ready, draft, handoff, submissionId, setServerIssues } = usePlanner();
  const state = useSyncExternalStore(subscribePlanning, () => getPlanning(submissionId), getMissingPlanning);
  const router = useRouter();
  const [retryOpen, setRetryOpen] = useState(false);
  useEffect(() => { if (ready && submissionId) restorePlanning(submissionId); }, [ready, submissionId]);

  useEffect(() => {
    if (state.kind === "saved") router.replace("/itineraries/" + state.result.itinerary_id);
    if (state.kind === "unsaved") {
      preserveCurrentPlan(state.result);
      router.replace("/itineraries/current");
    }
  }, [state, router]);

  if (!ready) return <main id="main-content" role="status" className="mx-auto flex-1 px-6 py-16">Opening planning status…</main>;
  if (state.kind === "submitting" || state.kind === "planning") return <PendingJourney submitting={state.kind === "submitting"} />;

  if (state.kind === "saved" || state.kind === "unsaved") {
    return <main id="main-content" role="status" className="mx-auto flex-1 px-6 py-16">Opening your itinerary…</main>;
  }

  if (state.kind === "clarification" || state.kind === "infeasible") {
    const clarification = state.kind === "clarification";
    const notes = clarification ? state.result.itinerary.clarification_questions : state.result.itinerary.infeasibility_reasons;
    return <RecoveryPanel icon={clarification ? "forum" : "route"} title={clarification ? "A little more detail" : "This journey needs an adjustment"}
      description={clarification ? "The planner needs your input before it can build this itinerary." : "The planner could not fit your requirements into a workable itinerary."}>
      <ul className="mb-5 list-disc space-y-2 rounded-lg bg-surface-container-low px-8 py-4 wrap-anywhere">
        {notes.map((note, i) => <li key={i}>{note}</li>)}
      </ul>
      <RequestReference requestId={state.result.request_id} />
      <div className="mt-4 flex flex-wrap gap-3">
        <ActionLink href="/plan">{clarification ? "Edit trip details" : "Edit destinations or dates"}</ActionLink>
        <ActionLink href="/plan/preferences">Edit travel preferences</ActionLink>
      </div>
    </RecoveryPanel>;
  }

  if (state.kind === "persistence") {
    return <RecoveryPanel icon="bookmark" title="Your draft is ready"
      description="You can open your itinerary here. Saving to My Trips could not be confirmed.">
      <InlineAlert tone="warning" title="Saving unconfirmed" message="Check My Trips before submitting this journey again." />
      <RequestReference requestId={state.result.request_id} />
      <div className="mt-4 flex flex-wrap gap-3">
        <PrimaryButton onClick={() => {
          preserveCurrentPlan(state.result);
          router.push("/itineraries/current");
        }}>View usable itinerary</PrimaryButton>
        <ActionLink href={checkTrips}>Check My Trips</ActionLink>
        <ActionLink href="/plan">Return to Planner</ActionLink>
      </div>
    </RecoveryPanel>;
  }

  if (state.kind === "uncertain" || state.kind === "failed") {
    const uncertain = state.kind === "uncertain";
    const error = state.error;
    const retry = Boolean(submissionId && canRetry(state));
    return <RecoveryPanel icon={uncertain ? "hourglass_top" : "explore_off"}
      title={uncertain ? "Your planning outcome is uncertain" : "Your journey could not be planned"}
      description={uncertain ? "The response did not reach this tab. Your trip may already have been saved. Check My Trips before retrying." :
        error ? describeError(error) : "Your travel details are still available."}>
      {error && <ErrorState title={describeErrorTitle(error)}
        message={`Reference code: ${error.code} · HTTP ${error.status}`} />}
      {error && error.status === 422 && Object.keys(error.issues).length > 0 &&
        <ul className="my-4 list-disc space-y-1 pl-5 wrap-anywhere">
          {Object.entries(error.issues).map(([field, message]) => <li key={field}>{field.replaceAll("_", " ")}: {message}</li>)}
        </ul>}
      <RequestReference requestId={error?.requestId} />
      {error && <TechnicalDetails error={error} />}
      <DebugInspector request={toRequest(draft)} />
      {uncertain && !retry && <p className="type-body-sm text-on-surface-variant">The safe retry window has passed. Check My Trips for the saved journey.</p>}
      <div className="mt-4 flex flex-wrap gap-3">
        <ActionLink href={checkTrips}>Check My Trips</ActionLink>
        {retry && <SecondaryButton onClick={() => setRetryOpen(true)}>Retry this submission</SecondaryButton>}
        <Link href="/plan" className="planner-text-link" onClick={() => { if (error && error.status === 422) setServerIssues(error.issues); }}>Edit trip details</Link>
        <Link href="/plan/preferences" className="planner-text-link" onClick={() => { if (error && error.status === 422) setServerIssues(error.issues); }}>Edit preferences</Link>
      </div>
      <ConfirmationDialog open={retryOpen} onOpenChange={setRetryOpen} title="Retry this planning request?"
        description="Check My Trips first. This retry uses the original submission key for duplicate prevention. A restarted planning service may no longer remember it."
        confirmLabel="Retry request" cancelLabel="Keep checking" destructive={false}
        onConfirm={() => {
          if (!submissionId || !launchPlanning(submissionId, handoff?.request ?? buildAutomaticPlanRequest(toRequest(draft)), true))
            editorialToast.info("Retry is unavailable. Check My Trips for the outcome.");
        }} />
    </RecoveryPanel>;
  }

  return <RecoveryPanel icon="explore" title="Review your trip before planning"
    description="This page does not have a validated planning submission. Open the planner to review your trip and submit it.">
    <div className="flex flex-wrap gap-3">
      <ActionLink href="/plan/review">Return to Review</ActionLink>
      <ActionLink href={checkTrips}>Check My Trips</ActionLink>
    </div>
  </RecoveryPanel>;
}
