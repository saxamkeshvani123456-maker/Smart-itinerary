import { SavedItinerary } from "@/components/itinerary/journal-routes";
export const metadata = { title: "Saved Itinerary | Smart Itinerary" };
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <SavedItinerary key={id} id={id} />;
}
