import type { components, operations, paths } from "./generated/openapi";

export type OpenApiPaths = paths;
export type OpenApiOperations = operations;
export type Schemas = components["schemas"];

export type HealthResponse = Schemas["HealthResponse"];
export type StatusResponse = Schemas["StatusResponse"];
export type DatabaseStatus = Schemas["DatabaseStatus"];

export type TravelRequirementsInput = Schemas["TravelRequirementsInput"];
export type NormalizedTravelRequirements = Schemas["NormalizedTravelRequirements"];
export type AppliedDefaults = Schemas["AppliedDefaults"];
export type DerivedValues = Schemas["DerivedValues"];
export type ValidationWarning = Schemas["ValidationWarning"];
export type TravelValidationResult = Schemas["TravelValidationResult"];

export type TripType = NormalizedTravelRequirements["trip_type"];
export type Accommodation = NormalizedTravelRequirements["accommodation"];

export type PlanRequest = Schemas["PlanRequest"];
export type PlanResponse = Schemas["PlanResponse"];
export type PlanOutcome = PlanResponse["outcome"];
export type PlanWarning = Schemas["PlanWarning"];
export type ImageAvailability = PlanResponse["image_availability"];
export type StageTiming = Schemas["StageTiming"];

export type GeneratedItinerary = Schemas["GeneratedItinerary"];
export type GenerationMetadata = Schemas["GenerationMetadata"];
export type ItineraryResult = Schemas["ItineraryResult"];
export type PlanningStatus = ItineraryResult["planning_status"];
export type TripOverview = Schemas["TripOverview"];
export type Destination = Schemas["Destination"];
export type DestinationType = Destination["destination_type"];
export type ImageSearchHint = Schemas["ImageSearchHint"];
export type ItineraryDay = Schemas["ItineraryDay"];
export type DayType = ItineraryDay["day_type"];
export type Activity = Schemas["Activity"];
export type ActivityType = Activity["activity_type"];
export type ActivityTiming = Schemas["ActivityTiming"];
export type AccommodationPlan = Schemas["AccommodationPlan"];

export type ItineraryValidationReport = Schemas["ItineraryValidationReport"];
export type ItineraryIssue = Schemas["ItineraryIssue"];
export type ValidationMetrics = Schemas["ValidationMetrics"];
export type ItineraryQuality = Schemas["ItineraryQuality"];
export type QualityWarning = Schemas["QualityWarning"];

export type ImageRetrievalRequest = Schemas["ImageRetrievalRequest"];
export type ImageRetrievalResponse = Schemas["ImageRetrievalResponse"];
export type RetrievedImage = Schemas["RetrievedImage"];
export type GalleryImage = Schemas["GalleryImage"];
export type ImageStatus = RetrievedImage["status"];

export type GalleryRequest = Schemas["GalleryRequest"];
export type GalleryAccess = Schemas["GalleryAccess"];
export type GalleryAssociation = Schemas["GalleryAssociation"];
export type UploadResult = Schemas["UploadResult"];

export type TripSummary = Schemas["TripSummary"];
export type SavedPage = Schemas["SavedPage"];
export type SavedTrip = Schemas["SavedTrip"];

export type ErrorResponse = Schemas["ErrorResponse"];
export type ValidationErrorResponse = Schemas["ValidationErrorResponse"];
export type ItineraryErrorResponse = Schemas["ItineraryErrorResponse"];
export type ValidationIssue = Schemas["ValidationIssue"];
