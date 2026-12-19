"use client";

import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { PrimaryButton, SecondaryButton } from "@/components/ui/button";
import { ProvenanceBadge } from "@/components/ui/chips";
import { InlineAlert } from "@/components/ui/feedback";
import { MaterialIcon } from "@/components/ui/icon";
import type { NormalizedTravelRequirements, TravelValidationResult } from "@/lib/api/types";
import { useEditorialStagger } from "@/lib/motion/gsap-choreography";
import { accommodationOptions, generationHandoff, isRecord, isValidationResult, readIssues, toRequest, type Issues } from "./planner-model";
import { PlannerGate, usePlanner } from "./planner-state";
import { PlannerStepper } from "./planner-forms";
import { DebugInspector } from "@/components/generation/debug-inspector";
import { getMissingPlanning, getPlanning, launchPlanning, restorePlanning, subscribePlanning } from "@/components/generation/planning";

type ReviewStatus =
  | { kind: "loading" }
  | { kind: "ready"; result: TravelValidationResult }
  | { kind: "error"; message: string; issues: Issues; requestId?: string };

type Field = keyof NormalizedTravelRequirements;
const labels: Record<Field, string> = {
  starting_location: "Starting location", destinations: "Requested destinations", traveller_count: "Travellers",
  start_date: "Start date", end_date: "End date", trip_duration_days: "Duration", trip_type: "Trip type",
  ending_location: "Ending location", accommodation: "Accommodation style", avoid_preferences: "Things to avoid",
  special_instructions: "Special instructions",
};
const routeFields = ["starting_location", "destinations", "traveller_count", "trip_type", "ending_location"] as const;
const timingFields = ["start_date", "end_date", "trip_duration_days", "accommodation", "avoid_preferences", "special_instructions"] as const;
const preferences = ["accommodation", "avoid_preferences", "special_instructions"];

function valueText(field: Field, result: TravelValidationResult): ReactNode {
  const normalized = result.normalized_requirements;
  const value = normalized[field];
  if (value === null) return field === "special_instructions" ? "None added" : "To be decided automatically";
  if (field === "trip_type") return normalized.trip_type === "round_trip" ? "Round trip" : "One way";
  if (field === "trip_duration_days") return `${value} ${value === 1 ? "day" : "days"}`;
  if (field === "accommodation") return accommodationOptions[normalized.accommodation][0];
  if (Array.isArray(value)) return value.length ? <ol className="list-decimal pl-5">{value.map((item, index) => <li key={index}>{item}</li>)}</ol> : "None added";
  return value;
}

function ReviewCard({ title, fields, result, children }: { title: string; fields: readonly Field[]; result: TravelValidationResult; children: ReactNode }) {
  return <section data-gsap-stagger className="rounded-xl border border-outline-variant bg-surface-container-lowest p-5 sm:p-6">
    <h2 className="type-headline-sm">{title}</h2>
    <dl className="mt-4 divide-y divide-outline-variant">
      {fields.map((field) => {
        const derived = Object.hasOwn(result.derived_values, field);
        const defaulted = Object.hasOwn(result.applied_defaults, field);
        const unresolved = result.normalized_requirements[field] === null && field !== "special_instructions";
        return <div key={field} className="space-y-1.5 py-3">
          <dt className="flex flex-wrap items-center gap-x-3 gap-y-1 type-label-lg">
            {labels[field]}
            {unresolved ? <ProvenanceBadge kind="default" labelOverride="Undecided" /> :
              <ProvenanceBadge kind={derived ? "derived" : defaulted ? "default" : "user-provided"} />}
          </dt>
          <dd className="type-body-md whitespace-pre-wrap wrap-anywhere">{valueText(field, result)}</dd>
        </div>;
      })}
    </dl>
    <div className="mt-2 flex flex-wrap gap-x-4">{children}</div>
  </section>;
}

function NormalizedReview({ result }: { result: TravelValidationResult }) {
  const container = useRef<HTMLDivElement>(null);
  useEditorialStagger(container);
  return <div ref={container} className="space-y-5">
    {result.warnings.length > 0 && <div className="space-y-2">
      {result.warnings.map((warning, index) => (
        <InlineAlert key={index} tone="warning" title={labels[warning.field]} message={warning.message} />
      ))}
    </div>}
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <ReviewCard title="Route & Travellers" fields={routeFields} result={result}>
        <Link className="planner-text-link" href="/plan">Edit trip details</Link>
      </ReviewCard>
      <ReviewCard title="Timing & Preferences" fields={timingFields} result={result}>
        <Link className="planner-text-link" href="/plan">Edit timing</Link>
        <Link className="planner-text-link" href="/plan/preferences">Edit preferences</Link>
      </ReviewCard>
    </div>
  </div>;
}

