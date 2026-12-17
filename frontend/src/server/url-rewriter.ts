import type {
  GalleryImage,
  ImageRetrievalResponse,
  RetrievedImage,
  SavedTrip,
} from "@/lib/api/types";

const MANUAL_IMAGE_URL_REGEX =
  /\/api\/v1\/itineraries\/images\/manual\/([0-9a-f-]{36})\/([0-9a-f-]{36})\/(file|thumbnail)$/i;

export function buildSameOriginManualImageUrl(
  galleryId: string,
  imageId: string,
  variant: "file" | "thumbnail",
): string {
  return `/api/bff/manual/${galleryId}/${imageId}/${variant}`;
}

export function rewriteGalleryImageUrl(
  url: string | null | undefined,
): string | null | undefined {
  if (!url) return url;
  try {
    const parsed = url.startsWith("/")
      ? new URL(url, "http://127.0.0.1")
      : new URL(url);
    const match = parsed.pathname.match(MANUAL_IMAGE_URL_REGEX);
    if (!match) {
      return url;
    }
    const [, galleryId, imageId, variant] = match;
    if (!galleryId || !imageId || (variant !== "file" && variant !== "thumbnail")) {
      return url;
    }
    return buildSameOriginManualImageUrl(galleryId, imageId, variant);
  } catch {
    return url;
  }
}

function rewriteGalleryImage(image: GalleryImage): GalleryImage {
  if (image.source !== "manual") {
    return image;
  }
  return {
    ...image,
    image_url: rewriteGalleryImageUrl(image.image_url) ?? null,
    thumbnail_url: rewriteGalleryImageUrl(image.thumbnail_url) ?? null,
  };
}

export function rewriteRetrievedImage(item: RetrievedImage): RetrievedImage {
  return {
    ...item,
    image_url:
      item.source === "manual"
        ? (rewriteGalleryImageUrl(item.image_url) ?? null)
        : item.image_url,
    thumbnail_url:
      item.source === "manual"
        ? (rewriteGalleryImageUrl(item.thumbnail_url) ?? null)
        : item.thumbnail_url,
    gallery: item.gallery?.map(rewriteGalleryImage),
    manual_gallery: item.manual_gallery?.map(rewriteGalleryImage),
  };
}

export function rewriteImageRetrievalResponse(
  payload: ImageRetrievalResponse,
): ImageRetrievalResponse {
  return {
    ...payload,
    images: payload.images.map(rewriteRetrievedImage),
  };
}

export function rewriteSavedTripImages(trip: SavedTrip): SavedTrip {
  const automaticImages: Record<string, RetrievedImage> = {};
  for (const [destId, img] of Object.entries(trip.automatic_images)) {
    automaticImages[destId] = rewriteRetrievedImage(img);
  }
  return {
    ...trip,
    automatic_images: automaticImages,
  };
}
