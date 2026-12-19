"use client";

import { useRef, useState } from "react";
import { SecondaryButton } from "@/components/ui/button";
import { isRecord } from "@/components/planner/planner-model";
import type { TravelRequirementsInput } from "@/lib/api/types";

function CodeBlock({ title, content }: { title: string; content: string }) {
  return <details className="rounded-lg border border-outline-variant p-3">
    <summary className="cursor-pointer type-label-lg">{title}</summary>
    <pre className="mt-3 max-h-[32rem] overflow-auto whitespace-pre-wrap break-words rounded bg-surface-container-high p-3 text-xs">{content}</pre>
  </details>;
}

export function DebugInspector({ request }: { request: TravelRequirementsInput }) {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState("");
  const pending = useRef(false);

  async function run() {
    if (pending.current) return;
    pending.current = true;
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const response = await fetch("/api/bff/itineraries/debug", {
        method: "POST",
        headers: { "content-type": "application/json", "x-requested-with": "SmartItinerary" },
        body: JSON.stringify(request), cache: "no-store",
      });
      const body: unknown = await response.json();
      if (!response.ok || !isRecord(body) || body.debug_only !== true) {
        setError(`Debug request could not be completed (HTTP ${response.status}). Check local backend configuration.`);
        return;
      }
      setResult(body);
    } catch {
      setError("The debug response could not be received from the local backend.");
    } finally {
      pending.current = false;
      setLoading(false);
    }
  }

  const draft = result && isRecord(result.draft) ? result.draft : null;
  const days = draft && Array.isArray(draft.days) ? draft.days.filter(isRecord) : [];
  const validation = result && isRecord(result.validation) ? result.validation : null;
  const issues = validation && Array.isArray(validation.issues) ? validation.issues.filter(isRecord) : [];
  const providerError = result && isRecord(result.error) ? result.error : null;
  return <section className="my-4 space-y-3 rounded-xl border border-outline-variant bg-surface-container-low p-4 text-left">
    <p className="type-title-md">Local AI debug</p>
    <p className="type-body-sm text-on-surface-variant">Run one new generation and inspect the returned values, including overlaps. Debug drafts are not saved to My Trips and use no automatic correction or retry.</p>
    <SecondaryButton loading={loading} loadingLabel="Waiting for Gemini..." onClick={() => void run()}>Run debug & view prompt / response</SecondaryButton>
    {error && <p role="alert" className="text-error type-body-sm">{error}</p>}
    {result && <div className="space-y-3">
      <p className="type-label-md text-primary">Debug result | {String(result.provider_attempt_count ?? 0)} provider attempt(s)</p>
      <p className="type-body-sm text-on-surface-variant wrap-anywhere">{typeof result.model === "string" && `Model: ${result.model}. `}{typeof result.request_id === "string" && `Request ID: ${result.request_id}`}</p>
      {providerError && <p role="alert" className="type-body-sm text-error">{String(providerError.code)} | HTTP {String(providerError.upstream_status ?? providerError.http_status)}</p>}
      {typeof result.system_instruction === "string" && <CodeBlock title={result.provider_attempt_count ? "System prompt sent to Gemini" : "Prepared system prompt (no provider attempt)"} content={result.system_instruction} />}
      {typeof result.user_input === "string" && <CodeBlock title={result.provider_attempt_count ? "User prompt sent to Gemini" : "Prepared user prompt (no provider attempt)"} content={result.user_input} />}
      {isRecord(result.response_schema) && <CodeBlock title="Response schema" content={JSON.stringify(result.response_schema, null, 2)} />}
      <CodeBlock title="Raw AI response" content={typeof result.raw_response === "string" && result.raw_response.length ? result.raw_response : "No generated text was received."} />
      {days.length > 0 && <div className="space-y-3">
        <h3 className="type-title-md">Draft schedule (uncorrected)</h3>
        {days.map((day, index) => <div key={index} className="rounded-lg border border-outline-variant p-3">
          <p className="type-label-lg">Day {String(day.day_number)} | {String(day.title ?? "")}</p>
          <p className="type-body-sm text-on-surface-variant">{String(day.starting_location ?? "")} to {String(day.ending_location ?? "")}</p>
          <ul className="mt-2 divide-y divide-outline-variant">
            {Array.isArray(day.activities) && day.activities.filter(isRecord).map((activity, i) => {
              const timing = isRecord(activity.timing) ? activity.timing : null;
              const endDay = timing && typeof timing.end_day_offset === "number" && typeof day.day_number === "number" ? day.day_number + timing.end_day_offset : day.day_number;
              return <li key={i} className="py-2 type-body-sm">
                <p className="font-medium">{i + 1}. {String(activity.name ?? "")}</p>
                <p className="tabular-nums">{String(activity.estimated_start_time ?? "")} to {endDay !== day.day_number ? `Day ${endDay} ` : ""}{String(activity.estimated_end_time ?? "")} | {String(activity.estimated_duration_minutes ?? "")} min</p>
                <p className="text-on-surface-variant">{String(activity.location ?? "")}{timing ? ` | UTC offsets ${String(timing.start_utc_offset_minutes)} to ${String(timing.end_utc_offset_minutes)} min` : ""}</p>
              </li>;
            })}
          </ul>
        </div>)}
      </div>}
      {issues.length > 0 && <div className="space-y-2">
        <h3 className="type-title-md">Validation findings (inspection only)</h3>
        {issues.map((issue, index) => <div key={index} className="rounded-lg border border-outline-variant p-3 type-body-sm">
          <p className="font-medium">{String(issue.code)} | {JSON.stringify(issue.path)}</p>
          <p>{String(issue.message ?? "")}</p>
          {isRecord(issue.schedule) && <pre className="mt-2 whitespace-pre-wrap break-words text-xs">{JSON.stringify(issue.schedule, null, 2)}</pre>}
        </div>)}
      </div>}
      {providerError && isRecord(providerError.diagnostics) && <CodeBlock title="Schema diagnostics" content={JSON.stringify(providerError.diagnostics, null, 2)} />}
    </div>}
  </section>;
}
