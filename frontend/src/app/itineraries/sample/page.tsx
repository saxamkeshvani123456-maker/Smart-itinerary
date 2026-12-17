import { JournalExperience } from "@/components/itinerary/journal";
import { toJournal } from "@/components/itinerary/journal-model";
import { sampleImages, sampleItinerary } from "@/lib/fixtures/sample-journal";

export const metadata = { title: "Illustrative Sample Journal | Smart Itinerary" };
export default function Page() {
  return <JournalExperience journal={toJournal({ kind: "sample", itinerary: sampleItinerary, images: sampleImages })} />;
}
