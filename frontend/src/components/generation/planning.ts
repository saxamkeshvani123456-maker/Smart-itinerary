import type { PlanRequest, PlanResponse } from "@/lib/api/types";
import { isRecord, readIssues, type Issues } from "@/components/planner/planner-model";

export type PlanningError = { status: number; code: string; issues: Issues; requestId?: string };
export type PlanningState =
  | { kind: "missing" }
  | { kind: "submitting" | "planning"; startedAt: number }
  | { kind: "saved" | "unsaved" | "clarification" | "infeasible" | "persistence"; result: PlanResponse }
  | { kind: "uncertain"; startedAt: number; error?: PlanningError }
  | { kind: "failed"; startedAt: number; error: PlanningError };

export const validId = (value: unknown): value is string =>
  typeof value === "string" && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(value);

export function safeRequestId(value: unknown): string | undefined {
  return typeof value === "string" && /^[\w.:-]{1,128}$/.test(value) ? value : undefined;
}

export function hasItinerary(value: unknown): boolean {
  return isRecord(value) && typeof value.trip_title === "string" && typeof value.trip_summary === "string" &&
    Array.isArray(value.days) && Array.isArray(value.destinations) && Array.isArray(value.warnings) &&
    value.days.every((day) => isRecord(day) && typeof day.day_number === "number" &&
      typeof day.title === "string" && Array.isArray(day.activities) &&
      day.activities.every((item) => isRecord(item) && typeof item.name === "string" &&
        typeof item.estimated_start_time === "string"));
}

export function isPlanResponse(value: unknown): value is PlanResponse {
  if (!isRecord(value) || !isRecord(value.itinerary) || !hasItinerary(value.itinerary) ||
    value.schema_version !== "1.0" || !safeRequestId(value.request_id) ||
    !isRecord(value.normalized_requirements) || typeof value.normalized_requirements.starting_location !== "string" ||
    !Array.isArray(value.normalized_requirements.destinations) || !Number.isInteger(value.normalized_requirements.traveller_count) ||
    !isRecord(value.generation) || !isRecord(value.validation) ||
    !Array.isArray(value.data_limitations) || typeof value.total_duration_ms !== "number" ||
    typeof value.replayed !== "boolean" ||
    !["complete", "partial", "unavailable", "not_applicable"].includes(String(value.image_availability)) ||
    (value.itinerary_id != null && !validId(value.itinerary_id))) return false;

  const itinerary = value.itinerary;
  if (value.outcome === "draft" || value.outcome === "persistence_failed")
    return itinerary.planning_status === "draft" && Array.isArray(itinerary.days) && itinerary.days.length > 0;
  if (value.outcome === "clarification_required" || value.outcome === "infeasible") {
    const reasons = value.outcome === "clarification_required" ? itinerary.clarification_questions : itinerary.infeasibility_reasons;
    return itinerary.planning_status === value.outcome && Array.isArray(reasons) &&
      reasons.length > 0 && reasons.every((reason) => typeof reason === "string");
  }
  return false;
}

export function classifyResult(result: PlanResponse): PlanningState {
  switch (result.outcome) {
    case "draft": return { kind: result.itinerary_id ? "saved" : "unsaved", result };
    case "clarification_required": return { kind: "clarification", result };
    case "infeasible": return { kind: "infeasible", result };
    case "persistence_failed": return { kind: "persistence", result };
  }
}

export function interpretPlanningResponse(status: number, body: unknown, requestId: string | null, startedAt: number): PlanningState {
  if (isPlanResponse(body) &&
      ((status === 200 && body.outcome !== "persistence_failed") || (status === 503 && body.outcome === "persistence_failed"))) {
    return classifyResult(body);
  }
  const data = isRecord(body) ? body : {};
  const code = isRecord(data.error) && typeof data.error.code === "string" &&
    /^[a-z0-9_]{1,80}$/.test(data.error.code) ? data.error.code : "unexpected_response";
  const error = { status, code, issues: status === 422 ? readIssues(data) : {},
    requestId: safeRequestId(requestId) ?? safeRequestId(data.request_id) };
  if (status === 504 || (status >= 200 && status < 300) || code === "upstream_timeout")
    return { kind: "uncertain", startedAt, error };
  return { kind: "failed", startedAt, error };
}

export function canRetry(state: PlanningState, now = Date.now()): boolean {
  if (state.kind !== "uncertain" && state.kind !== "failed") return false;
  if (now < state.startedAt || now - state.startedAt >= 15 * 60_000) return false;
  return state.kind === "uncertain" || [502, 503].includes(state.error.status);
}

const storageKey = "smart-itinerary.planning.v1";
type StoredAttempt = {
  key: string;
  startedAt: number;
  result?: PlanResponse;
  failure?: { kind: "uncertain" | "failed"; status: number; code: string; requestId?: string };
};
const missing: PlanningState = { kind: "missing" };
const states = new Map<string, PlanningState>();
const listeners = new Set<() => void>();
let latestKey: string | null = null;
let latestResult: PlanResponse | null = null;
let currentPlan: PlanResponse | null = null;

