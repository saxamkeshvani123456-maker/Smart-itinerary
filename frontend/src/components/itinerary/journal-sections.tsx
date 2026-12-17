"use client";

import { useRef, type ReactNode } from "react";
import { motion, useReducedMotion } from "motion/react";
import { AttractionThumbnail, formatPhotoCountLabel, MissingPhotoPlaceholder, PhotoAttribution } from "@/components/photography/photo-primitives";
import { MaterialIcon } from "@/components/ui/icon";
import { ProvenanceBadge } from "@/components/ui/chips";
import { getActivityFallbackIcon } from "@/lib/api/guards";
import type { AccommodationPlan, Activity, Destination, ItineraryDay } from "@/lib/api/types";
import { activityVisual, destinationName, displayDate, geography, timingNotes, type AttractionPhotos, type Journal } from "./journal-model";

export type OpenPhotos = (gallery: AttractionPhotos, index: number) => void;
const activityLabels = { sightseeing: "Sightseeing", transportation: "Transportation", meal: "Meal break", rest: "Rest",
  check_in: "Check-in", checkout: "Checkout", leisure: "Leisure" } as const;
const stayLabels = { auto: "Decide automatically", standard: "Standard", affordable: "Affordable", luxury: "Luxury", hostel: "Hostel", resort: "Resort" } as const;

export function WordList({ values, empty }: { values: string[]; empty?: string }) {
  return values.length ? <ul className="journal-word-list">{values.map((value, i) => <li key={i}>{value}</li>)}</ul> :
    empty ? <p className="type-body-md text-on-surface-variant">{empty}</p> : null;
}

function Card({ title, icon, children }: { title: string; icon?: string; children: ReactNode }) {
  return <section className="journal-card space-y-3">
    <div className="flex items-center gap-2">
      {icon && <MaterialIcon name={icon} className="text-primary text-title-lg" />}
      <h2 className="type-headline-sm wrap-anywhere">{title}</h2>
    </div>
    {children}
  </section>;
}

function DestinationBadge({ place, sample }: { place: Destination; sample: boolean }) {
  if (place.source === "discovered") return <ProvenanceBadge kind="optional-discovery" labelOverride={sample ? "Optional discovery" : "AI discovered"} />;
  return <ProvenanceBadge kind={place.mandatory ? "requested-attraction" : "user-provided"} labelOverride={place.mandatory ? "Mandatory visit" : "Requested"} />;
}

