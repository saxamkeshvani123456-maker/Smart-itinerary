"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { emptyDraft, isRecord, recoverDraft, toRequest, validateDetails, validatePreferences, type Draft, type GenerationHandoff, type Issues } from "./planner-model";

const storageKey = "smart-itinerary.planner.v1";
type Session = { draft: Draft; submissionId: string | null };
let memorySession: Session | null = null;

function persistSession(session: Session) {
  memorySession = session;
  try {
    if (JSON.stringify(session.draft) === JSON.stringify(emptyDraft)) sessionStorage.removeItem(storageKey);
    else sessionStorage.setItem(storageKey, JSON.stringify(session));
  } catch { /* A local draft still works while the tab stays open. */ }
}

function restore(): Session {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (isRecord(value)) return {
      draft: recoverDraft(value.draft),
      submissionId: typeof value.submissionId === "string" && /^[\da-f-]{36}$/i.test(value.submissionId)
        ? value.submissionId : null,
    };
  } catch {
    // The wizard still works with memory-only state.
  }
  return memorySession ?? { draft: emptyDraft, submissionId: null };
}

export function hasPlannerDraft() {
  return JSON.stringify(restore().draft) !== JSON.stringify(emptyDraft);
}

export function seedPlannerDraft(draft: Draft) {
  persistSession({ draft, submissionId: null });
}

export function clearPlannerSubmission(keys: readonly string[]) {
  const session = restore();
  if (session.submissionId && keys.includes(session.submissionId))
    persistSession({ ...session, submissionId: null });
}

function usePlannerState() {
  const [session, setSession] = useState<Session | null>(null);
  const [serverIssues, setServerIssues] = useState<Issues>({});
  const [handoff, setHandoff] = useState<GenerationHandoff | null>(null);
  useEffect(() => {
    const id = window.setTimeout(() => setSession(restore()), 0);
    return () => window.clearTimeout(id);
  }, []);
  useEffect(() => {
    if (session) persistSession(session);
  }, [session]);

  function update(changes: Partial<Draft>) {
    setSession((current) => {
      const previous = current?.draft ?? emptyDraft;
      const draft = { ...previous, ...changes };
      const sameRequest = JSON.stringify(toRequest(previous)) === JSON.stringify(toRequest(draft));
      return { draft, submissionId: sameRequest ? current?.submissionId ?? null : null };
    });
    setServerIssues((current) => Object.fromEntries(Object.entries(current).filter(([field]) =>
      field !== "body" && !Object.keys(changes).includes(field.split("[")[0]!))));
    setHandoff(null);
  }

  function reset() {
    setSession({ draft: emptyDraft, submissionId: null });
    setServerIssues({});
    setHandoff(null);
  }

  function submit(prepare: (key: string) => GenerationHandoff) {
    const key = session?.submissionId ?? crypto.randomUUID();
    const next = prepare(key);
    if (session) {
      const submitted = { ...session, submissionId: key };
      setSession(submitted);
      persistSession(submitted);
    }
    setHandoff(next);
    return next;
  }

  return { ready: session !== null, draft: session?.draft ?? emptyDraft, submissionId: session?.submissionId ?? null,
    update, reset, serverIssues, setServerIssues, handoff, submit };
}

const PlannerContext = createContext<ReturnType<typeof usePlannerState> | null>(null);

export function PlannerProvider({ children }: { children: ReactNode }) {
  const state = usePlannerState();
  return <PlannerContext.Provider value={state}>{children}</PlannerContext.Provider>;
}

export function usePlanner() {
  const state = useContext(PlannerContext);
  if (!state) throw new Error("PlannerProvider is missing.");
  return state;
}

export function PlannerGate({ step, children }: { step: "details" | "preferences" | "review"; children: ReactNode }) {
  const { ready, draft } = usePlanner();
  const router = useRouter();
  let redirect: string | null = null;
  if (ready && step !== "details") {
    if (Object.keys(validateDetails(draft)).length) redirect = "/plan";
    else if (step !== "preferences" && Object.keys(validatePreferences(draft)).length) redirect = "/plan/preferences";
  }
  useEffect(() => {
    if (redirect) router.replace(redirect);
  }, [redirect, router]);
  return ready && !redirect ? children : <main id="main-content" className="mx-auto max-w-5xl px-6 py-16" aria-busy="true">Opening your planner…</main>;
}
