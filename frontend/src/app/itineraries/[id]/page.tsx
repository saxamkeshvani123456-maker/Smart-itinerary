import { SavedItinerary } from "@/components/generation/itinerary-handoff";
export const metadata = { title: "Saved Itinerary | Smart Itinerary" };
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <SavedItinerary id={(await params).id} />;
}