export function OverviewSection({ journal, openDay }: { journal: Journal; openDay: (day: number) => void }) {
  const data = journal.overview;
  const start = data?.starting_location ?? journal.requirements?.starting_location;
  const end = data?.ending_location ?? journal.requirements?.ending_location;
  const sequence = [
    ...(start ? [{ label: "Origin", value: start, stop: false }] : []),
    ...(data?.ordered_regions ?? []).map((value, index) => ({ label: `Stop ${index + 1}`, value, stop: true })),
    ...(end ? [{ label: data?.trip_type === "round_trip" ? "Return" : "End", value: end, stop: false }] : []),
  ];
  return <div className="journal-section-grid">
    <section className="journal-card space-y-5">
      <div className="space-y-2">
        <p className="journal-kicker">Ordered journey sequence</p>
        <h2 className="type-headline-md wrap-anywhere">{sequence.length ? sequence.map(({ value }) => value).join(" → ") : "Journey overview"}</h2>
      </div>
      {sequence.length > 0 && <ol className="journal-route-list" aria-label="Places in visiting order">
        {sequence.map(({ label, value, stop }, i) => <li key={i} className={stop ? "journal-route-stop" : ""}>
          <span className="type-label-md text-primary">{label}</span>
          <p className="type-title-md wrap-anywhere">{value}</p>
        </li>)}
      </ol>}
      <dl className="journal-facts">
        <div><dt>Start date</dt><dd>{data?.start_date ? displayDate(data.start_date) : "Date undecided"}</dd></div>
        <div><dt>End date</dt><dd>{data?.end_date ? displayDate(data.end_date) : "Date undecided"}</dd></div>
        <div><dt>Start</dt><dd>{start ?? "Undecided"}</dd></div>
        <div><dt>End</dt><dd>{end ?? "Undecided"}</dd></div>
      </dl>
    </section>
    <div className="grid gap-4 md:grid-cols-3">
      <Card title="Requested & Discovered">
        {journal.itinerary.destinations.length ? <ul className="divide-y divide-outline-variant">
          {journal.itinerary.destinations.map((place) => <li key={place.destination_id} className="flex flex-wrap items-center gap-2 py-2">
            <span className="min-w-0 flex-1 wrap-anywhere">{destinationName(place)}</span>
            <DestinationBadge place={place} sample={journal.kind === "sample"} />
          </li>)}
        </ul> : <p>No destinations were listed.</p>}
      </Card>
      <Card title="Planning Assumptions">
        <WordList values={journal.itinerary.planning_assumptions} empty="No planning assumptions were listed." />
      </Card>
      <Card title="Important Travel Notes">
        <p className="type-body-md text-on-surface-variant">Schedules and recommendations are estimates. Check local conditions and availability before travel.</p>
        <WordList values={journal.itinerary.warnings} />
      </Card>
    </div>
    <Card title="The journey at a glance" icon="calendar_month">
      <ol className="divide-y divide-outline-variant">
        {journal.days.map((day) => <li key={day.day_number}>
          <button className="journal-day-link" type="button" onClick={() => openDay(day.day_number)}>
            <span className="journal-day-label">Day {String(day.day_number).padStart(2, "0")}</span>
            <span className="flex-1 wrap-anywhere">{day.title}</span>
            <MaterialIcon name="arrow_forward" className="text-primary" />
          </button>
        </li>)}
      </ol>
    </Card>
  </div>;
}

function StayDetails({ stay }: { stay: AccommodationPlan }) {
  return <div className="space-y-2">
    <p className="type-label-lg">{stayLabels[stay.preference]}</p>
    {stay.area && <p className="wrap-anywhere">Suggested area: {stay.area}</p>}
    <WordList values={stay.requirements} />
  </div>;
}

function ActivityRow({ activity, journal, openPhotos }: { activity: Activity; journal: Journal; openPhotos: OpenPhotos }) {
  const visual = activityVisual(activity, journal);
  const photos = visual?.gallery?.photos ?? [];
  const timing = timingNotes(activity);
  return <li className="journal-activity">
    <div className="journal-clock">
      <time dateTime={activity.estimated_start_time}>{activity.estimated_start_time}</time>
      <span aria-hidden="true">–</span>
      <time dateTime={activity.estimated_end_time}>{activity.estimated_end_time}</time>
      <span className="type-body-sm text-on-surface-variant">{activity.estimated_duration_minutes} min</span>
    </div>
    <span className="journal-activity-icon" data-activity-type={activity.activity_type}>
      <MaterialIcon name={getActivityFallbackIcon(activity.activity_type)} />
    </span>
    <div className="min-w-0 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="journal-kicker">{activityLabels[activity.activity_type]}</span>
        {visual && (visual.place.source === "discovered" || activity.mandatory || visual.place.mandatory) &&
          <DestinationBadge place={{ ...visual.place, mandatory: activity.mandatory || visual.place.mandatory }} sample={journal.kind === "sample"} />}
      </div>
      <h3 className="type-title-lg wrap-anywhere">{activity.name}</h3>
      <p className="type-body-sm text-on-surface-variant wrap-anywhere">{activity.location}{timing ? ` · ${timing}` : ""}</p>
      <p className="type-body-md wrap-anywhere">{activity.description}</p>
      {activity.assumptions.length > 0 && <WordList values={activity.assumptions} />}
      {visual?.gallery && photos.length > 0 && <div className="mt-3 max-w-64">
        <AttractionThumbnail photo={photos[0]!} onClick={() => openPhotos(visual.gallery!, 0)} />
        <p className="mt-1 type-body-sm text-on-surface-variant">{formatPhotoCountLabel(photos.length)}</p>
      </div>}
      {visual && !photos.length && <p className="type-body-sm text-on-surface-variant">No photographs available</p>}
    </div>
  </li>;
}

