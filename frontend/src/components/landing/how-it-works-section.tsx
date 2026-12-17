"use client";

import { useRef } from "react";
import { MotionInteractiveCard } from "@/components/motion/motion-primitives";
import { MaterialIcon } from "@/components/ui/icon";
import { useScrollReveal } from "@/lib/motion/gsap-choreography";

const STEPS = [
  {
    icon: "edit_location_alt",
    iconContainerClass: "bg-tertiary-container text-on-tertiary-container",
    title: "Tell us where you want to travel.",
    body: "Enter your starting point, ordered cities or landmarks worldwide, and traveller count. Keep dates flexible or let the planner decide the pace.",
    footer: "Only 3 required fields",
  },
  {
    icon: "explore",
    iconContainerClass: "bg-secondary-container text-on-secondary-container",
    title: "Let AI design your itinerary.",
    body: "Gemini AI structures realistic daily timelines, discovers complementary sights, respects your avoid preferences, and retrieves verified Wikimedia photography.",
    footer: "Validated & transparent assumptions",
  },
  {
    icon: "menu_book",
    iconContainerClass: "bg-primary-container text-on-primary-container",
    title: "Explore your personalized journey.",
    body: "Read your trip like a luxury magazine—switch between Overview, Day-by-Day timelines, curated Attractions & Photos, and Travel & Stay notes.",
    footer: "Saved automatically to My Trips",
  },
] as const;

export function HowItWorksSection() {
  const sectionRef = useRef<HTMLElement | null>(null);
  useScrollReveal(sectionRef, { y: 20 });

  return (
    <section
      ref={sectionRef}
      id="how-it-works"
      aria-labelledby="how-it-works-heading"
      className="bg-surface py-16 md:py-24 border-b border-outline-variant"
    >
      <div className="max-w-7xl mx-auto px-6 md:px-10">
        <div className="max-w-2xl mb-14">
          <p className="font-label text-label-md uppercase tracking-widest text-primary mb-3">
            How It Works
          </p>
          <h2
            id="how-it-works-heading"
            className="font-headline type-display-lg text-on-surface text-balance"
          >
            From a single spark to a day-by-day travel journal.
          </h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-8 items-stretch">
          {STEPS.map((step) => (
            <MotionInteractiveCard key={step.title} className="h-full">
              <article className="h-full bg-surface-container-lowest border border-outline-variant rounded-xl p-8 flex flex-col justify-between gap-6 shadow-[var(--shadow-editorial)]">
                <div>
                  <span
                    className={`inline-flex items-center justify-center w-11 h-11 rounded-full mb-6 ${step.iconContainerClass}`}
                  >
                    <MaterialIcon name={step.icon} className="text-title-lg" />
                  </span>
                  <h3 className="font-headline type-headline-sm text-on-surface mb-3">
                    {step.title}
                  </h3>
                  <p className="font-body text-body-md text-on-surface-variant text-pretty">
                    {step.body}
                  </p>
                </div>
                <p className="font-label text-label-md text-primary">
                  {step.footer}
                </p>
              </article>
            </MotionInteractiveCard>
          ))}
        </div>
      </div>
    </section>
  );
}
