import type { Metadata } from "next";
import { RouteShellPlaceholder } from "@/components/layout/route-shell-placeholder";

export const metadata: Metadata = {
  title: "My Trips — Smart Itinerary",
  description: "Personal Travel Journal history (scheduled for Phase F1.9).",
};

export default function TripsRouteShellPage() {
  return (
    <RouteShellPlaceholder
      activeRoute="trips"
      phaseBadge="Scheduled for Phase F1.9 · Temporary Navigation Shell"
      title="My Trips — Travel Journal"
      description="The saved itineraries journal and enriched cover cards will be implemented in Phase F1.9 using the Phase F1.3 server-side hydration pipeline."
      primaryHref="/plan"
      primaryLabel="Go to Plan a Trip"
    />
  );
}
