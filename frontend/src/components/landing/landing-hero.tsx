"use client";

import Link from "next/link";
import { useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { SiteHeader } from "@/components/layout/site-header";
import { SharedImageFrame } from "@/components/motion/motion-primitives";
import { MaterialIcon } from "@/components/ui/icon";
import { cn } from "@/lib/cn";
import { HERO_SLIDES } from "@/lib/landing-assets";
import {
  useCoordinatedTimeline,
  useDirectionalImageMask,
  useKenBurns,
  useLayeredParallax,
  useMaskedTextReveal,
} from "@/lib/motion/gsap-choreography";

export function LandingHero() {
  const reduce = useReducedMotion();
  const [slideIndex, setSlideIndex] = useState(0);
  const [slideDirection, setSlideDirection] = useState<"forward" | "backward">("forward");
  const [paused, setPaused] = useState(false);

  const heroSectionRef = useRef<HTMLElement | null>(null);
  const typographyRef = useRef<HTMLDivElement | null>(null);
  const kenBurnsRef = useRef<HTMLDivElement | null>(null);
  const maskFrameRef = useRef<HTMLDivElement | null>(null);

  const activeSlide = HERO_SLIDES[slideIndex] ?? HERO_SLIDES[0]!;
  const motionPaused = Boolean(reduce) || paused;

  useCoordinatedTimeline(heroSectionRef);
  useMaskedTextReveal(typographyRef, "[data-gsap-reveal]");
  useLayeredParallax(heroSectionRef, "[data-gsap-parallax]");
  useKenBurns(kenBurnsRef, !motionPaused);
  useDirectionalImageMask(
    maskFrameRef,
    slideIndex === 0 ? "initial" : activeSlide.id,
    slideDirection,
  );

  useEffect(() => {
    if (motionPaused) return;
    const timer = window.setInterval(() => {
      setSlideDirection("forward");
      setSlideIndex((prev) => (prev + 1) % HERO_SLIDES.length);
    }, 8500);
    return () => window.clearInterval(timer);
  }, [motionPaused]);

  const handleSelectSlide = (targetIdx: number) => {
    if (targetIdx === slideIndex) return;
    setSlideDirection(targetIdx > slideIndex ? "forward" : "backward");
    setSlideIndex(targetIdx);
  };

  return (
    <section
      ref={heroSectionRef}
      aria-label="Featured Destinations Hero"
      className="relative min-h-screen flex flex-col justify-between overflow-hidden bg-charcoal text-on-primary"
    >
      {/* Background Cinematic Photography Layer */}
      <div
        data-gsap-parallax
        data-parallax-speed="8"
        className="absolute inset-0 z-0 overflow-hidden"
      >
        <div ref={kenBurnsRef} className="w-full h-full">
          <div ref={maskFrameRef} className="w-full h-full">
            <SharedImageFrame
              src={activeSlide.src}
              alt={activeSlide.alt}
              width={activeSlide.width}
              height={activeSlide.height}
              fetchPriority="high"
              crossfadeOnly
              className="w-full h-full bg-charcoal"
              imageClassName="object-center"
              fallback={
                <div
                  role="img"
                  aria-label={activeSlide.alt}
                  className="w-full h-full bg-gradient-to-br from-primary via-charcoal to-primary/80"
                />
              }
            />
          </div>
        </div>
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-gradient-to-b from-charcoal/80 via-charcoal/45 to-charcoal/90"
        />
      </div>

      {/* Subtle Golden Route Lines & Topographic Contours */}
      <svg
        data-timeline-role="decoration"
        className="absolute inset-0 w-full h-full pointer-events-none z-10 opacity-50"
        viewBox="0 0 1440 900"
        fill="none"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path
          d="M-40 640 C 260 520, 480 690, 780 540 C 1020 420, 1240 480, 1490 320"
          stroke="#CF9874"
          strokeWidth="1.5"
          className={motionPaused ? undefined : "animate-route-line"}
        />
        <path
          d="M120 860 C 420 740, 680 790, 960 660 C 1180 560, 1340 600, 1480 510"
          stroke="#B9C7AC"
          strokeWidth="1"
          strokeDasharray="4 6"
          opacity="0.55"
        />
      </svg>

      {/* Transparent Global Navigation */}
      <SiteHeader activeRoute="home" variant="hero" />

      {/* Center Editorial Typography */}
      <div
        ref={typographyRef}
        className="relative z-20 w-full max-w-7xl mx-auto px-6 md:px-10 my-auto py-12"
      >
        <div className="max-w-3xl">
          <p
            data-gsap-reveal
            className="font-label text-label-md uppercase tracking-widest text-secondary-container mb-4"
          >
            The Cinematic Travel Journal
          </p>
          <h1
            data-gsap-reveal
            className="font-headline type-display-xl text-on-primary text-balance"
          >
            Plan. Travel. Explore.
          </h1>
          <p
            data-timeline-role="support"
            className="font-body text-body-lg text-on-primary/95 max-w-xl mt-6 text-pretty"
          >
            Turn your travel ideas into beautifully planned journeys. Tell us where
            you want to go, and let intelligent planning take care of the details.
          </p>
          <div
            data-timeline-role="support"
            className="flex flex-wrap items-center gap-4 mt-8"
          >
            <Link
              href="/plan"
              className="group inline-flex items-center justify-center gap-2 px-7 py-3.5 min-h-12 rounded-full bg-primary text-on-primary border border-secondary/40 font-label text-label-lg transition-transform duration-state-change hover:opacity-95 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary focus-visible:ring-offset-2 focus-visible:ring-offset-charcoal"
            >
              <span>Plan Your Journey</span>
              <MaterialIcon
                name="arrow_forward"
                className="text-title-md transition-transform duration-state-change group-hover:translate-x-1"
              />
            </Link>
            <a
              href="#how-it-works"
              className="inline-flex items-center justify-center gap-2 px-6 py-3.5 min-h-12 rounded-full bg-charcoal/70 text-on-primary border border-on-primary/40 font-label text-label-lg transition-colors duration-state-change hover:bg-charcoal/85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary focus-visible:ring-offset-2 focus-visible:ring-offset-charcoal"
            >
              <span>Discover How It Works</span>
            </a>
          </div>
        </div>
      </div>

      {/* Bottom Destination Meta, Carousel Controls & Scroll Indicator */}
      <div
        data-timeline-role="support"
        className="relative z-20 w-full max-w-7xl mx-auto px-6 md:px-10 pb-8 flex flex-col lg:flex-row lg:items-end justify-between gap-6"
      >
        <div>
          <p className="font-label text-label-md text-secondary-container uppercase tracking-wider">
            Featured Destination
          </p>
          <p
            id="hero-dest-name"
            className="font-headline type-headline-md text-on-primary mt-1"
          >
            {activeSlide.title}
          </p>
          <p
            id="hero-dest-caption"
            className="font-body text-body-sm text-on-primary/90 mt-0.5"
          >
            {activeSlide.caption}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 md:gap-5">
          <div
            className="flex flex-wrap items-center gap-2"
            role="group"
            aria-label="Featured destinations"
          >
            {HERO_SLIDES.map((slide, idx) => {
              const selected = idx === slideIndex;
              return (
                <button
                  key={slide.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => handleSelectSlide(idx)}
                  className={cn(
                    "px-3.5 py-2 min-h-11 rounded-full font-label text-label-md transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary cursor-pointer",
                    selected
                      ? "bg-secondary text-on-secondary"
                      : "bg-charcoal/70 text-on-primary/90 border border-on-primary/30 hover:bg-charcoal/85",
                  )}
                >
                  {slide.chipLabel}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            disabled={Boolean(reduce)}
            aria-pressed={motionPaused}
            aria-label={
              reduce
                ? "Background destination motion paused for reduced motion"
                : motionPaused
                  ? "Resume background destination motion"
                  : "Pause background destination motion"
            }
            onClick={() => setPaused((prev) => !prev)}
            className="inline-flex items-center justify-center w-11 h-11 min-w-11 min-h-11 rounded-full bg-charcoal/70 text-on-primary border border-on-primary/30 hover:bg-charcoal/85 disabled:opacity-65 disabled:cursor-not-allowed transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary cursor-pointer"
          >
            <MaterialIcon
              name={motionPaused ? "play_arrow" : "pause"}
              className="text-title-md"
            />
          </button>

          <a
            href="#how-it-works"
            aria-label="Scroll to Discover How It Works"
            className="hidden md:inline-flex items-center gap-2 min-h-11 px-2 text-on-primary/85 hover:text-on-primary font-label text-label-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary rounded-sm"
          >
            <span>Scroll</span>
            <MaterialIcon name="south" className="text-title-md" />
          </a>
        </div>
      </div>
    </section>
  );
}
