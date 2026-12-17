"use client";

import { useEffect, useRef, useState } from "react";
import { isRecord } from "@/components/planner/planner-model";
import { validId } from "@/components/generation/planning";
import { buildAutomaticImageRetrievalRequest, MAX_IMAGES_PER_SITE, MAX_MANUAL_GALLERY_IMAGES, MAX_MANUAL_UPLOAD_BYTES } from "@/lib/api/guards";
import { JournalRequestError, journalRequest } from "@/lib/api/journal-client";
import type { PhotoRecord } from "@/lib/api/photo-records";
import type { ImageRetrievalResponse, RetrievedImage, SavedTrip, Schemas, UploadResult } from "@/lib/api/types";
import { destinationName, photosForAttraction, type AttractionPhotos, type Journal } from "@/components/itinerary/journal-model";

type KnownGallery = { id: string | null; linked: boolean; photos: string[]; complete: boolean; uncertain?: boolean;
  uploadUncertain?: boolean; removed?: string[] };
type GalleryRecords = Record<string, KnownGallery>;
const memory = new Map<string, GalleryRecords>();
const currentSearch = new Map<string, Record<string, RetrievedImage>>();
const inFlight = new Set<string>();
const supported = new Set(["image/jpeg", "image/png", "image/webp"]);

export function validateUpload(file: Pick<File, "size" | "type">): string | null {
  if (!file.size) return "Choose a file that contains a photograph.";
  if (file.size > MAX_MANUAL_UPLOAD_BYTES) return "Choose a photograph no larger than 5 MiB.";
  if (!supported.has(file.type)) return "Choose a JPEG, PNG or WebP photograph.";
  return null;
}

export function protectedPhotoIds(photo: PhotoRecord) {
  if (photo.source !== "manual") return null;
  const match = /^\/api\/bff\/manual\/([^/]+)\/([^/]+)\/(?:thumbnail|file)$/.exec(photo.src);
  return validId(match?.[1]) && validId(match?.[2]) ? { gallery: match[1], image: match[2] } : null;
}

function readRecords(key: string): GalleryRecords {
  const cached = memory.get(key);
  if (cached) return cached;
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (!isRecord(stored)) return {};
    return Object.fromEntries(Object.entries(stored).flatMap(([place, value]) => {
      if (!isRecord(value) || !(validId(value.id) || (value.id === null && value.uncertain === true)) ||
        !Array.isArray(value.photos)) return [];
      return [[place, { id: value.id, linked: value.linked === true, photos: value.photos.filter(validId).slice(0, MAX_MANUAL_GALLERY_IMAGES),
        complete: value.complete === true, uncertain: value.uncertain === true, uploadUncertain: value.uploadUncertain === true,
        removed: Array.isArray(value.removed) ? value.removed.filter(validId) : [] }]];
    }));
  } catch { return {}; }
}

function writeRecords(key: string, records: GalleryRecords) {
  memory.set(key, records);
  try { sessionStorage.setItem(key, JSON.stringify(records)); } catch { /* Existing session still authorizes this tab. */ }
}

function manualPhoto(id: string, image: string, name: string): PhotoRecord {
  const path = "/api/bff/manual/" + id + "/" + image;
  return { id: path, src: path + "/file", thumbnailSrc: path + "/thumbnail", alt: name + " · traveller photograph", source: "manual" };
}

function distinct<T>(values: T[], identity: (value: T) => string) {
  const seen = new Set<string>();
  return values.filter((value) => {
    const id = identity(value);
    if (seen.has(id)) return false;
    seen.add(id);
    return true;
  });
}

export function mergeGallery(gallery: AttractionPhotos, latest: RetrievedImage | undefined, known?: KnownGallery): AttractionPhotos {
  if (!latest && !known) return gallery;
  const returned = latest ? photosForAttraction(gallery.place, latest) : [];
  const previousAuto = gallery.photos.filter((photo) => photo.source === "automatic");
  const automatic = distinct([...returned.filter((photo) => photo.source === "automatic"), ...previousAuto], (photo) => photo.src)
    .slice(0, MAX_IMAGES_PER_SITE);
  const base = [...gallery.photos, ...returned].filter((photo) =>
    photo.source === "manual" && !known?.removed?.includes(protectedPhotoIds(photo)?.image ?? ""));
  const manual = known?.id ?
    [...base.filter((photo) => !known.complete || protectedPhotoIds(photo)?.gallery !== known.id),
      ...known.photos.map((id) => base.find((photo) => protectedPhotoIds(photo)?.image === id) ??
        manualPhoto(known.id!, id, destinationName(gallery.place)))] : base;
  return { ...gallery, photos: [...automatic, ...distinct(manual, (photo) => protectedPhotoIds(photo)?.image ?? photo.src)
    .slice(0, MAX_MANUAL_GALLERY_IMAGES)],
    status: latest?.status ?? gallery.status, partial: latest ? latest.status !== "found" || automatic.length < MAX_IMAGES_PER_SITE : gallery.partial };
}