function readAttempt(): StoredAttempt | null {
  try {
    const data: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (isRecord(data) && validId(data.key) && typeof data.startedAt === "number") {
      const failure = data.failure;
      return { key: data.key, startedAt: data.startedAt,
        ...(isPlanResponse(data.result) && { result: data.result }),
        ...(isRecord(failure) && (failure.kind === "uncertain" || failure.kind === "failed") &&
          typeof failure.status === "number" && Number.isInteger(failure.status) &&
          typeof failure.code === "string" && /^[a-z0-9_]{1,80}$/.test(failure.code) && {
          failure: { kind: failure.kind, status: failure.status, code: failure.code, requestId: safeRequestId(failure.requestId) },
        }),
      };
    }
  } catch {
    // A blocked or full storage area must not prevent in-tab operation.
  }
  return null;
}

function writeAttempt(attempt: StoredAttempt) {
  try { sessionStorage.setItem(storageKey, JSON.stringify(attempt)); } catch { /* In-memory state still works. */ }
}

function publish(key: string, state: PlanningState) {
  states.set(key, state);
  for (const listener of listeners) listener();
}

export function subscribePlanning(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function getPlanning(key: string | null) {
  return (key && states.get(key)) || missing;
}

export function getMissingPlanning() { return missing; }

export function restorePlanning(key: string) {
  if (states.has(key)) return;
  const attempt = readAttempt();
  if (attempt?.key !== key) return;
  if (attempt.result) {
    latestResult = attempt.result;
    publish(key, classifyResult(attempt.result));
  } else if (attempt.failure) {
    const { kind, ...details } = attempt.failure;
    publish(key, { kind, startedAt: attempt.startedAt, error: { ...details, issues: {} } });
  } else {
    publish(key, { kind: "uncertain", startedAt: attempt.startedAt });
  }
}

export function getLatestPlan(): PlanResponse | null {
  return latestKey ? latestResult : latestResult ?? readAttempt()?.result ?? null;
}

export function launchPlanning(key: string, request: PlanRequest, retry = false): boolean {
  restorePlanning(key);
  const state = getPlanning(key);
  if (retry ? !canRetry(state) : state.kind !== "missing") return false;
  const startedAt = retry && "startedAt" in state ? state.startedAt : Date.now();
  latestKey = key;
  latestResult = null;
  for (const [oldKey, oldState] of states) {
    if (oldKey !== key && oldState.kind !== "planning" && oldState.kind !== "submitting") states.delete(oldKey);
  }
  // Write the logical identity before issuing a request. The recoverable draft already lives in the planner.
  writeAttempt({ key, startedAt });
  publish(key, { kind: "submitting", startedAt });
  void executePlanning(key, request, startedAt);
  return true;
}

async function executePlanning(key: string, request: PlanRequest, startedAt: number) {
  let next: PlanningState;
  try {
    const pending = fetch("/api/bff/itineraries/plan", {
      method: "POST",
      headers: { "content-type": "application/json", "x-requested-with": "SmartItinerary", "idempotency-key": key },
      body: JSON.stringify(request),
      cache: "no-store",
    });
    publish(key, { kind: "planning", startedAt });
    const response = await pending;
    const body: unknown = await response.json().catch(() => null);
    next = interpretPlanningResponse(response.status, body, response.headers.get("x-request-id"), startedAt);
  } catch {
    next = { kind: "uncertain", startedAt };
  }
  if ("result" in next && key === latestKey) {
    latestResult = next.result;
    writeAttempt({ key, startedAt, result: next.result });
  } else if (key === latestKey && (next.kind === "failed" || next.kind === "uncertain") && next.error) {
    const { status, code, requestId } = next.error;
    writeAttempt({ key, startedAt, failure: { kind: next.kind, status, code, requestId } });
  }
  publish(key, next);
}

export function preserveCurrentPlan(result: PlanResponse) {
  currentPlan = result;
  try { sessionStorage.setItem("smart-itinerary.current-plan.v1", JSON.stringify(result)); } catch { /* In-memory result is available. */ }
}

export function getCurrentPlan(): PlanResponse | null {
  if (currentPlan) return currentPlan;
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem("smart-itinerary.current-plan.v1") ?? "null");
    if (isPlanResponse(value) && (value.outcome === "draft" || value.outcome === "persistence_failed")) return value;
  } catch { /* Fall back to the request result in memory. */ }
  const result = getLatestPlan();
  return result && (result.outcome === "draft" || result.outcome === "persistence_failed") && !result.itinerary_id ? result : null;
}

export function forgetSavedPlan(id: string) {
  const keys = new Set<string>();
  for (const [key, state] of states) {
    if ("result" in state && state.result.itinerary_id === id) {
      keys.add(key);
      publish(key, { kind: "missing" });
    }
  }
  if (latestResult?.itinerary_id === id) latestResult = null;
  if (currentPlan?.itinerary_id === id) currentPlan = null;
  try {
    const attempt = readAttempt();
    if (attempt?.result?.itinerary_id === id) {
      keys.add(attempt.key);
      sessionStorage.removeItem(storageKey);
    }
    const stored: unknown = JSON.parse(sessionStorage.getItem("smart-itinerary.current-plan.v1") ?? "null");
    if (isPlanResponse(stored) && stored.itinerary_id === id) sessionStorage.removeItem("smart-itinerary.current-plan.v1");
  } catch { /* In-memory result references were already cleared. */ }
  return [...keys];
}
