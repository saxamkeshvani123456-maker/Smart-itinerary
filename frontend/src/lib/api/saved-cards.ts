import type {
  GalleryImage,
  RetrievedImage,
  SavedTrip,
  TripSummary,
} from "./types";

export interface HydratedTripCover {
  imageUrl: string;
  thumbnailUrl: string;
  imageTitle: string | null;
  attribution: string | null;
  licenseName: string | null;
  licenseUrl: string | null;
  sourcePage: string | null;
  source: GalleryImage["source"];
}

export interface HydratedTripSummary extends TripSummary {
  durationDays: number | null;
  travellerCount: number | null;
  destinations: string[];
  coverImage: HydratedTripCover | null;
  manualGalleryCount: number;
  hydrationStatus: "hydrated" | "fallback";
}

export function extractCoverImage(
  automaticImages: Record<string, RetrievedImage> | undefined,
): HydratedTripCover | null {
  if (!automaticImages) return null;

  for (const item of Object.values(automaticImages)) {
    if (item.status !== "found") continue;
    const candidate = item.gallery?.[0] ?? item;
    const imageUrl = candidate.image_url ?? item.image_url;
    const thumbnailUrl = candidate.thumbnail_url ?? item.thumbnail_url ?? imageUrl;
    if (!imageUrl || !thumbnailUrl) continue;

    return {
      imageUrl,
      thumbnailUrl,
      imageTitle: candidate.image_title ?? item.image_title ?? null,
      attribution: candidate.attribution ?? item.attribution ?? null,
      licenseName: candidate.license_name ?? item.license_name ?? null,
      licenseUrl: candidate.license_url ?? item.license_url ?? null,
      sourcePage: candidate.source_page ?? item.source_page ?? null,
      source: candidate.source ?? item.source,
    };
  }
  return null;
}

export function extractHydratedTripCard(
  summary: TripSummary,
  detail?: SavedTrip | null,
): HydratedTripSummary {
  if (!detail) {
    return {
      ...summary,
      durationDays: null,
      travellerCount: null,
      destinations: [],
      coverImage: null,
      manualGalleryCount: 0,
      hydrationStatus: "fallback",
    };
  }

  const overview = detail.draft.itinerary.trip_overview;
  const requestedDestinations = detail.draft.itinerary.destinations
    .filter((d) => d.source === "requested")
    .map((d) => d.recognized_name ?? d.original_destination ?? "")
    .filter(Boolean);

  const fallbackReqDest = Array.isArray(detail.original_requirements.destinations)
    ? detail.original_requirements.destinations.filter(
        (v): v is string => typeof v === "string",
      )
    : [];

  return {
    ...summary,
    durationDays: overview?.duration_days ?? null,
    travellerCount: overview?.traveller_count ?? null,
    destinations:
      requestedDestinations.length > 0 ? requestedDestinations : fallbackReqDest,
    coverImage: extractCoverImage(detail.automatic_images),
    manualGalleryCount: Object.keys(detail.manual_gallery_ids ?? {}).length,
    hydrationStatus: "hydrated",
  };
}
