"use client";

import { useRef, useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { PrimaryButton, SecondaryButton } from "@/components/ui/button";
import { DestinationChip } from "@/components/ui/chips";
import { SelectablePreferenceCard } from "@/components/ui/card";
import { NumericStepper, TextAreaField } from "@/components/ui/form-controls";
import { ConfirmationDialog } from "@/components/ui/feedback";
import { MaterialIcon } from "@/components/ui/icon";
import { TextField } from "@/components/ui/input-field";
import { WizardStepper } from "@/components/ui/navigation";
import { ResilientLandingPhoto } from "@/components/landing/resilient-photo";
import { HERO_SLIDES } from "@/lib/landing-assets";
import { MAX_AVOID_PREFERENCES, MAX_DESTINATIONS } from "@/lib/api/guards";
import { useEditorialStagger } from "@/lib/motion/gsap-choreography";
import { accommodationOptions, emptyDraft, inclusiveDays, parseEntries, validateDetails, validatePreferences, type Draft, type Issues } from "./planner-model";
import { PlannerGate, usePlanner } from "./planner-state";
import "./planner.css";

const steps = [{ id: "details", label: "Trip Details" }, { id: "preferences", label: "Preferences" }, { id: "review", label: "Review" }];

export function PlannerStepper({ step }: { step: string }) {
  return <WizardStepper className="planner-steps" steps={steps} activeStepId={step} completedIds={steps.slice(0, steps.findIndex((s) => s.id === step)).map((s) => s.id)} />;
}

export function PlannerError({ children }: { children: ReactNode }) {
  const reduce = useReducedMotion();
  return children ? <motion.p role="alert" initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }} className="text-body-sm text-error wrap-anywhere">{children}</motion.p> : null;
}

const editorial = {
  details: { title: "Let’s plan your journey.", kicker: "Smart Trip Planner", copy: "Tell us where you’ll begin, where you want to go and who’s travelling. The rest is optional.", photo: HERO_SLIDES[2]! },
  preferences: { title: "Shape the rhythm of your days.", kicker: "Travel Preferences", copy: "From the way you stay to the experiences you avoid, the small details make a journey your own.", photo: HERO_SLIDES[3]! },
};

function SplitPage({ step, children }: { step: keyof typeof editorial; children: ReactNode }) {
  const { title, kicker, copy, photo } = editorial[step];
  const hero = useRef<HTMLElement>(null);
  useEditorialStagger(hero, "[data-gsap-stagger]");
  return (
    <main id="main-content" className="planner-split flex-1">
      <aside ref={hero} className="planner-editorial">
        <ResilientLandingPhoto src={photo.src} alt={photo.alt} width={photo.width} height={photo.height} fallbackTitle={photo.title} className="absolute inset-0" priority />
        <div className="planner-scrim" />
        <div className="relative space-y-4" data-gsap-stagger>
          <p className="type-label-md uppercase tracking-[.18em] text-white">{kicker}</p>
          <h1 className="type-display-lg text-balance">{title}</h1>
          <p className="max-w-sm text-body-lg text-white">{copy}</p>
        </div>
      </aside>
      <section className="planner-paper space-y-7">
        <PlannerStepper step={step} />
        {children}
      </section>
    </main>
  );
}

function ListEditor({ field, label, hint, placeholder, pending, setPending, issues }: {
  field: "destinations" | "avoid_preferences"; label: string; hint: string; placeholder: string;
  pending: string; setPending: (value: string) => void; issues: Issues;
}) {
  const { draft, update } = usePlanner();
  const [feedback, setFeedback] = useState("");
  const items = draft[field];
  const ordered = field === "destinations";
  function add(input: string) {
    const entries = parseEntries(input);
    const problem = listProblem(field, items, entries);
    if (problem || !entries.length) { setFeedback(problem || "Enter a value to add."); return; }
    update({ [field]: [...items, ...entries] });
    setPending("");
    setFeedback("");
  }
  function move(index: number, target: number) {
    const next = [...items];
    [next[index], next[target]] = [next[target]!, next[index]!];
    update({ [field]: next });
  }
  const occurrences = new Map<string, number>();
  return (
    <div className="space-y-3">
      <div className="flex items-end gap-2">
        <TextField id={field} label={label} placeholder={placeholder} value={pending} onChange={(e) => { setPending(e.target.value); setFeedback(""); }}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); add(pending); } }}
          onPaste={(e) => {
            const value = e.clipboardData.getData("text/plain");
            if (/\r?\n/.test(value)) { e.preventDefault(); add(value); }
          }} />
        <SecondaryButton type="button" onClick={() => add(pending)}>Add</SecondaryButton>
      </div>
      <p className="type-body-sm text-on-surface-variant">{hint}</p>
      <PlannerError>{feedback || issues[field]}</PlannerError>
      <ul className="flex flex-wrap gap-2" aria-label={ordered ? "Requested destinations" : "Avoid preferences"}>
        <AnimatePresence initial={false}>
          {items.map((item, index) => {
            const count = occurrences.get(item) ?? 0;
            occurrences.set(item, count + 1);
            return <li key={JSON.stringify([item, count])} className="min-w-0 max-w-full">
              <DestinationChip label={item} orderIndex={ordered ? index : undefined} className="planner-chip max-w-full"
                onRemove={() => { update({ [field]: items.filter((_, i) => i !== index) }); setFeedback(""); }}
                onMoveUp={ordered ? () => move(index, index - 1) : undefined} canMoveUp={index > 0}
                onMoveDown={ordered ? () => move(index, index + 1) : undefined} canMoveDown={index < items.length - 1} />
              <PlannerError>{issues[`${field}[${index}]`]}</PlannerError>
            </li>;
          })}
        </AnimatePresence>
      </ul>
    </div>
  );
}