function ReviewContent() {
  const { draft, setServerIssues, submissionId, submit } = usePlanner();
  const original = useMemo(() => toRequest(draft), [draft]);
  const router = useRouter();
  const [status, setStatus] = useState<ReviewStatus>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const submitting = useRef(false);
  const previous = useSyncExternalStore(subscribePlanning, () => getPlanning(submissionId), getMissingPlanning);

  useEffect(() => { if (submissionId) restorePlanning(submissionId); }, [submissionId]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    async function validate() {
      let requestId: string | undefined;
      try {
        const response = await fetch("/api/bff/travel-requirements/validate", {
          method: "POST",
          headers: { "content-type": "application/json", "x-requested-with": "SmartItinerary" },
          body: JSON.stringify(original), signal: controller.signal, cache: "no-store",
        });
        requestId = response.headers.get("x-request-id") ?? undefined;
        const body: unknown = await response.json().catch(() => null);
        if (!active) return;
        if (!requestId && isRecord(body) && typeof body.request_id === "string") requestId = body.request_id;
        if (response.ok && isValidationResult(body)) {
          setStatus({ kind: "ready", result: body });
        } else {
          const issues = response.status === 422 ? readIssues(body) : {};
          const message = response.status === 422 ? "Check the highlighted trip requirements." :
            response.status === 504 ? "Validation took too long. Try again." :
            response.ok ? "The validation response could not be read. Try again." :
            "The planning service could not validate your trip. Try again.";
          setStatus({ kind: "error", message, issues, requestId });
        }
      } catch {
        if (!active) return;
        setStatus({ kind: "error", message: controller.signal.aborted ?
          "Validation took too long. Try again." : "Could not connect to the planning service. Try again.", issues: {}, requestId });
      } finally {
        window.clearTimeout(timeout);
      }
    }
    void validate();
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, [original, attempt]);

  return <main id="main-content" className="mx-auto w-full max-w-5xl flex-1 space-y-7 px-5 py-10 md:px-10 md:py-14">
    <div className="mx-auto w-fit"><PlannerStepper step="review" /></div>
    <header className="space-y-3 text-center">
      <h1 className="type-display-lg">Review Your Journey</h1>
      <p className="mx-auto max-w-xl type-body-lg text-on-surface-variant">Check your travel details and see what the planner has calculated before preparing your itinerary.</p>
    </header>
    {status.kind === "loading" && <p role="status" className="text-center py-8">Checking your trip requirements…</p>}
    {status.kind === "error" && <div className="space-y-4 rounded-xl border border-outline-variant bg-surface-container-lowest p-5" role="alert">
      <h2 className="type-headline-sm">Your trip could not be validated</h2>
      <p>{status.message}</p>
      <ul className="space-y-1">
        {Object.entries(status.issues).map(([field, message]) => {
          const [base, index] = field.split("[");
          return <li key={field} className="wrap-anywhere">
            {field === "body" ? message : <Link className="planner-text-link" href={preferences.includes(base!) ? "/plan/preferences" : "/plan"}
              onClick={() => setServerIssues(status.issues)}>{labels[base as Field]}{index ? ` (${Number(index.slice(0, -1)) + 1})` : ""} · {message}</Link>}
          </li>;
        })}
      </ul>
      {status.requestId && <p className="type-body-sm wrap-anywhere">Support request ID: {status.requestId}</p>}
      <SecondaryButton onClick={() => { setStatus({ kind: "loading" }); setAttempt(attempt + 1); }}>Try validation again</SecondaryButton>
    </div>}
    {status.kind === "ready" && <><NormalizedReview result={status.result} /><DebugInspector request={original} /></>}
    <div className="planner-actions">
      <Link href="/plan/preferences" className="planner-text-link"
        onClick={() => { if (status.kind === "error") setServerIssues(status.issues); }}>Back to Preferences</Link>
      {previous.kind !== "missing" ?
        <Link className="planner-text-link" href="/plan/generating">View Planning Status</Link> :
      <PrimaryButton disabled={status.kind !== "ready"} onClick={() => {
        if (status.kind !== "ready" || submitting.current) return;
        submitting.current = true;
        const handoff = submit((key) => generationHandoff(original, status.result, key));
        launchPlanning(handoff.idempotencyKey, handoff.request);
        router.push("/plan/generating");
      }}>Generate My Itinerary <MaterialIcon name="arrow_forward" /></PrimaryButton>}
    </div>
  </main>;
}

function CurrentReview() {
  const { draft } = usePlanner();
  return <ReviewContent key={JSON.stringify(draft)} />;
}

export function ReviewStep() {
  return <PlannerGate step="review"><CurrentReview /></PlannerGate>;
}