function DayCard({ day, journal, openPhotos }: { day: ItineraryDay; journal: Journal; openPhotos: OpenPhotos }) {
  const reduced = useReducedMotion();
  return <motion.article key={day.day_number} initial={reduced ? false : { y: 8 }} animate={{ y: 0 }} transition={{ duration: 0.32 }}
    className="journal-card journal-day-card" aria-labelledby="day-title">
    <header className="journal-day-heading">
      <div className="flex flex-wrap items-center gap-2">
        <span className="journal-day-label">Day {String(day.day_number).padStart(2, "0")}</span>
        <span className="type-label-md capitalize text-primary">{day.day_type}</span>
        {day.date && <time dateTime={day.date} className="type-body-sm tabular-nums">{displayDate(day.date)}</time>}
      </div>
      <h2 id="day-title" tabIndex={-1} className="mt-3 type-headline-md wrap-anywhere">{day.title}</h2>
      <p className="mt-2 type-body-md text-on-surface-variant wrap-anywhere">{day.starting_location} → {day.ending_location}</p>
    </header>
    <p className="mt-4 type-body-sm text-on-surface-variant">Estimated activity times are local to the places shown.</p>
    <ol aria-label="Scheduled activities" className="journal-activity-list">
      {day.activities.map((activity) => <ActivityRow key={activity.activity_id} activity={activity} journal={journal} openPhotos={openPhotos} />)}
    </ol>
    {!day.activities.length && <p className="mt-4">No activities were scheduled for this day.</p>}
    {(day.overnight_location || day.accommodation || day.transportation_suggestions.length > 0) && <div className="journal-day-details">
      {day.transportation_suggestions.length > 0 && <section className="space-y-2">
        <h3 className="type-title-lg">Getting around</h3>
        <WordList values={day.transportation_suggestions} />
      </section>}
      {(day.overnight_location || day.accommodation) && <section className="space-y-2">
        <h3 className="type-title-lg">Overnight &amp; stay</h3>
        {day.overnight_location && <p className="wrap-anywhere">{day.overnight_location}</p>}
        {day.accommodation && <StayDetails stay={day.accommodation} />}
      </section>}
    </div>}
    {day.warnings.length > 0 && <section className="mt-5 space-y-2 rounded-lg border border-outline-variant bg-secondary-container/50 p-4">
      <h3 className="type-title-lg">Daily travel notes</h3><WordList values={day.warnings} />
    </section>}
  </motion.article>;
}

export function TimelineSection({ journal, activeDay, onDay, openPhotos }: {
  journal: Journal; activeDay: number; onDay: (day: number) => void; openPhotos: OpenPhotos;
}) {
  const card = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const day = journal.days.find((entry) => entry.day_number === activeDay) ?? journal.days[0];
  if (!day) return <p>No daily schedule was returned.</p>;
  return <div className="journal-timeline">
    <nav className="journal-day-nav" aria-label="Itinerary days">
      {journal.days.map((entry) => <button key={entry.day_number} type="button"
        aria-current={entry.day_number === day.day_number ? "step" : undefined}
        onClick={() => {
          onDay(entry.day_number);
          if (card.current && card.current.getBoundingClientRect().top < 120) card.current.scrollIntoView({ block: "start", behavior: reduced ? "instant" : "smooth" });
        }}>
        <span className="type-label-md tabular-nums">Day {String(entry.day_number).padStart(2, "0")}</span>
        <span className="journal-day-nav-title type-title-md wrap-anywhere">{entry.title}</span>
        {entry.date && <span className="journal-day-nav-date type-body-sm tabular-nums">{displayDate(entry.date)}</span>}
      </button>)}
    </nav>
    <div ref={card} className="min-w-0 scroll-mt-36"><DayCard key={day.day_number} day={day} journal={journal} openPhotos={openPhotos} /></div>
  </div>;
}

