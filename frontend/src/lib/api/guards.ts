import type { PhotoRecord } from "./photo-records";
import type {
  Activity,
  ActivityTiming,
  ActivityType,
  Destination,
  ImageRetrievalRequest,
  ItineraryResult,
  PlanRequest,
  PlanResponse,
  RetrievedImage,
  TravelRequirementsInput,
} from "./types";

export const MAX_GENERATION_DAYS = 14;
export const MAX_DESTINATIONS = 50;
export const MAX_AVOID_PREFERENCES = 30;
/**
 * Centralized internal automatic photograph retrieval ceiling.
 * Not exposed as a user preference; injected internally on `/plan` and `/images`.
 */
export const AUTOMATIC_IMAGES_PER_SITE = 8 as const;
export const MAX_IMAGES_PER_SITE = AUTOMATIC_IMAGES_PER_SITE;
export const MAX_MANUAL_GALLERY_IMAGES = 8;
export const MAX_MANUAL_UPLOAD_BYTES = 5 * 1024 * 1024;

export const ACTIVITY_FALLBACK_ICONS: Record<ActivityType, string> = {
  sightseeing: "temple_buddhist",
  meal: "restaurant",
  transportation: "directions_transit",
  rest: "hotel",
  check_in: "luggage",
  checkout: "luggage",
  leisure: "explore",
};

/**
 * Strips `images_per_site` before calling endpoints that forbid extra fields
 * (`POST /api/v1/travel-requirements/validate` and `POST /api/v1/itineraries/generate`).
 */
export function toTravelRequirementsInput(
  request: TravelRequirementsInput & Partial<Pick<PlanRequest, "images_per_site">>,
): TravelRequirementsInput {
  const { images_per_site, ...requirements } = request;
  void images_per_site;
  return requirements;
}

/**
 * Applies the fixed internal `images_per_site: 8` retrieval policy to unified planning requests.
 */
export function buildAutomaticPlanRequest(
  requirements: TravelRequirementsInput,
): PlanRequest {
  const clean = toTravelRequirementsInput(requirements);
  return {
    ...clean,
    images_per_site: AUTOMATIC_IMAGES_PER_SITE,
  };
}

/**
 * Applies the fixed internal `images_per_site: 8` retrieval policy to standalone image searches.
 */
export function buildAutomaticImageRetrievalRequest(
  request: Omit<ImageRetrievalRequest, "images_per_site">,
): ImageRetrievalRequest {
  return {
    ...request,
    images_per_site: AUTOMATIC_IMAGES_PER_SITE,
  };
}

/**
 * `/travel-requirements/validate` permits >14 days, whereas `/generate` and `/plan`
 * reject durations above 14 days with HTTP 422 `itinerary_duration_unsupported`.
 */
export function isGenerationDurationSupported(
  tripDurationDays: number | null | undefined,
): boolean {
  if (tripDurationDays === null || tripDurationDays === undefined) {
    return true;
  }
  return Number.isInteger(tripDurationDays) && tripDurationDays >= 1 && tripDurationDays <= MAX_GENERATION_DAYS;
}

export function isDraftSaved(plan: Pick<PlanResponse, "itinerary_id" | "outcome">): boolean {
  return plan.outcome === "draft" && Boolean(plan.itinerary_id);
}

export function resolveActivityDestination(
  activity: Activity,
  itinerary: Pick<ItineraryResult, "destinations">,
): Destination | null {
  if (!activity.destination_id) {
    return null;
  }
  return (
    itinerary.destinations.find(
      (item) => item.destination_id === activity.destination_id,
    ) ?? null
  );
}

/**
 * Only `destination_type === "attraction"` receives automatic or manual image galleries.
 * Cities, regions, and unlinked activities cleanly return `null`.
 */
export function resolveActivityImages(
  activity: Activity,
  itinerary: Pick<ItineraryResult, "destinations">,
  automaticImages: Record<string, RetrievedImage> | undefined,
): RetrievedImage | null {
  const destination = resolveActivityDestination(activity, itinerary);
  if (!destination || destination.destination_type !== "attraction" || !automaticImages) {
    return null;
  }
  return automaticImages[destination.destination_id] ?? null;
}

export function getActivityFallbackIcon(activityType: ActivityType | string): string {
  return ACTIVITY_FALLBACK_ICONS[activityType as ActivityType] ?? "event";
}

