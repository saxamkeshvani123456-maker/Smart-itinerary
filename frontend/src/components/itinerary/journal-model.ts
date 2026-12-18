import { formatActivityTimingSummary, formatUtcOffset, resolveActivityVisual, toPhotoRecordsFromRetrieved } from "@/lib/api/guards";
import type { PhotoRecord } from "@/lib/api/photo-records";
import type { Activity, Destination, GeneratedItinerary, ItineraryResult, PlanResponse, RetrievedImage, SavedTrip } from "@/lib/api/types";

type JournalSource =
  | { kind: "saved"; trip: SavedTrip; response?: PlanResponse }
  | { kind: "current"; response: PlanResponse }
  | { kind: "preview"; response: PlanResponse }
  | { kind: "sample"; itinerary: ItineraryResult; images: Record<string, RetrievedImage> };

export function destinationName(place: Destination) {
  return place.recognized_name || place.original_destination || geography(place) || "Unnamed destination";
}

export function geography(place: Destination) {
  return Array.from(new Set([place.city, place.region, place.country].filter(Boolean))).join(", ");
}

function webUrl(value: string | null | undefined, hostAllowed: (host: string) => boolean) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" && !url.username && !url.password && !url.port && hostAllowed(url.hostname)) return url.href;
  } catch { /* Malformed references are omitted. */ }
  return undefined;
}

function imageUrl(value: string | undefined, source: PhotoRecord["source"], sample: boolean) {
  if (!value) return undefined;
  if (source === "manual")
    return /^\/api\/bff\/manual\/[\da-f-]{36}\/[\da-f-]{36}\/(file|thumbnail)$/i.test(value) ? value : undefined;
  if (sample && /^\/images\/landing\/[a-z0-9-]+\.webp$/.test(value)) return value;
  return webUrl(
    value,
    (host) =>
      host === "upload.wikimedia.org" ||
      host === "thumb.wikimedia.org" ||
      host.endsWith(".wikimedia.org"),
  );
}

function safePhotos(photos: PhotoRecord[], sample: boolean) {
  const used = new Set<string>();
  return photos.flatMap((photo): PhotoRecord[] => {
    const src = imageUrl(photo.src, photo.source, sample);
    if (!src || used.has(src)) return [];
    used.add(src);
    const wiki = (host: string) => host === "commons.wikimedia.org" || host.endsWith(".wikipedia.org");
    return [{ ...photo, src, thumbnailSrc: imageUrl(photo.thumbnailSrc, photo.source, sample) ?? src,
      licenseUrl: webUrl(photo.licenseUrl, (host) => host === "creativecommons.org" || wiki(host)),
      sourcePage: webUrl(photo.sourcePage, wiki), filePage: webUrl(photo.filePage, wiki) }];
  });
}

export function photosForAttraction(place: Destination, image: RetrievedImage | undefined, sample = false) {
  return image?.destination_id === place.destination_id ?
    safePhotos(toPhotoRecordsFromRetrieved(image, destinationName(place)), sample) : [];
}

