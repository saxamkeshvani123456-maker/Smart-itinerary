import type { SavedPage, SavedTrip } from "../api/types";
import { mockFoundAttractionImage, mockMissingAttractionImage } from "./images";
import { mockDraftItinerary, mockPlanDraftPartialImages } from "./plan-outcomes";

export const mockSavedPage: SavedPage = {
  items: [
    {
      itinerary_id: "3fa85f64-5717-4562-b3fc-2c963f66afa6",
      trip_title: "Southern Kyoto & Overnight Arrival",
      prompt_version: "itinerary-v1.5.1",
      created_at: "2026-12-17T06:00:00Z",
      modified_at: "2026-12-17T06:05:00Z",
      schema_version: 1,
    },
    {
      itinerary_id: "7b219c10-12a4-4f9e-8b11-9a14e8a20002",
      trip_title: "Jaipur Heritage Dawn",
      prompt_version: "itinerary-v1.5.1",
      created_at: "2026-12-16T14:30:00Z",
      modified_at: "2026-12-16T14:30:00Z",
      schema_version: 1,
    },
  ],
  next_offset: null,
};

export const mockSavedTrip: SavedTrip = {
  itinerary_id: "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  trip_title: mockDraftItinerary.trip_title,
  prompt_version: "itinerary-v1.5.1",
  created_at: "2026-12-17T06:00:00Z",
  modified_at: "2026-12-17T06:05:00Z",
  schema_version: 1,
  original_requirements: {
    starting_location: "Tokyo Station, Tokyo",
    destinations: ["Kyoto, Japan", "Fushimi Inari Taisha"],
    traveller_count: 2,
    start_date: "2027-04-10",
    trip_duration_days: 2,
    trip_type: "one_way",
    ending_location: "Kyoto Station, Kyoto",
    accommodation: "standard",
  },
  draft: {
    request_id: mockPlanDraftPartialImages.request_id,
    itinerary_id: "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    itinerary: mockDraftItinerary,
    normalized_requirements: mockPlanDraftPartialImages.normalized_requirements,
    generation: mockPlanDraftPartialImages.generation,
    validation: mockPlanDraftPartialImages.validation,
    data_limitations: mockPlanDraftPartialImages.data_limitations,
  },
  automatic_images: {
    "dest-1": mockFoundAttractionImage,
    "dest-2": mockMissingAttractionImage,
  },
  manual_gallery_ids: {
    "dest-2": "9c6c1e24-2c1b-4c8d-9b30-2a4a81a30099",
  },
};
