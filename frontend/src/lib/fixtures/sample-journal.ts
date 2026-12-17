import type { Activity, Destination, ItineraryDay, ItineraryResult, RetrievedImage } from "@/lib/api/types";
import { HERO_SLIDES, SAMPLE_ITINERARY_PHOTO, type LicensedLandingPhoto } from "@/lib/landing-assets";

function place(id: string, name: string, city: string, region: string, requested: boolean): Destination {
  return { destination_id: id, recognized_name: name, original_destination: requested ? name : null, destination_type: "attraction",
    city, region, country: "Japan", source: requested ? "requested" : "discovered", mandatory: requested,
    associated_attraction_ids: [], uncertainty: null, request_ref: requested ? "req-" + id : null, image_search: null };
}

function activity(id: string, type: Activity["activity_type"], name: string, location: string, start: string, end: string, duration: number,
  description: string, destination: string | null = null, mandatory = false): Activity {
  return { activity_id: id, activity_type: type, name, description, location, estimated_start_time: start, estimated_end_time: end,
    estimated_duration_minutes: duration, mandatory, destination_id: destination, assumptions: [], timing: null };
}

function day(number: number, title: string, start: string, end: string, type: ItineraryDay["day_type"],
  activities: Activity[], transport: string[]): ItineraryDay {
  return { day_number: number, title, date: null, starting_location: start, ending_location: end, day_type: type, activities,
    transportation_suggestions: transport, overnight_location: number < 4 ? "Kyoto" : null,
    accommodation: number < 4 ? { preference: "standard", area: "Central Kyoto", requirements: ["Quiet room near local rail"] } : null,
    warnings: [] };
}

export const sampleItinerary: ItineraryResult = {
  planning_status: "draft",
  trip_title: "Autumn Quietude: Kyoto & Nara",
  trip_summary: "A calm, rail-connected journey through shrine paths, quiet neighbourhoods and a day among the trees of Nara Park.",
  planning_assumptions: ["Three nights in Kyoto limit hotel changes.", "Early shrine visits leave the afternoons flexible."],
  warnings: ["Check operating hours and rail schedules before travel."],
  clarification_questions: [], infeasibility_reasons: [],
  trip_overview: { starting_location: "Tokyo, Japan", ending_location: "Tokyo, Japan", traveller_count: 2, duration_days: 4,
    overnight_stays: 3, start_date: null, end_date: null, trip_type: "round_trip",
    transportation_modes: ["Shinkansen", "Local rail", "Walking"], ordered_regions: ["Kyoto", "Nara Park", "Kyoto"] },
  destinations: [
    place("sample-fushimi", "Fushimi Inari Taisha", "Kyoto", "Kyoto Prefecture", true),
    place("sample-nara", "Nara Park", "Nara", "Nara Prefecture", true),
    place("sample-kiyomizu", "Kiyomizu-dera", "Kyoto", "Kyoto Prefecture", false),
  ],
  days: [
    day(1, "Arrival in Kyoto & Gion Dusk", "Tokyo", "Kyoto", "travel", [
      activity("sample-1-1", "transportation", "Daytime train to Kyoto", "Tokyo Station to Kyoto Station", "09:00", "11:30", 150, "Take a daytime connection and allow time for onward travel."),
      activity("sample-1-2", "check_in", "Drop bags in central Kyoto", "Central Kyoto", "13:00", "13:30", 30, "Check with your chosen accommodation about luggage storage."),
      activity("sample-1-3", "leisure", "Evening stroll in Gion", "Gion, Kyoto", "16:00", "17:00", 60, "Take a slow walk through the neighbourhood before dinner."),
    ], ["Consider a daytime Tokaido Shinkansen connection."]),
    day(2, "Shrine gates and an unhurried afternoon", "Kyoto", "Kyoto", "sightseeing", [
      activity("sample-2-1", "sightseeing", "Visit Fushimi Inari Taisha", "Fushimi, Kyoto", "08:00", "10:00", 120, "Explore the lower torii paths and turn back wherever comfortable.", "sample-fushimi", true),
      activity("sample-2-2", "meal", "Midday matcha & soba break", "Kyoto", "12:00", "13:00", 60, "Leave time to find a quiet place for lunch."),
      activity("sample-2-3", "rest", "Unscheduled afternoon break", "Central Kyoto", "14:00", "15:00", 60, "Rest or linger over tea before the evening."),
    ], ["Use local rail and walk from Inari Station."]),
    day(3, "A day among the trees of Nara", "Kyoto", "Kyoto", "sightseeing", [
      activity("sample-3-1", "transportation", "Local train to Nara", "Kyoto to Nara", "09:00", "10:10", 70, "Choose a connection based on your departure area."),
      activity("sample-3-2", "sightseeing", "Explore Nara Park", "Nara Park, Nara", "10:45", "12:45", 120, "Leave time to wander the park paths at your own pace.", "sample-nara", true),
      activity("sample-3-3", "transportation", "Return to Kyoto", "Nara to Kyoto", "16:00", "17:10", 70, "Keep this return flexible if you want more time in Nara."),
    ], ["Compare local rail connections to central Nara."]),
    day(4, "Hillside temples and the return to Tokyo", "Kyoto", "Tokyo", "mixed", [
      activity("sample-4-1", "checkout", "Check out and store luggage", "Central Kyoto", "08:00", "08:30", 30, "Confirm storage arrangements before leaving."),
      activity("sample-4-2", "sightseeing", "Optional visit to Kiyomizu-dera", "Higashiyama, Kyoto", "09:30", "11:00", 90, "Consider the hillside temple if time and walking conditions suit you.", "sample-kiyomizu"),
      activity("sample-4-3", "transportation", "Daytime train back to Tokyo", "Kyoto Station to Tokyo Station", "14:00", "16:30", 150, "Allow enough time to collect luggage and reach the station."),
    ], ["Choose a daytime return and check rail schedules."]),
  ],
};

function image(id: string, photo: LicensedLandingPhoto): RetrievedImage {
  return {
    destination_id: id, status: "found", source: "automatic", provider: "wikimedia_commons",
    gallery: [{
      source: "automatic", provider: "wikimedia_commons", image_url: photo.src, thumbnail_url: photo.src,
      image_title: null, author: photo.photographer, attribution: photo.photographer, license_name: photo.licenseName,
      license_url: photo.licenseUrl, source_page: photo.sourceUrl, file_page: photo.sourceUrl, width: photo.width, height: photo.height,
    }],
  };
}

export const sampleImages = {
  "sample-fushimi": image("sample-fushimi", SAMPLE_ITINERARY_PHOTO),
  "sample-kiyomizu": image("sample-kiyomizu", HERO_SLIDES[3]!),
};
