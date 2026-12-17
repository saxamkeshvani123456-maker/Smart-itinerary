import type { Metadata } from "next";
import { RouteShellPlaceholder } from "@/components/layout/route-shell-placeholder";

export const metadata: Metadata = {
  title: "Plan a Trip — Smart Itinerary",
  description: "Smart Trip Planner workspace (scheduled for Phase F1.6).",
};

export default function PlanRouteShellPage() {
  return (
    <RouteShellPlaceholder
      activeRoute="plan"
      phaseBadge="Scheduled for Phase F1.6 · Temporary Navigation Shell"
      title="Smart Trip Planner"
      description="The three-step trip planner (Trip Details, Travel Preferences, and Review Your Journey) will be implemented in Phase F1.6. Your navigation shell and automatic photography policy are ready."
      primaryHref="/trips"
      primaryLabel="View My Trips Shell"
    />
  );
}
