"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { motion, useReducedMotion } from "motion/react";
import { SiteHeader } from "@/components/layout/site-header";
import { SiteFooter } from "@/components/layout/site-footer";
import { GalleryLightbox } from "@/components/photography/gallery-lightbox";
import { InlineAlert } from "@/components/ui/feedback";
import { EditorialTabs } from "@/components/ui/navigation";
import { MaterialIcon } from "@/components/ui/icon";
import { RequestReference } from "@/components/generation/request-reference";
import { safeRequestId } from "@/components/generation/planning";
import { JournalHero } from "./journal-hero";
import { OverviewSection, TimelineSection, TravelSection, WordList, type OpenPhotos } from "./journal-sections";
import type { Journal } from "./journal-model";
import { GalleryManager } from "@/components/galleries/gallery-manager";
import { useGalleryWorkspace } from "@/components/galleries/gallery-workspace";
import "./journal.css";

const tabs = [
  { value: "overview", label: "Overview" },
  { value: "day-by-day", label: "Day by Day" },
  { value: "photos", label: "Attractions & Photos" },
  { value: "travel-stay", label: "Travel & Stay" },
] as const;
type Tab = typeof tabs[number]["value"];
const isTab = (value: unknown): value is Tab => tabs.some((item) => item.value === value);
const photoLabels = { complete: "Available", partial: "Partially available", unavailable: "Unavailable", not_applicable: "Not applicable" };
const stageLabels = {
  generation_and_validation: "Generation and validation", save_itinerary: "Saving the itinerary",
  find_photographs: "Finding photographs", save_photograph_references: "Saving photograph references",
};

function Transparency({ journal }: { journal: Journal }) {
  const v = journal.validation;
  return <details className="journal-card journal-transparency">
    <summary><MaterialIcon name="info" /><span>Planning transparency</span><MaterialIcon className="journal-transparency-chevron" name="expand_more" /></summary>
    <div className="grid gap-6 pt-4 md:grid-cols-2">
      <section className="space-y-2">
        <h2 className="type-title-lg">Estimates and limitations</h2>
        <p>Travel times, schedules and recommendations remain estimates unless independently verified.</p>
        <WordList values={journal.limitations} />
        <h3 className="type-title-md">Planning assumptions</h3>
        <WordList values={journal.itinerary.planning_assumptions} empty="No additional assumptions were listed." />
        {(journal.itinerary.warnings.length > 0 || journal.planWarnings.length > 0) && <>
          <h3 className="type-title-md">Warnings</h3>
          <WordList values={[...journal.itinerary.warnings, ...journal.planWarnings.map((warning) => warning.message)]} />
        </>}
      </section>
      <section className="space-y-2">
        {v && <>
          <h2 className="type-title-lg">Planning checks</h2>
          <dl className="journal-facts">
            <div><dt>Response schema</dt><dd>{v.schema_valid ? "Valid" : "Invalid"}</dd></div>
            <div><dt>Internal consistency</dt><dd>{v.internal_consistency.replaceAll("_", " ")}</dd></div>
            <div><dt>Request constraints</dt><dd>{v.request_constraints.replaceAll("_", " ")}</dd></div>
            <div><dt>External verification</dt><dd>{v.external_verification.replaceAll("_", " ")}</dd></div>
          </dl>
          <WordList values={[...(v.issues ?? []).map((issue) => issue.message), ...(v.quality?.warnings ?? []).map((warning) => warning.message)]} />
        </>}
        {journal.photoAvailability && <p>Automatic photographs at planning time: {photoLabels[journal.photoAvailability]}.</p>}
        {journal.generation && <p>Planning profile: {journal.generation.prompt_version}{journal.replayed ? " · Replayed response" : ""}</p>}
        {journal.stages.length > 0 && <ul className="journal-word-list tabular-nums">
          {journal.stages.map((stage) => <li key={stage.stage}>{stageLabels[stage.stage]} · {stage.status.replaceAll("_", " ")} · {stage.duration_ms.toLocaleString("en")} ms</li>)}
        </ul>}
        {journal.totalDuration !== undefined && <p>Total planning time: {journal.totalDuration.toLocaleString("en")} ms</p>}
        <RequestReference requestId={safeRequestId(journal.requestId)} />
      </section>
    </div>
  </details>;
}

