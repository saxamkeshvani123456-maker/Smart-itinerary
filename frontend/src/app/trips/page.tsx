import { TripHistory } from "@/components/trips/trip-history";
import "@/components/itinerary/journal.css";

export const metadata = { title: "My Trips | Smart Itinerary", description: "Your saved journeys and travel plans." };
export default function TripsPage() { return <TripHistory />; }