export function PhotosSection({ journal, openPhotos }: { journal: Journal; openPhotos: OpenPhotos }) {
  return <section className="space-y-5">
    <header className="space-y-1">
      <p className="journal-kicker">Attractions &amp; photographs</p>
      <h2 className="type-headline-md">Curated Attraction Galleries</h2>
    </header>
    {!journal.attractions.length && <p>No attractions were identified in this itinerary.</p>}
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      {journal.attractions.map((gallery) => {
        const { place, photos, status, partial } = gallery;
        const availability = photos.length ? (partial ? "Partial gallery" : "Photographs available") :
          status === "unavailable" ? "Photo lookup unavailable" : "No photographs available";
        return <article key={place.destination_id} className="journal-card space-y-4">
          <header className="space-y-2">
            <h3 className="type-headline-sm wrap-anywhere">{destinationName(place)}</h3>
            <p className="type-body-sm text-on-surface-variant wrap-anywhere">{geography(place)}</p>
            <DestinationBadge place={place} sample={journal.kind === "sample"} />
          </header>
          <p className="type-label-lg">{formatPhotoCountLabel(photos.length)}{photos.length && partial ? " · Partial gallery" : ""}</p>
          {photos.length ? <div className={photos.length === 1 ? "" : "grid grid-cols-2 gap-2"}>
            {photos.map((photo, index) => <AttractionThumbnail key={photo.id} photo={photo} onClick={() => openPhotos(gallery, index)} />)}
          </div> : <MissingPhotoPlaceholder label={availability} aspectClass="aspect-[4/3]" />}
          {photos.length > 0 && <PhotoAttribution photo={photos[0]!} />}
        </article>;
      })}
    </div>
  </section>;
}

export function TravelSection({ journal }: { journal: Journal }) {
  const modes = journal.overview?.transportation_modes ?? [];
  const hasTransit = journal.days.some((day) => day.transportation_suggestions.length || day.activities.some((activity) => activity.activity_type === "transportation"));
  const hasStay = journal.days.some((day) => day.overnight_location || day.accommodation);
  return <div className="grid gap-5 md:grid-cols-2">
    <Card title="Transportation Suggestions" icon="train">
      <p className="type-body-sm text-on-surface-variant">Suggested connections and routes. Check schedules before travelling.</p>
      <WordList values={modes} />
      {!hasTransit && modes.length === 0 && <p>No transportation suggestions were returned.</p>}
      {journal.days.map((day) => {
        const transfers = day.activities.filter((a) => a.activity_type === "transportation");
        return day.transportation_suggestions.length || transfers.length ? <div key={day.day_number} className="border-t border-outline-variant pt-3">
          <h3 className="type-title-md">Day {day.day_number} · {day.starting_location} → {day.ending_location}</h3>
          <WordList values={day.transportation_suggestions} />
          {transfers.map((transfer) => <p key={transfer.activity_id} className="mt-2 wrap-anywhere">{transfer.name} <span className="text-on-surface-variant">· {transfer.estimated_duration_minutes} min estimated</span></p>)}
        </div> : null;
      })}
    </Card>
    <Card title="Accommodation Plan" icon="bed">
      <p className="type-body-sm text-on-surface-variant">These are suggested areas and stay preferences. Confirm availability separately.</p>
      {journal.requirements && <p>Accommodation preference: {stayLabels[journal.requirements.accommodation]}</p>}
      {!hasStay && <p>No overnight accommodation was listed.</p>}
      {journal.days.filter((day) => day.overnight_location || day.accommodation).map((day) =>
        <div key={day.day_number} className="space-y-2 border-t border-outline-variant pt-3">
          <h3 className="type-title-md wrap-anywhere">Day {day.day_number}{day.overnight_location ? ` · ${day.overnight_location}` : ""}</h3>
          {day.accommodation && <StayDetails stay={day.accommodation} />}
        </div>)}
    </Card>
  </div>;
}