function galleryFor(journal: Journal, records: GalleryRecords, destination: string): KnownGallery | undefined {
  const linkedId = journal.manualGalleryIds?.[destination];
  const known = Object.hasOwn(records, destination) ? records[destination] : undefined;
  if (!validId(linkedId)) return known;
  if (known?.id === linkedId) return { ...known, linked: true };
  return { id: linkedId, photos: [], linked: true, complete: false };
}

export function useGalleryWorkspace(base: Journal) {
  const scope = base.savedId ?? base.requestId;
  const key = "smart-itinerary.photos.v1:" + scope;
  const editable = Boolean(scope && (base.kind === "current" || base.kind === "saved"));
  const [records, setRecords] = useState<GalleryRecords>({});
  const [search, setSearch] = useState<Record<string, RetrievedImage>>({});
  const [busy, setBusy] = useState<"search" | "upload" | "delete" | null>(null);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    const timer = window.setTimeout(() => {
      if (editable) {
        setRecords(readRecords(key));
        setSearch(currentSearch.get(key) ?? {});
      }
    }, 0);
    return () => { active.current = false; window.clearTimeout(timer); };
  }, [editable, key]);

  function save(destination: string, record: KnownGallery) {
    const next = { ...readRecords(key), [destination]: record };
    writeRecords(key, next);
    if (active.current) setRecords(next);
  }

  async function operation<T>(kind: NonNullable<typeof busy>, work: () => Promise<T>): Promise<T> {
    if (!editable || inFlight.has(key)) throw new JournalRequestError(409, "gallery_operation_pending");
    inFlight.add(key);
    setBusy(kind);
    try { return await work(); }
    finally { inFlight.delete(key); if (active.current) setBusy(null); }
  }

  function retry(destination?: string) {
    return operation("search", async () => {
      const known = destination ? galleryFor(base, readRecords(key), destination) : undefined;
      const galleryId = destination && known?.id && (!base.savedId || known.linked) ? known.id : null;
      if (destination && !galleryId) throw new JournalRequestError(409, "gallery_link_required");
      const params = new URLSearchParams();
      if (base.savedId) params.set("itinerary_id", base.savedId);
      if (galleryId) params.set("gallery_id", galleryId);
      const raw = await journalRequest<ImageRetrievalResponse>(`/api/bff/itineraries/images${params.size ? "?" + params.toString() : ""}`, {
        method: "POST", body: JSON.stringify(buildAutomaticImageRetrievalRequest({ itinerary: base.itinerary })),
      });
      if (!isRecord(raw) || !Array.isArray(raw.images) || !raw.images.every((row) =>
        isRecord(row) && typeof row.destination_id === "string" && ["found", "missing", "unavailable"].includes(String(row.status))))
        throw new JournalRequestError(502, "unreadable_image_results");
      const valid = raw.images.filter((row) => base.attractions.some((item) => item.place.destination_id === row.destination_id));
      const next = { ...currentSearch.get(key) };
      let found = 0;
      for (const row of valid) {
        const place = base.attractions.find((item) => item.place.destination_id === row.destination_id)!.place;
        const returned = photosForAttraction(place, row);
        found += returned.filter((photo) => photo.source === "automatic").length;
        // Stored server photos are supplemented by prior usable search results on temporary failures.
        const previous = next[row.destination_id];
        const latest = row.status === "found" ? row.gallery?.length ? row.gallery : row.image_url ? [row] : [] : [];
        const images = [...latest, ...(previous?.gallery ?? [])];
        const gallery = distinct(images.filter((image) => image.source === "automatic" && (image.image_url ?? image.thumbnail_url)),
          (image) => (image.image_url ?? image.thumbnail_url)!).slice(0, MAX_IMAGES_PER_SITE);
        next[row.destination_id] = { ...row, gallery, manual_gallery: [], ...(row.source === "manual" && { image_url: null, thumbnail_url: null }) };
        if (known && galleryId && destination === row.destination_id) {
          const ids = returned.map(protectedPhotoIds).filter((id) => id?.gallery === galleryId).map((id) => id!.image);
          save(destination, { ...known, photos: Array.from(new Set(ids)).slice(0, MAX_MANUAL_GALLERY_IMAGES), complete: true,
            uploadUncertain: false, removed: [] });
        }
      }
      currentSearch.set(key, next);
      if (active.current) setSearch(next);
      return { count: found, attractions: valid.length };
    });
  }

  function upload(destination: string, file: File) {
    return operation("upload", async () => {
      const error = validateUpload(file);
      if (error) throw new JournalRequestError(422, "invalid_photograph");
      let known = galleryFor(base, readRecords(key), destination);
      if (known?.uncertain || known?.uploadUncertain)
        throw new JournalRequestError(409, known.uncertain ? "gallery_creation_unconfirmed" : "upload_unconfirmed");
      if ((known?.photos.length ?? 0) >= MAX_MANUAL_GALLERY_IMAGES) throw new JournalRequestError(409, "gallery_capacity");
      if (!known?.id && base.savedId) {
        const current = await journalRequest<SavedTrip>(`/api/bff/itineraries/saved/${base.savedId}`);
        if (current.itinerary_id !== base.savedId) throw new JournalRequestError(502, "unreadable_saved_trip");
        const linkedId = current.manual_gallery_ids?.[destination];
        if (validId(linkedId)) {
          known = { id: linkedId, linked: true, photos: [], complete: false };
          save(destination, known);
        }
      }
      if (!known?.id) {
        save(destination, { id: null, linked: false, photos: [], complete: false, uncertain: true });
        try {
          const body: Schemas["GalleryRequest"] = { itinerary: base.itinerary, destination_id: destination };
          const created = await journalRequest<{ gallery_id: string }>("/api/bff/manual/galleries", { method: "POST", body: JSON.stringify(body) }, 201);
          if (!validId(created.gallery_id)) throw new JournalRequestError(502, "gallery_creation_unconfirmed");
          known = { id: created.gallery_id, linked: false, photos: [], complete: true };
          save(destination, known);
        } catch (cause) {
          if (cause instanceof JournalRequestError && ([400, 401, 403, 404, 413, 415, 422].includes(cause.status) ||
            cause.code === "bff_vault_secret_missing")) {
            const next = { ...readRecords(key) };
            delete next[destination];
            writeRecords(key, next);
            if (active.current) setRecords(next);
          }
          throw cause;
        }
      }
      const id = known.id!;
      if (base.savedId && !known.linked) {
        await journalRequest(`/api/bff/itineraries/saved/${base.savedId}/galleries`, {
          method: "POST", body: JSON.stringify({ gallery_id: id } satisfies Schemas["GalleryAssociation"]),
        }, 204);
        known = { ...known, linked: true };
        save(destination, known);
      }
      const data = new FormData();
      data.append("photograph", file);
      const existing = known;
      save(destination, { ...existing, uploadUncertain: true });
      try {
        const uploaded = await journalRequest<UploadResult>(`/api/bff/manual/${id}`, { method: "POST", body: data }, 201);
        if (!validId(uploaded.image_id)) throw new JournalRequestError(502, "upload_unconfirmed");
        save(destination, { ...existing, photos: Array.from(new Set([...existing.photos, uploaded.image_id])).slice(0, MAX_MANUAL_GALLERY_IMAGES) });
      } catch (cause) {
        // These BFF vault errors occur before the upload is forwarded.
        if (cause instanceof JournalRequestError && ([400, 401, 403, 404, 409, 413, 415, 422].includes(cause.status) ||
          cause.code === "bff_vault_secret_missing" || cause.code.startsWith("gallery_vault"))) {
          save(destination, existing);
          throw cause;
        }
        throw new JournalRequestError(502, "upload_unconfirmed", cause instanceof JournalRequestError ? cause.requestId : undefined);
      }
    });
  }

  function remove(destination: string, photo: PhotoRecord) {
    return operation("delete", async () => {
      const ids = protectedPhotoIds(photo);
      const known = galleryFor(base, readRecords(key), destination);
      if (!ids || !known || known.id !== ids.gallery) throw new JournalRequestError(403, "gallery_access_denied");
      await journalRequest(`/api/bff/manual/${ids.gallery}/${ids.image}`, { method: "DELETE" }, 204);
      save(destination, { ...known, photos: known.photos.filter((item) => item !== ids.image),
        removed: Array.from(new Set([...(known.removed ?? []), ids.image])) });
    });
  }

  const links = Object.fromEntries(base.attractions.map(({ place }) => [place.destination_id, galleryFor(base, records, place.destination_id)]));
  const journal = { ...base, attractions: base.attractions.map((gallery) =>
    mergeGallery(gallery, search[gallery.place.destination_id], links[gallery.place.destination_id])) };
  return { journal, links, busy, editable, retry, upload, remove };
}

export type GalleryWorkspace = ReturnType<typeof useGalleryWorkspace>;