function listProblem(field: "destinations" | "avoid_preferences", items: string[], entries: string[]) {
  const limit = field === "destinations" ? MAX_DESTINATIONS : MAX_AVOID_PREFERENCES;
  if (items.length + entries.length > limit) return `You can add up to ${limit} entries.`;
  if (entries.some((entry) => entry.length > 200)) return "Each entry can contain up to 200 characters.";
  return "";
}

function useFormStep(field: "destinations" | "avoid_preferences", next: string, validate: (draft: Draft) => Issues) {
  const { draft, update, serverIssues } = usePlanner();
  const router = useRouter();
  const [pending, setPending] = useState("");
  const [attempted, setAttempted] = useState(false);
  const entries = parseEntries(pending);
  const additionError = listProblem(field, draft[field], entries);
  const candidate = entries.length && !additionError ? { ...draft, [field]: [...draft[field], ...entries] } : draft;
  const local = { ...validate(candidate), ...(additionError && { [field]: additionError }) };
  const issues = { ...serverIssues, ...(attempted ? local : {}) };

  function advance(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAttempted(true);
    if (Object.keys(local).length) {
      const first = Object.keys(local)[0]!.split("[")[0]!;
      document.getElementById(first)?.focus();
      return;
    }
    if (entries.length) update({ [field]: candidate[field] });
    router.push(next);
  }
  return { pending, setPending, issues, advance, clearFormFeedback: () => setAttempted(false) };
}

function DetailsForm() {
  const { draft, update, reset } = usePlanner();
  const [resetOpen, setResetOpen] = useState(false);
  const { pending, setPending, issues, advance, clearFormFeedback } = useFormStep("destinations", "/plan/preferences", validateDetails);
  const days = inclusiveDays(draft.start_date, draft.end_date);
  const types = [["round_trip", "Round trip"], ["one_way", "One way"]] as const;
  return (
    <form noValidate className="space-y-7" onSubmit={advance}>
      <TextField id="starting_location" label="Starting location (required)" required leadingIcon="my_location"
        placeholder="e.g. Kyoto Station, Kyoto, Japan" maxLength={200} value={draft.starting_location}
        onChange={(e) => update({ starting_location: e.target.value })} error={issues.starting_location} />
      <ListEditor field="destinations" label="Destinations (required)" placeholder="e.g. Fushimi Inari Taisha, Kyoto"
        hint="Add places in your preferred order. You can paste one per line. The planner will organize the route around your requests and constraints."
        pending={pending} setPending={setPending} issues={issues} />
      <NumericStepper className="sm:w-fit" id="traveller_count" label="Traveller count (required)" value={draft.traveller_count} min={1} max={100}
        editable onChange={(traveller_count) => update({ traveller_count })} error={issues.traveller_count} />
      <fieldset className="space-y-4 rounded-xl border border-outline-variant bg-surface-container-low p-4 sm:p-6">
        <legend className="type-title-lg px-2">Dates, duration &amp; route type</legend>
        <p className="type-body-sm text-on-surface-variant">Optional. Leave dates flexible or let the planner decide the duration. Trips can span up to 14 calendar days.</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField type="date" id="start_date" label="Start date" value={draft.start_date} onChange={(e) => update({ start_date: e.target.value })} error={issues.start_date} />
          <TextField type="date" id="end_date" label="End date" value={draft.end_date} onChange={(e) => update({ end_date: e.target.value })} error={issues.end_date} />
        </div>
        <TextField id="trip_duration_days" label="Duration in days" inputMode="numeric" placeholder="Decide automatically"
          value={draft.trip_duration_days} onChange={(e) => update({ trip_duration_days: e.target.value })} error={issues.trip_duration_days}
          hint={!draft.trip_duration_days && days >= 1 && days <= 14 ? `${days} calendar days from your dates, including both endpoints.` : "Supply any two of the three timing fields to calculate the third at review."} />
        <fieldset className="space-y-2">
          <legend className="type-label-lg">Trip type</legend>
          <div className="grid grid-cols-2 gap-2">
          {types.map(([value, label]) => <label key={value} className="planner-choice justify-center">
              <input type="radio" name="trip_type" value={value} checked={(draft.trip_type ?? "round_trip") === value}
                onClick={() => { if (draft.trip_type !== value) update({ trip_type: value }); }}
                onChange={() => update({ trip_type: value })} /> {label}
            </label>)}
          </div>
          <PlannerError>{issues.trip_type}</PlannerError>
        </fieldset>
        <TextField id="ending_location" label="Ending location" maxLength={200} value={draft.ending_location}
          onChange={(e) => update({ ending_location: e.target.value })} error={issues.ending_location}
          hint={draft.trip_type === "one_way" ? "Leave blank if you don’t have a preferred endpoint." : "Leave blank to return to your starting location."} />
      </fieldset>
      <div className="planner-actions">
        <button type="button" className="planner-text-link" onClick={() => {
          if (pending || JSON.stringify(draft) !== JSON.stringify(emptyDraft)) setResetOpen(true);
        }}>Start over</button>
        <PrimaryButton type="submit">Continue to Preferences <MaterialIcon name="arrow_forward" /></PrimaryButton>
      </div>
      <ConfirmationDialog open={resetOpen} onOpenChange={setResetOpen} title="Clear this trip draft?"
        description="Your entered details and preferences will be cleared from this tab."
        confirmLabel="Clear draft" cancelLabel="Keep editing"
        onConfirm={() => { reset(); setPending(""); clearFormFeedback(); }} />
    </form>
  );
}

