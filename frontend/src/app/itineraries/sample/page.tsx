import type { Metadata } from "next";
import { RouteShellPlaceholder } from "@/components/layout/route-shell-placeholder";

export const metadata: Metadata = {
  title: "Illustrative Sample Journal — Smart Itinerary",
  description: "Itinerary Results reader preview (scheduled for Phase F1.8).",
};

export default function SampleItineraryShellPage() {
  return (
    <RouteShellPlaceholder
      activeRoute="home"
      phaseBadge="Scheduled for Phase F1.8 · Temporary Navigation Shell"
      title="Autumn Quietude: Kyoto & Nara (Sample Shell)"
      description="The full multi-tab Itinerary Results journal (Overview, Day by Day, Attractions & Photos, Travel & Stay) arrives in Phase F1.8. Start from the Landing Page or Trip Planner to compose your journey."
      primaryHref="/plan"
      primaryLabel="Plan Your Journey"
    />
  );
}