export function JournalExperience({ journal: base }: { journal: Journal }) {
  const workspace = useGalleryWorkspace(base);
  const journal = workspace.journal;
  const [tab, setTab] = useState<Tab>("overview");
  const [day, setDay] = useState(journal.days[0]?.day_number ?? 1);
  const [galleryId, setGalleryId] = useState<string | null>(null);
  const gallery = journal.attractions.find(({ place }) => place.destination_id === galleryId);
  const [photo, setPhoto] = useState(0);
  const [galleryOpen, setGalleryOpen] = useState(false);
  const trigger = useRef<HTMLElement | null>(null);
  const reduced = useReducedMotion();

  useEffect(() => {
    function syncLocation() {
      const url = new URL(window.location.href);
      const target = url.searchParams.get("tab");
      const selectedDay = Number(url.searchParams.get("day"));
      setTab(isTab(target) ? target : "overview");
      if (journal.days.some((entry) => entry.day_number === selectedDay)) setDay(selectedDay);
      else setDay(journal.days[0]?.day_number ?? 1);
    }
    const timer = window.setTimeout(syncLocation, 0);
    window.addEventListener("popstate", syncLocation);
    return () => { window.clearTimeout(timer); window.removeEventListener("popstate", syncLocation); };
  }, [journal.days]);

  function choose(next: Tab, index = day) {
    setTab(next);
    setDay(index);
    const url = new URL(window.location.href);
    if (next === "overview") url.searchParams.delete("tab");
    else url.searchParams.set("tab", next);
    if (next === "day-by-day" && index !== journal.days[0]?.day_number) url.searchParams.set("day", String(index));
    else url.searchParams.delete("day");
    window.history.replaceState(null, "", url);
  }

  const openPhotos: OpenPhotos = (selected, index) => {
    trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setGalleryId(selected.place.destination_id); setPhoto(index); setGalleryOpen(true);
  };

  const panels = {
    overview: <OverviewSection journal={journal} openDay={(index) => {
      choose("day-by-day", index);
      requestAnimationFrame(() => {
        document.getElementById("day-title")?.focus({ preventScroll: true });
        document.getElementById("journal-sections")?.scrollIntoView({ block: "start", behavior: reduced ? "instant" : "smooth" });
      });
    }} />,
    "day-by-day": <TimelineSection journal={journal} activeDay={day} onDay={(index) => choose("day-by-day", index)} openPhotos={openPhotos} />,
    photos: <GalleryManager workspace={workspace} openPhotos={openPhotos} />,
    "travel-stay": <TravelSection journal={journal} />,
  };

  return <div className="min-h-screen bg-surface text-on-surface">
    <SiteHeader variant="editorial" activeRoute={journal.kind === "saved" ? "trips" : journal.kind === "sample" ? "home" : "plan"} />
    <main id="main-content">
      <JournalHero journal={journal} />
      {(journal.savingUnconfirmed || journal.kind === "preview" || (journal.kind === "current" && !journal.savingUnconfirmed)) &&
        <div className="journal-wrap pt-5">
          <InlineAlert tone={journal.savingUnconfirmed || journal.kind === "preview" ? "warning" : "info"}
            title={journal.savingUnconfirmed ? "Saving could not be confirmed" : journal.kind === "preview" ? "Earlier planning draft" : "Available in this tab"}
            message={journal.kind === "preview" ? "This is the earlier planning response. Its saved record and photographs could not be confirmed."
              : journal.savingUnconfirmed ? "Keep this tab open to view your draft. Check My Trips for a saved copy."
              : "This itinerary has no confirmed saved ID."}
            action={<Link href="/trips/check" className="journal-underlined">Check My Trips</Link>} />
        </div>}
      <div id="journal-sections" className="scroll-mt-16">
        <EditorialTabs className="journal-tabs" items={tabs.map((item) => ({
          ...item, content: <motion.div key={item.value} initial={reduced ? false : { y: 5 }} animate={{ y: 0 }} transition={{ duration: 0.23 }}>
            {panels[item.value]}
          </motion.div>,
        }))} value={tab} onValueChange={(value) => { if (isTab(value)) choose(value); }} ariaLabel="Itinerary sections" />
      </div>
      <div className="journal-wrap space-y-5 pb-12">
        <Transparency journal={journal} />
        <div className="flex flex-wrap gap-x-5">
          <Link href="/plan" className="journal-underlined">{journal.kind === "sample" ? "Plan your own journey" : "Back to Planner"}</Link>
          {journal.kind !== "sample" && <Link href="/trips/check" className="journal-underlined">Check My Trips</Link>}
        </div>
      </div>
    </main>
    <SiteFooter />
    <GalleryLightbox open={galleryOpen} onOpenChange={(open) => {
      setGalleryOpen(open);
      if (!open) trigger.current?.focus({ preventScroll: true });
    }} photos={gallery?.photos ?? []} activeIndex={photo} onIndexChange={setPhoto}
      title={gallery ? gallery.place.recognized_name ?? gallery.place.original_destination ?? "Attraction photographs" : undefined} />
  </div>;
}
