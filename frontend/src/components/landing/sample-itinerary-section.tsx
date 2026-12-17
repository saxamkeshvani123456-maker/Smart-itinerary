"use client";

import Link from "next/link";
import { useRef } from "react";
import { MaterialIcon } from "@/components/ui/icon";
import { SAMPLE_ITINERARY_PHOTO } from "@/lib/landing-assets";
import { useScrollReveal } from "@/lib/motion/gsap-choreography";
import { ResilientLandingPhoto } from "./resilient-photo";

export function SampleItinerarySection() {
  const sectionRef = useRef<HTMLElement | null>(null);
  useScrollReveal(sectionRef, { y: 20 });

  return (
    <section
      ref={sectionRef}
      aria-labelledby="sample-itinerary-heading"
      className="bg-surface-container-low py-16 md:py-24 border-b border-outline-variant"
    >
      <div className="max-w-7xl mx-auto px-6 md:px-10">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-12">
          <div className="max-w-2xl">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container font-label text-label-md mb-4">
              <MaterialIcon name="auto_stories" className="text-body-md" />
              <span>Illustrative Sample Itinerary</span>
            </span>
            <h2
              id="sample-itinerary-heading"
              className="font-headline type-display-lg text-on-surface"
            >
              Autumn Quietude: Kyoto &amp; Nara
            </h2>
            <p className="font-body text-body-lg text-on-surface-variant mt-3">
              An example 4-day editorial journal generated from Tokyo → Kyoto → Nara for 2 travellers.
            </p>
          </div>
          <Link
            href="/itineraries/sample"
            className="group inline-flex items-center justify-center gap-2 px-5 py-2.5 min-h-11 shrink-0 whitespace-nowrap rounded-full border border-primary text-primary font-label text-label-lg hover:bg-primary hover:text-on-primary transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary w-fit"
          >
            <span>Inspect Sample Journal</span>
            <MaterialIcon
              name="arrow_forward"
              className="text-title-md transition-transform duration-state-change group-hover:translate-x-1"
            />
          </Link>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          <div className="lg:col-span-7 bg-surface-container-lowest border border-outline-variant rounded-xl p-6 md:p-8 shadow-[var(--shadow-editorial)]">
            <div className="flex items-center justify-between border-b border-outline-variant pb-4 mb-6 gap-4">
              <div>
                <p className="font-label text-label-md text-primary uppercase tracking-wider">
                  Day 02 · Sample Day
                </p>
                <h3 className="font-headline type-headline-md text-on-surface mt-1">
                  Cedar Shrines &amp; Tea Lanes
                </h3>
              </div>
              <span className="font-body text-body-sm text-on-surface-variant tabular-nums shrink-0">
                Kyoto, Japan
              </span>
            </div>

            <div className="flex flex-col gap-6">
              <div className="flex gap-4 items-start">
                <div className="w-20 shrink-0 font-label text-label-md text-on-surface-variant tabular-nums pt-1">
                  07:30
                </div>
                <div className="flex-1 pb-6 border-b border-outline-variant">
                  <div className="flex flex-wrap items-center gap-2">
                    <MaterialIcon
                      name="temple_buddhist"
                      className="text-primary text-title-md"
                    />
                    <h4 className="font-title type-title-md text-on-surface">
                      Fushimi Inari Taisha
                    </h4>
                    <span className="px-2 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container font-label text-label-md">
                      Requested
                    </span>
                  </div>
                  <p className="font-body text-body-md text-on-surface-variant mt-1.5">
                    Early morning ascent through the quieter upper vermilion torii paths before midday crowds.
                  </p>
                </div>
              </div>

              <div className="flex gap-4 items-start">
                <div className="w-20 shrink-0 font-label text-label-md text-on-surface-variant tabular-nums pt-1">
                  12:30
                </div>
                <div className="flex-1 pb-6 border-b border-outline-variant">
                  <div className="flex flex-wrap items-center gap-2">
                    <MaterialIcon
                      name="restaurant"
                      className="text-secondary text-title-md"
                    />
                    <h4 className="font-title type-title-md text-on-surface">
                      Midday Matcha &amp; Soba Break
                    </h4>
                  </div>
                  <p className="font-body text-body-md text-on-surface-variant mt-1.5">
                    Unhurried lunch near Uji-bound rail corridor with rest time.
                  </p>
                </div>
              </div>

              <div className="flex gap-4 items-start">
                <div className="w-20 shrink-0 font-label text-label-md text-on-surface-variant tabular-nums pt-1">
                  15:00
                </div>
                <div className="flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <MaterialIcon
                      name="park"
                      className="text-primary text-title-md"
                    />
                    <h4 className="font-title type-title-md text-on-surface">
                      Arashiyama River Walk
                    </h4>
                    <span className="px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container font-label text-label-md">
                      AI Discovered
                    </span>
                  </div>
                  <p className="font-body text-body-md text-on-surface-variant mt-1.5">
                    Late afternoon walk across Togetsukyo Bridge as valley light softens.
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div className="lg:col-span-5 grid grid-cols-1 gap-6">
            <figure className="group bg-surface-container-lowest border border-outline-variant rounded-xl overflow-hidden shadow-[var(--shadow-editorial)]">
              <div className="w-full h-56 overflow-hidden bg-surface-container">
                <ResilientLandingPhoto
                  src={SAMPLE_ITINERARY_PHOTO.src}
                  alt={SAMPLE_ITINERARY_PHOTO.alt}
                  width={SAMPLE_ITINERARY_PHOTO.width}
                  height={SAMPLE_ITINERARY_PHOTO.height}
                  fallbackTitle={SAMPLE_ITINERARY_PHOTO.title}
                  imageClassName="transition-transform duration-surface-enter ease-surface-enter group-hover:scale-[1.03] motion-reduce:group-hover:scale-100 motion-reduce:transition-none"
                />
              </div>
              <figcaption className="p-5">
                <p className="font-label text-label-md text-on-surface-variant">
                  Sample Destination Gallery
                </p>
                <p className="font-headline type-headline-sm text-on-surface mt-1">
                  Authentic photography with full attribution
                </p>
              </figcaption>
            </figure>
          </div>
        </div>
      </div>
    </section>
  );
}
