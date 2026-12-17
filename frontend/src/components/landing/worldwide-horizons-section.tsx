"use client";

import { useRef } from "react";
import { WORLDWIDE_HORIZONS } from "@/lib/landing-assets";
import { useScrollReveal } from "@/lib/motion/gsap-choreography";
import { ResilientLandingPhoto } from "./resilient-photo";

export function WorldwideHorizonsSection() {
  const sectionRef = useRef<HTMLElement | null>(null);
  useScrollReveal(sectionRef, { y: 20 });

  return (
    <section
      ref={sectionRef}
      aria-labelledby="horizons-heading"
      className="bg-surface py-16 md:py-24 border-b border-outline-variant"
    >
      <div className="max-w-7xl mx-auto px-6 md:px-10">
        <div className="max-w-2xl mb-12">
          <p className="font-label text-label-md uppercase tracking-widest text-primary mb-3">
            Worldwide Horizons
          </p>
          <h2
            id="horizons-heading"
            className="font-headline type-display-lg text-on-surface text-balance"
          >
            Built for journeys across every continent.
          </h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {WORLDWIDE_HORIZONS.map((horizon) => (
            <figure
              key={horizon.id}
              className="group rounded-xl overflow-hidden border border-outline-variant bg-surface-container-lowest shadow-[var(--shadow-editorial)]"
            >
              <div className="w-full h-64 overflow-hidden bg-surface-container">
                <ResilientLandingPhoto
                  src={horizon.src}
                  alt={horizon.alt}
                  width={horizon.width}
                  height={horizon.height}
                  fallbackTitle={horizon.title}
                  imageClassName="transition-transform duration-surface-enter ease-surface-enter group-hover:scale-[1.03] motion-reduce:group-hover:scale-100 motion-reduce:transition-none"
                />
              </div>
              <figcaption className="p-5">
                <p className="font-headline type-headline-sm text-on-surface">
                  {horizon.title}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant mt-1">
                  {horizon.subtitle}
                </p>
              </figcaption>
            </figure>
          ))}
        </div>
      </div>
    </section>
  );
}
