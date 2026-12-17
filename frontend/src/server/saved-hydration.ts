import {
  extractHydratedTripCard,
  type HydratedTripSummary,
} from "@/lib/api/saved-cards";
import type { SavedPage, SavedTrip, TripSummary } from "@/lib/api/types";

export const SAVED_CACHE_TTL_MS = 30_000;
export const SAVED_CACHE_MAX_ENTRIES = 64;

export interface HydratedSavedPage {
  items: HydratedTripSummary[];
  next_offset: number | null;
}

export class PrivateSavedTripCache {
  private readonly cache = new Map<string, { expiresAt: number; value: SavedTrip }>();
  private readonly inFlight = new Map<string, Promise<SavedTrip | null>>();
  private readonly ttlMs: number;
  private readonly maxEntries: number;

  constructor(
    ttlMs = SAVED_CACHE_TTL_MS,
    maxEntries = SAVED_CACHE_MAX_ENTRIES,
  ) {
    this.ttlMs = ttlMs;
    this.maxEntries = maxEntries;
  }

  private key(ownerHash: string, itineraryId: string): string {
    return `${ownerHash}:${itineraryId}`;
  }

  getCached(ownerHash: string, itineraryId: string): SavedTrip | null {
    const cacheKey = this.key(ownerHash, itineraryId);
    const hit = this.cache.get(cacheKey);
    if (!hit) return null;
    if (hit.expiresAt <= Date.now()) {
      this.cache.delete(cacheKey);
      return null;
    }
    this.cache.delete(cacheKey);
    this.cache.set(cacheKey, hit);
    return hit.value;
  }

  setCached(ownerHash: string, itineraryId: string, value: SavedTrip): void {
    const cacheKey = this.key(ownerHash, itineraryId);
    this.cache.set(cacheKey, {
      expiresAt: Date.now() + this.ttlMs,
      value,
    });
    while (this.cache.size > this.maxEntries) {
      const oldest = this.cache.keys().next().value;
      if (oldest === undefined) break;
      this.cache.delete(oldest);
    }
  }

  invalidate(ownerHash: string, itineraryId: string): void {
    const key = this.key(ownerHash, itineraryId);
    this.cache.delete(key);
    this.inFlight.delete(key);
  }

  invalidateOwner(ownerHash: string): void {
    const prefix = `${ownerHash}:`;
    for (const key of this.cache.keys()) if (key.startsWith(prefix)) this.cache.delete(key);
    for (const key of this.inFlight.keys()) if (key.startsWith(prefix)) this.inFlight.delete(key);
  }

  async getOrLoad(
    ownerHash: string,
    itineraryId: string,
    loader: (id: string) => Promise<SavedTrip | null>,
  ): Promise<SavedTrip | null> {
    const cached = this.getCached(ownerHash, itineraryId);
    if (cached) return cached;

    const cacheKey = this.key(ownerHash, itineraryId);
    const existing = this.inFlight.get(cacheKey);
    if (existing) return existing;

    const pending = loader(itineraryId)
      .then((trip) => {
        if (this.inFlight.get(cacheKey) !== pending) return null;
        if (trip) this.setCached(ownerHash, itineraryId, trip);
        return trip;
      })
      .catch(() => null)
      .finally(() => {
        if (this.inFlight.get(cacheKey) === pending) {
          this.inFlight.delete(cacheKey);
        }
      });

    this.inFlight.set(cacheKey, pending);
    return pending;
  }

  clear(): void {
    this.cache.clear();
    this.inFlight.clear();
  }
}

export const sharedSavedTripCache = new PrivateSavedTripCache();

export async function hydrateSavedPage(options: {
  page: SavedPage;
  ownerHash: string;
  concurrency?: number;
  fetchDetail: (itineraryId: string) => Promise<SavedTrip | null>;
  cache?: PrivateSavedTripCache;
}): Promise<HydratedSavedPage> {
  const {
    page,
    ownerHash,
    concurrency = 4,
    fetchDetail,
    cache = sharedSavedTripCache,
  } = options;

  const limit = Math.max(1, Math.min(8, concurrency));
  const items: HydratedTripSummary[] = new Array(page.items.length);
  let cursor = 0;

  async function worker(): Promise<void> {
    while (true) {
      const idx = cursor++;
      if (idx >= page.items.length) break;
      const summary: TripSummary | undefined = page.items[idx];
      if (!summary) continue;
      const detail = await cache.getOrLoad(
        ownerHash,
        summary.itinerary_id,
        fetchDetail,
      );
      items[idx] = extractHydratedTripCard(summary, detail);
    }
  }

  const workerCount = Math.min(limit, page.items.length);
  await Promise.all(Array.from({ length: workerCount }, () => worker()));

  return {
    items,
    next_offset: page.next_offset,
  };
}