export function toJournal(source: JournalSource) {
  const sample = source.kind === "sample";
  const draft: GeneratedItinerary | undefined = source.kind === "saved" ? source.trip.draft :
    source.kind === "sample" ? undefined : source.response;
  const itinerary = source.kind === "sample" ? source.itinerary :
    source.kind === "saved" ? source.trip.draft.itinerary : source.response.itinerary;
  const response = source.kind === "saved" ? (source.response?.itinerary_id === source.trip.itinerary_id ? source.response : undefined) :
    source.kind === "sample" || source.kind === "preview" ? undefined : source.response;
  const providedImages = source.kind === "sample" ? source.images : source.kind === "saved" ? source.trip.automatic_images :
    source.kind === "current" ? source.response.automatic_images : undefined;
  const attractions = itinerary.destinations.filter((place) => place.destination_type === "attraction").map((place) => {
    const retrieved = providedImages?.[place.destination_id];
    // Both the map key and the returned attraction reference must match.
    const image = retrieved?.destination_id === place.destination_id ? retrieved : undefined;
    const photos = photosForAttraction(place, image, sample);
    return { place, photos, status: image?.status,
      partial: source.kind === "current" && (response?.missing_image_destination_ids?.includes(place.destination_id) ?? false) };
  });
  const days = [...itinerary.days].sort((a, b) => a.day_number - b.day_number);
  return {
    kind: source.kind, itinerary, attractions, days, overview: itinerary.trip_overview,
    title: itinerary.trip_title, summary: itinerary.trip_summary, requirements: draft?.normalized_requirements,
    savedId: source.kind === "saved" ? source.trip.itinerary_id : null,
    savingUnconfirmed: source.kind === "current" && source.response.outcome === "persistence_failed",
    manualGalleryIds: source.kind === "saved" ? source.trip.manual_gallery_ids : source.kind === "current" ? source.response.manual_gallery_ids : undefined,
    limitations: draft?.data_limitations ?? [],
    validation: draft?.validation,
    generation: draft?.generation,
    requestId: draft?.request_id,
    planWarnings: response?.warnings ?? [],
    photoAvailability: response?.image_availability,
    stages: response?.stages ?? [],
    totalDuration: response?.total_duration_ms,
    replayed: response?.replayed,
  };
}

export type Journal = ReturnType<typeof toJournal>;
export type AttractionPhotos = Journal["attractions"][number];

function placeParts(value: string) {
  return value
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .normalize("NFC")
    .split(",")
    .map((part) => part.trim().replace(/\s+/g, " ").toLowerCase())
    .filter(Boolean);
}

function placesConnect(first: string, second: string) {
  const a = placeParts(first);
  const b = placeParts(second);
  if (!a.length || !b.length) return false;
  if (a.join(" ") === b.join(" ")) return true;
  if (a[0] !== b[0]) return false;
  const [shorter, longer] = a.length <= b.length ? [a, b] : [b, a];
  let pos = 0;
  for (const part of longer) {
    if (part === shorter[pos]) pos += 1;
    if (pos === shorter.length) return true;
  }
  return false;
}

export function journeySequence(start: string | null | undefined, regions: string[], end: string | null | undefined, roundTrip: boolean) {
  const stops: string[] = [];
  for (const value of regions) {
    const cleaned = value.trim().replace(/\s+/g, " ");
    if (!cleaned) continue;
    const prev = stops.at(-1);
    if (prev && placesConnect(prev, cleaned)) {
      if (placeParts(cleaned).length > placeParts(prev).length) {
        stops[stops.length - 1] = cleaned;
      }
      continue;
    }
    stops.push(cleaned);
  }
  if (start && stops.length && placesConnect(stops[0]!, start)) stops.shift();
  if (end && stops.length && placesConnect(stops[stops.length - 1]!, end)) stops.pop();
  return [
    ...(start ? [{ label: "Origin", value: start, stop: false }] : []),
    ...stops.map((value, index) => ({ label: `Stop ${index + 1}`, value, stop: true })),
    ...(end ? [{ label: roundTrip ? "Return" : "End", value: end, stop: false }] : []),
  ];
}

export function activityVisual(activity: Activity, journal: Journal) {
  // A transport or meal can reference an attraction without depicting a visit.
  const base = resolveActivityVisual(activity, journal.itinerary, undefined);
  if (activity.activity_type === "sightseeing" && base.kind === "attraction")
    return { place: base.destination, gallery: journal.attractions.find(({ place }) => place.destination_id === base.destination.destination_id) };
  return null;
}

export function timingNotes(activity: Activity) {
  const timing = activity.timing;
  if (!timing) return null;
  const summary = formatActivityTimingSummary(timing);
  if (timing.start_utc_offset_minutes !== timing.end_utc_offset_minutes) return summary;
  return [summary, formatUtcOffset(timing.start_utc_offset_minutes)].filter(Boolean).join(" · ");
}

export function displayDate(date: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return date;
  const calendar = new Date(date + "T00:00:00Z");
  if (!Number.isFinite(calendar.getTime())) return date;
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(calendar);
}
