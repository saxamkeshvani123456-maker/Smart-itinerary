"use client";

import { useCallback, useRef, useState } from "react";
import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { SharedImageFrame, preloadImageUrl } from "@/components/motion/motion-primitives";
import { ensureGsapRegistered, useLayeredParallax } from "@/lib/motion/gsap-choreography";
import { displayDate, destinationName, type Journal } from "./journal-model";

export function JournalHero({ journal }: { journal: Journal }) {
  const root = useRef<HTMLElement>(null);
  const [chosen, setChosen] = useState<{ id: string; src: string } | null>(null);
  const [displayedSrc, setDisplayedSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState<Set<string>>(() => new Set());
  const selection = useRef(0);
  const candidates = journal.attractions.flatMap(({ place, photos }) => {
    const available = photos.filter((entry) => !failed.has(entry.src));
    return available.length ? [{ place, photos: available }] : [];
  });
  const candidate = candidates.find(({ place }) => place.destination_id === chosen?.id) ?? candidates[0];
  const active = candidate ? {
    ...candidate,
    photo: candidate.photos.find((entry) => entry.src === chosen?.src) ?? candidate.photos[0]!,
  } : undefined;
  const markFailed = useCallback((src: string) => setFailed((current) => current.has(src) ? current : new Set([...current, src])), []);
  const displayed = !failed.has(displayedSrc ?? "") ? candidates.flatMap(({ place, photos }) =>
    photos.filter((photo) => photo.src === displayedSrc).map((photo) => ({ place, photo }))).at(0) : undefined;

  async function select(id: string, after?: string) {
    const revision = ++selection.current;
    const gallery = journal.attractions.find(({ place }) => place.destination_id === id);
    if (!gallery) return;
    const current = gallery.photos.findIndex((entry) => entry.src === after);
    const ordered = [...gallery.photos.slice(current + 1), ...gallery.photos.slice(0, current + 1)];
    for (const photo of ordered) {
      if (failed.has(photo.src)) continue;
      const loaded = await preloadImageUrl(photo.src);
      if (revision !== selection.current) return;
      if (loaded) { setChosen({ id, src: photo.src }); return; }
      markFailed(photo.src);
    }
  }

  useLayeredParallax(root);
  ensureGsapRegistered();
  useGSAP(() => {
    const media = gsap.matchMedia();
    media.add("(prefers-reduced-motion: no-preference)", () => {
      gsap.fromTo("[data-journal-title]", { y: 8, clipPath: "inset(0 0 5% 0)" },
        { y: 0, clipPath: "inset(0 0 0% 0)", duration: 0.58, ease: "power3.out", clearProps: "transform,clipPath" });
    });
    return () => { selection.current++; media.revert(); };
  }, { scope: root });

  const overview = journal.overview;
  const duration = overview?.duration_days ?? journal.days.length;
  const travellerCount = overview?.traveller_count ?? journal.requirements?.traveller_count;
  const dates = [overview?.start_date, overview?.end_date];
  const dateRange = dates[0] && dates[1] ? (dates[0] === dates[1] ? displayDate(dates[0]) : dates.map((date) => displayDate(date!)).join(" – ")) : null;
  const mode = journal.savedId ? "Saved to My Trips" : journal.kind === "sample" ? "Illustrative Sample Itinerary" :
    journal.savingUnconfirmed ? "Saving unconfirmed" : "Unsaved itinerary";

  return <section ref={root} className="journal-hero relative isolate flex items-end overflow-hidden bg-deep-forest text-warm-ivory" aria-labelledby="journal-title">
    <div className="journal-landscape absolute inset-0 -z-20" data-testid={active ? undefined : "neutral-hero"}>
      <svg viewBox="0 0 1440 460" preserveAspectRatio="xMidYMid slice" fill="none" aria-hidden="true" className="h-full w-full">
        <path d="M0 350 260 150 500 286 750 85 980 260 1190 152 1440 307v153H0Z" fill="#395349" />
        <path d="M0 397 280 260 510 350 810 200 1120 343 1440 247v213H0Z" fill="#243d34" />
        <path d="M-30 196c360-131 551 92 850-17s437-9 680-133M-28 228c371-128 562 84 857-20s441-18 671-138" stroke="#CF9874" strokeOpacity=".4" strokeDasharray="4 8" />
      </svg>
    </div>
    <div data-gsap-parallax data-gsap-parallax-speed="5" className="absolute -inset-y-4 inset-x-0 -z-10">
      {active && <SharedImageFrame src={active.photo.src} alt={active.photo.alt}
        className="h-full w-full !bg-transparent" imageClassName="object-[center_47%]" fetchPriority="high"
        width={active.photo.width ?? undefined} height={active.photo.height ?? undefined}
        crossfadeOnly onImageError={markFailed} onImageChange={setDisplayedSrc} fallback={<span aria-hidden="true" />} />}
    </div>
    <div className="journal-hero-shade absolute inset-0 -z-10" />
    <div className="journal-wrap w-full pb-8 pt-16 md:pb-9">
      <div className="flex flex-wrap gap-2">
        <span className="journal-status">{mode}</span>
        {duration > 0 && <span className="journal-hero-tag">{duration} {duration === 1 ? "day" : "days"}{overview ? ` · ${overview.overnight_stays} ${overview.overnight_stays === 1 ? "night" : "nights"}` : ""}</span>}
        {travellerCount && <span className="journal-hero-tag">{travellerCount} {travellerCount === 1 ? "traveller" : "travellers"}</span>}
        {overview && <span className="journal-hero-tag">{overview.trip_type === "round_trip" ? "Round trip" : "One way"}</span>}
      </div>
      <h1 id="journal-title" data-journal-title className="mt-4 max-w-5xl text-balance type-display-lg wrap-anywhere">{journal.title}</h1>
      <p className="mt-3 max-w-3xl type-body-lg text-warm-ivory wrap-anywhere">{journal.summary}</p>
      {dateRange && <p className="mt-2 type-label-md tabular-nums">{dateRange}</p>}
      <div className="mt-5 flex flex-wrap items-end justify-between gap-4">
        {displayed && <p className="max-w-full type-body-sm wrap-anywhere" data-testid="hero-photo-caption">
          {destinationName(displayed.place)}{displayed.photo.author ? ` · ${displayed.photo.author}` : ""}
          {displayed.photo.licenseName && displayed.photo.licenseUrl ? <> · <a href={displayed.photo.licenseUrl} target="_blank" rel="noreferrer" className="underline">{displayed.photo.licenseName}</a></> : null}
          {displayed.photo.sourcePage && <> · <a href={displayed.photo.sourcePage} target="_blank" rel="noreferrer" className="underline">Photo source</a></>}
        </p>}
        {(candidates.length > 1 || (active?.photos.length ?? 0) > 1) && <div role="group" aria-label="Switch hero destination photograph" className="journal-hero-options">
          {candidates.length > 1 && candidates.map(({ place }) => <button type="button" className="journal-hero-switch wrap-anywhere" key={place.destination_id}
            aria-pressed={active?.place.destination_id === place.destination_id} onClick={() => void select(place.destination_id)}>{destinationName(place)}</button>)}
          {active && active.photos.length > 1 && <button type="button" className="journal-hero-switch"
            onClick={() => void select(active.place.destination_id, active.photo.src)}>Next hero photograph</button>}
        </div>}
      </div>
    </div>
  </section>;
}