/**
 * Converts a `RetrievedImage` (0–8 automatic photographs plus optional manual uploads)
 * into `PhotoRecord[]` without ever duplicating or padding photographs to reach a target.
 */
export function toPhotoRecordsFromRetrieved(
  retrieved: RetrievedImage | null | undefined,
  attractionName: string,
): PhotoRecord[] {
  if (!retrieved) return [];

  const seenSrc = new Set<string>();
  const records: PhotoRecord[] = [];
  const pushItem = (
    item: Partial<RetrievedImage> & {
      image_url?: string | null;
      thumbnail_url?: string | null;
      source?: "automatic" | "manual";
    },
    prefix: string,
    index: number,
  ) => {
    const src = item.image_url ?? item.thumbnail_url ?? null;
    if (!src || seenSrc.has(src)) return;
    seenSrc.add(src);
    records.push({
      id: `${retrieved.destination_id}-${prefix}-${index}`,
      src,
      thumbnailSrc: item.thumbnail_url ?? src,
      alt: item.image_title ? `${attractionName} — ${item.image_title}` : attractionName,
      source: item.source ?? retrieved.source ?? "automatic",
      imageTitle: item.image_title ?? null,
      author: item.author ?? null,
      attribution: item.attribution ?? null,
      licenseName: item.license_name ?? null,
      licenseUrl: item.license_url ?? null,
      sourcePage: item.source_page ?? null,
      filePage: item.file_page ?? null,
      width: item.width ?? null,
      height: item.height ?? null,
    });
  };

  const automaticItems = retrieved.gallery ?? [];
  if (automaticItems.length > 0) {
    automaticItems.forEach((item, index) => pushItem(item, "auto", index));
  } else if (retrieved.status === "found" && retrieved.image_url) {
    pushItem(retrieved, "auto", 0);
  }

  const manualItems = retrieved.manual_gallery ?? [];
  manualItems.forEach((item, index) =>
    pushItem({ ...item, source: "manual" }, "manual", index),
  );

  return records;
}

export type ResolvedActivityVisual =
  | {
      kind: "attraction";
      destination: Destination;
      retrieved: RetrievedImage | null;
      photos: PhotoRecord[];
    }
  | {
      kind: "icon";
      iconName: string;
      activityType: ActivityType;
    };

/**
 * Joins activities to actual destination IDs for sightseeing photography while mapping
 * meals, transit, rest, and non-attraction items to appropriate editorial icons.
 */
export function resolveActivityVisual(
  activity: Activity,
  itinerary: Pick<ItineraryResult, "destinations">,
  automaticImages: Record<string, RetrievedImage> | undefined,
): ResolvedActivityVisual {
  const destination = resolveActivityDestination(activity, itinerary);
  if (destination && destination.destination_type === "attraction") {
    const retrieved = automaticImages?.[destination.destination_id] ?? null;
    const photos = toPhotoRecordsFromRetrieved(
      retrieved,
      destination.recognized_name ?? activity.name,
    );
    return {
      kind: "attraction",
      destination,
      retrieved,
      photos,
    };
  }

  return {
    kind: "icon",
    iconName: getActivityFallbackIcon(activity.activity_type),
    activityType: activity.activity_type,
  };
}

export function formatUtcOffset(minutes: number): string {
  const sign = minutes >= 0 ? "+" : "-";
  const abs = Math.abs(minutes);
  const hours = Math.floor(abs / 60);
  const mins = abs % 60;
  return mins === 0
    ? `UTC${sign}${hours}`
    : `UTC${sign}${hours}:${String(mins).padStart(2, "0")}`;
}

export function formatActivityTimingSummary(timing: ActivityTiming | null | undefined): string | null {
  if (!timing) return null;
  const parts: string[] = [];
  if (timing.end_day_offset > 0) {
    parts.push(`+${timing.end_day_offset}d arrival`);
  } else if (timing.end_day_offset < 0) {
    parts.push(`${timing.end_day_offset}d arrival`);
  }
  if (timing.start_utc_offset_minutes !== timing.end_utc_offset_minutes) {
    parts.push(
      `${formatUtcOffset(timing.start_utc_offset_minutes)} → ${formatUtcOffset(timing.end_utc_offset_minutes)}`,
    );
  }
  return parts.length > 0 ? parts.join(" · ") : null;
}
