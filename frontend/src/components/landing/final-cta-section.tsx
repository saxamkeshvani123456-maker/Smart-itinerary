"use client";

import Link from "next/link";
import { useRef } from "react";
import { MaterialIcon } from "@/components/ui/icon";
import { useScrollReveal } from "@/lib/motion/gsap-choreography";

export function FinalCtaSection() {
  const sectionRef = useRef<HTMLElement | null>(null);
  useScrollReveal(sectionRef, { y: 18 });

  return (
    <section
      ref={sectionRef}
      aria-labelledby="final-cta-heading"
      className="relative bg-primary text-on-primary py-20 md:py-28 overflow-hidden"
    >
      <div className="max-w-4xl mx-auto px-6 md:px-10 text-center relative z-10">
        <p className="font-label text-label-md uppercase tracking-widest text-secondary mb-4">
          Begin Your Journal
        </p>
        <h2
          id="final-cta-heading"
          className="font-headline type-display-lg text-on-primary text-balance"
        >
          Your next journey deserves more than a spreadsheet.
        </h2>
        <p className="font-body text-body-lg text-on-primary/90 max-w-xl mx-auto mt-5 text-pretty">
          Share your starting point and the places calling to you—Smart Itinerary will compose the rest.
        </p>
        <div className="mt-9 flex justify-center">
          <Link
            href="/plan"
            className="group inline-flex items-center justify-center gap-2 px-8 py-4 min-h-12 rounded-full bg-secondary text-on-secondary font-label text-label-lg transition-transform duration-state-change hover:opacity-95 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-warm-ivory focus-visible:ring-offset-2 focus-visible:ring-offset-primary"
          >
            <span>Plan Your Journey</span>
            <MaterialIcon
              name="arrow_forward"
              className="text-title-md transition-transform duration-state-change group-hover:translate-x-1"
            />
          </Link>
        </div>
      </div>
    </section>
  );
}
