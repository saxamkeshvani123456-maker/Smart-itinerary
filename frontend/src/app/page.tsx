import type { Metadata } from "next";
import { FinalCtaSection } from "@/components/landing/final-cta-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { LandingHero } from "@/components/landing/landing-hero";
import { SampleItinerarySection } from "@/components/landing/sample-itinerary-section";
import { WorldwideHorizonsSection } from "@/components/landing/worldwide-horizons-section";
import { SiteFooter } from "@/components/layout/site-footer";

export const metadata: Metadata = {
  title: "Smart Itinerary — Plan. Travel. Explore.",
  description:
    "Turn your travel ideas into beautifully planned journeys with realistic timelines and curated photography.",
};

export default function LandingPage() {
  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface">
      <main id="main-content" className="flex-1 flex flex-col">
        <LandingHero />
        <HowItWorksSection />
        <SampleItinerarySection />
        <WorldwideHorizonsSection />
        <FinalCtaSection />
      </main>
      <SiteFooter showPhotoCredits />
    </div>
  );
}