function PreferencesForm() {
  const { draft, update } = usePlanner();
  const { pending, setPending, issues, advance } = useFormStep("avoid_preferences", "/plan/review", validatePreferences);
  return (
    <form noValidate onSubmit={advance} className="space-y-8">
      <fieldset id="accommodation" tabIndex={-1} className="space-y-3">
        <legend className="type-headline-sm"><h2>Accommodation style</h2></legend>
        <p className="type-body-sm text-on-surface-variant">Optional guidance for planning your stay.</p>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {Object.entries(accommodationOptions).map(([key, [title, description]]) => {
            const value = key as NonNullable<Draft["accommodation"]>;
            return <SelectablePreferenceCard key={key} title={title} subtitle="" description={description}
              className="planner-accommodation" selected={(draft.accommodation ?? "auto") === value} onSelect={() => update({ accommodation: value })} />;
          })}
        </div>
        <PlannerError>{issues.accommodation}</PlannerError>
      </fieldset>
      <section className="space-y-3">
        <h2 className="type-headline-sm">Things to avoid</h2>
        <ListEditor field="avoid_preferences" label="Add an avoidance preference" placeholder="e.g. Overnight transfers"
          hint="Choose a suggestion or add your own. Up to 30 preferences." pending={pending} setPending={setPending} issues={issues} />
        <div className="flex flex-wrap gap-2">
          {["Crowded attractions", "Long drives", "Early starts"].map((suggestion) => {
            const selected = draft.avoid_preferences.includes(suggestion);
            return <button type="button" key={suggestion} aria-pressed={selected}
              disabled={!selected && draft.avoid_preferences.length >= MAX_AVOID_PREFERENCES}
              className="planner-choice" onClick={() => update({ avoid_preferences: selected ?
                draft.avoid_preferences.filter((value) => value !== suggestion) : [...draft.avoid_preferences, suggestion] })}>{suggestion}</button>;
          })}
        </div>
      </section>
      <TextAreaField id="special_instructions" label="Special instructions" value={draft.special_instructions} maxLength={4000}
        onChange={(e) => update({ special_instructions: e.target.value })} error={issues.special_instructions}
        hint="Add optional planning preferences. Accessibility, safety and availability should be checked independently before travel." />
      <p className="type-body-sm text-on-surface-variant flex gap-2"><MaterialIcon name="photo_camera" /> Destination photographs are included automatically when available.</p>
      <div className="planner-actions">
        <Link className="planner-text-link" href="/plan">Back to Trip Details</Link>
        <PrimaryButton type="submit">Review Your Journey <MaterialIcon name="arrow_forward" /></PrimaryButton>
      </div>
    </form>
  );
}

export function DetailsStep() { return <PlannerGate step="details"><SplitPage step="details"><DetailsForm /></SplitPage></PlannerGate>; }
export function PreferencesStep() { return <PlannerGate step="preferences"><SplitPage step="preferences"><PreferencesForm /></SplitPage></PlannerGate>; }
