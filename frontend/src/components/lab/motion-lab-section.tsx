"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useRef, useState } from "react";
import {
  useCoordinatedTimeline,
  useDirectionalImageMask,
  useEditorialStagger,
  useLayeredParallax,
  useMaskedTextReveal,
  useScrollReveal,
} from "@/lib/motion/gsap-choreography";
import { SPRING_CONFIGS } from "@/lib/motion/tokens";
import {
  MotionExpandable,
  SharedImageFrame,
} from "@/components/motion/motion-primitives";
import { DestinationHeroImage, type PhotoRecord } from "@/components/photography/photo-primitives";
import { PrimaryButton, SecondaryButton } from "@/components/ui/button";
import { DestinationChip } from "@/components/ui/chips";
import { MaterialIcon } from "@/components/ui/icon";
import { EditorialTabs } from "@/components/ui/navigation";

export function MotionLabSection({
  photos,
  onOpenDialogDemo,
  onOpenLightboxDemo,
}: {
  photos: readonly PhotoRecord[];
  onOpenDialogDemo: () => void;
  onOpenLightboxDemo: () => void;
}) {
  const reduce = useReducedMotion();
  const [textReplayKey, setTextReplayKey] = useState(0);
  const [staggerReplayKey, setStaggerReplayKey] = useState(0);
  const [bannerIndex, setBannerIndex] = useState(0);
  const [bannerDir, setBannerDir] = useState<"forward" | "backward">("forward");
  const [expandedShared, setExpandedShared] = useState(false);
  const [expandableOpen, setExpandableOpen] = useState(false);
  const [labChips, setLabChips] = useState(["Jaipur", "Lake Pichola", "Jodhpur"]);

  const textRevealRef = useRef<HTMLDivElement | null>(null);
  const timelineRef = useRef<HTMLDivElement | null>(null);
  const staggerRef = useRef<HTMLDivElement | null>(null);
  const parallaxRef = useRef<HTMLDivElement | null>(null);
  const scrollRevealRef = useRef<HTMLDivElement | null>(null);
  const maskBannerRef = useRef<HTMLDivElement | null>(null);

  useMaskedTextReveal(textRevealRef, "[data-gsap-reveal]", textReplayKey);
  useCoordinatedTimeline(timelineRef, textReplayKey);
  useEditorialStagger(staggerRef, "[data-gsap-stagger]", staggerReplayKey);
  useLayeredParallax(parallaxRef, "[data-gsap-parallax]");
  useScrollReveal(scrollRevealRef);
  useDirectionalImageMask(maskBannerRef, bannerIndex, bannerDir);

  const currentPhoto = photos[bannerIndex % photos.length]!;

  return (
    <div className="flex flex-col gap-8">
      {/* 1 & 2: GSAP Masked Text Entrance & Coordinated Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div
          ref={textRevealRef}
          className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col justify-between gap-4"
        >
          <div>
            <p className="type-label-md text-on-surface-variant mb-2">
              GSAP Masked Text Entrance
            </p>
            <h3 data-gsap-reveal className="type-headline-lg text-on-surface">
              Unfolding Beyond the Amber Hills
            </h3>
            <p data-gsap-reveal className="type-body-md text-on-surface-variant mt-2">
              Uses GPU <code>clip-path: inset()</code> + <code>translateY</code> +{" "}
              <code>opacity</code> inside <code>useGSAP()</code> with automatic cleanup.
            </p>
          </div>
          <div>
            <SecondaryButton
              onClick={() => setTextReplayKey((k) => k + 1)}
              className="px-4 py-2 min-h-10"
            >
              Replay Text Entrance
            </SecondaryButton>
          </div>
        </div>

        <div
          ref={timelineRef}
          className="rounded-lg bg-primary text-on-primary border border-primary p-6 flex flex-col justify-between gap-4"
        >
          <div>
            <span
              data-timeline-role="decoration"
              className="inline-block px-3 py-1 rounded-full bg-primary-container text-on-primary-container type-label-sm mb-3"
            >
              COORDINATED TIMELINE
            </span>
            <h3 data-timeline-role="lead" className="type-headline-md">
              Lead Moves First, Support Follows
            </h3>
            <p data-timeline-role="support" className="type-body-md text-primary-container mt-2">
              Overlapping choreography avoids robotic queues while honoring{" "}
              <code>prefers-reduced-motion</code>.
            </p>
          </div>
          <div data-timeline-role="support">
            <span className="type-label-md text-warm-clay">
              0ms Lead · 80ms Support · 40ms Decoration
            </span>
          </div>
        </div>
      </div>

      {/* 3, 4 & 5: Crossfade, Directional Mask & Ken Burns Zoom */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="type-headline-sm text-on-surface">
                Preloaded Image Crossfade &amp; Directional Mask
              </h3>
              <p className="type-body-sm text-on-surface-variant">
                Preloads next destination plate before committing transition.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <SecondaryButton
                onClick={() => {
                  setBannerDir("backward");
                  setBannerIndex((i) => (i - 1 + photos.length) % photos.length);
                }}
                className="px-3.5 py-1.5 min-h-9 text-label-md"
              >
                Prev
              </SecondaryButton>
              <PrimaryButton
                onClick={() => {
                  setBannerDir("forward");
                  setBannerIndex((i) => (i + 1) % photos.length);
                }}
                className="px-3.5 py-1.5 min-h-9 text-label-md"
              >
                Next
              </PrimaryButton>
            </div>
          </div>

          <div ref={maskBannerRef} className="rounded-lg overflow-hidden">
            <SharedImageFrame
              src={currentPhoto.src}
              alt={currentPhoto.alt}
              className="aspect-[16/10] rounded-lg border border-outline-variant"
            />
          </div>
          <p className="type-body-sm text-on-surface-variant">{currentPhoto.alt}</p>
        </div>

        <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col gap-4">
          <div>
            <h3 className="type-headline-sm text-on-surface">
              GSAP Ken Burns Documentary Zoom (18s)
            </h3>
            <p className="type-body-sm text-on-surface-variant">
              Slow 1.0 → 1.06 scale pan; automatically pauses under reduced motion.
            </p>
          </div>
          <DestinationHeroImage photo={photos[0] ?? null} kenBurns aspectClass="aspect-[16/10]" />
        </div>
      </div>

      {/* 6 & 7: Layered Parallax & ScrollTrigger Reveal */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div
          ref={parallaxRef}
          className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 overflow-hidden flex flex-col gap-4"
        >
          <div>
            <h3 className="type-headline-sm text-on-surface">
              GSAP Layered Photographic Parallax
            </h3>
            <p className="type-body-sm text-on-surface-variant">
              Desktop ScrollTrigger scrub (transform-only); disabled on mobile &amp; reduced motion.
            </p>
          </div>
          <div className="relative h-56 rounded-lg overflow-hidden border border-outline-variant bg-surface-container">
            {/* GSAP ScrollTrigger scrub target using direct img transform */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              data-gsap-parallax
              data-parallax-speed="14"
              src={photos[2]?.src ?? "/demo-photos/udaipur-pichola.svg"}
              alt="Lake Pichola parallax layer"
              className="w-full h-[120%] -mt-[10%] object-cover block"
            />
            <div
              data-gsap-parallax
              data-parallax-speed="-8"
              className="absolute bottom-4 left-4 right-4 rounded-md bg-surface-container-lowest/95 border border-outline-variant px-4 py-3"
            >
              <p className="type-title-md text-on-surface">Udaipur Lakefront</p>
              <p className="type-body-sm text-on-surface-variant">
                Foreground card glides counter to background depth
              </p>
            </div>
          </div>
        </div>

        <div
          ref={scrollRevealRef}
          className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col justify-between gap-4"
        >
          <div>
            <h3 className="type-headline-sm text-on-surface">
              Scroll-Triggered Editorial Reveal
            </h3>
            <p className="type-body-md text-on-surface-variant mt-2">
              Fires once via <code>ScrollTrigger</code> when entering the viewport, then clears inline transforms.
            </p>
          </div>
          <div className="rounded-md bg-surface-container-low border border-outline-variant p-4">
            <button
              type="button"
              onClick={() => setExpandableOpen((o) => !o)}
              aria-expanded={expandableOpen}
              className="w-full flex items-center justify-between gap-2 type-title-md text-on-surface cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              <span>Interruptible Expandable Disclosure (Motion)</span>
              <MaterialIcon name={expandableOpen ? "expand_less" : "expand_more"} />
            </button>
            <MotionExpandable open={expandableOpen}>
              <p className="type-body-md text-on-surface-variant pt-3">
                Times and route estimates remain unverified planning assumptions until confirmed locally.
              </p>
            </MotionExpandable>
          </div>
        </div>
      </div>

      {/* 8, 9 & 10: Staggered Cards, Chip Insertion/Removal & Shared Image / Tab / Dialog Triggers */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div
          ref={staggerRef}
          className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col gap-4"
        >
          <div className="flex items-center justify-between gap-3">
            <h3 className="type-headline-sm text-on-surface">Animated Card Stagger</h3>
            <SecondaryButton
              onClick={() => setStaggerReplayKey((k) => k + 1)}
              className="px-3.5 py-1.5 min-h-9 text-label-md"
            >
              Replay Stagger
            </SecondaryButton>
          </div>
          <div className="grid grid-cols-3 gap-3">
            {["Day 01", "Day 02", "Day 03"].map((label) => (
              <div
                key={label}
                data-gsap-stagger
                className="rounded-md bg-surface-container-low border border-outline-variant p-4 text-center"
              >
                <p className="type-title-md text-on-surface tabular-nums">{label}</p>
                <p className="type-body-sm text-on-surface-variant">Route stop</p>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="type-headline-sm text-on-surface">
              Chip Insertion / Removal &amp; Shared Image
            </h3>
            <div className="flex gap-2">
              <SecondaryButton
                onClick={() =>
                  setLabChips((prev) => [...prev, `Stop ${prev.length + 1}`])
                }
                className="px-3.5 py-1.5 min-h-9 text-label-md"
              >
                Add Chip
              </SecondaryButton>
              <SecondaryButton
                onClick={() => setExpandedShared((e) => !e)}
                className="px-3.5 py-1.5 min-h-9 text-label-md"
              >
                {expandedShared ? "Collapse Photo" : "Expand Photo"}
              </SecondaryButton>
            </div>
          </div>

          <div className="flex flex-wrap gap-2 min-h-10 items-center">
            <AnimatePresence mode="popLayout">
              {labChips.map((chip, idx) => (
                <DestinationChip
                  key={`${chip}-${idx}`}
                  label={chip}
                  orderIndex={idx}
                  onRemove={() =>
                    setLabChips((prev) => prev.filter((_, i) => i !== idx))
                  }
                />
              ))}
            </AnimatePresence>
          </div>

          <motion.div
            layout={!reduce}
            transition={SPRING_CONFIGS.snappy}
            className={
              expandedShared
                ? "rounded-lg border border-primary overflow-hidden h-52"
                : "rounded-lg border border-outline-variant overflow-hidden h-24 w-44"
            }
          >
            {/* Motion layout transition target */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={photos[1]?.src ?? "/demo-photos/fushimi-inari-gates.svg"}
              alt="Shared layout transition preview"
              className="w-full h-full object-cover block"
            />
          </motion.div>

          <div className="flex flex-wrap gap-3 pt-1">
            <SecondaryButton onClick={onOpenDialogDemo} className="px-4 py-2 min-h-10 text-label-md">
              Trigger Dialog Transition
            </SecondaryButton>
            <SecondaryButton onClick={onOpenLightboxDemo} className="px-4 py-2 min-h-10 text-label-md">
              Trigger Gallery Expansion
            </SecondaryButton>
          </div>
        </div>
      </div>

      {/* Tab Transition Preview */}
      <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6">
        <EditorialTabs
          ariaLabel="Motion laboratory tabs"
          items={[
            {
              value: "gsap",
              label: "GSAP Choreography",
              icon: "movie",
              content: (
                <p className="type-body-md text-on-surface-variant">
                  GSAP owns masked typography reveals, scroll triggers, parallax layers, and slow Ken Burns timelines.
                </p>
              ),
            },
            {
              value: "motion",
              label: "Motion Interactions",
              icon: "touch_app",
              content: (
                <p className="type-body-md text-on-surface-variant">
                  Motion owns interruptible layout transitions, chip popLayout removal, expandable panels, and swipe gestures.
                </p>
              ),
            },
          ]}
        />
      </div>
    </div>
  );
}
