"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import type { RefObject } from "react";

let pluginsRegistered = false;

export function ensureGsapRegistered(): void {
  if (typeof window === "undefined" || pluginsRegistered) return;
  gsap.registerPlugin(ScrollTrigger, useGSAP);
  pluginsRegistered = true;
}

/**
 * Masked editorial headline / typography reveal.
 * Never animates width/height/margin; uses GPU clip-path + translateY + opacity.
 * Automatically collapses to clean opacity fade under prefers-reduced-motion.
 */
export function useMaskedTextReveal(
  containerRef: RefObject<HTMLElement | null>,
  selector = "[data-gsap-reveal]",
  triggerKey?: unknown,
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const container = containerRef.current;
      if (!container) return;
      const targets = container.querySelectorAll<HTMLElement>(selector);
      if (targets.length === 0) return;

      const mm = gsap.matchMedia();
      mm.add(
        {
          reduce: "(prefers-reduced-motion: reduce)",
          normal: "(prefers-reduced-motion: no-preference)",
        },
        (context) => {
          const reduce = Boolean(context.conditions?.reduce);
          if (reduce) {
            gsap.fromTo(
              targets,
              { opacity: 0 },
              {
                opacity: 1,
                duration: 0.18,
                ease: "power1.out",
                clearProps: "opacity",
              },
            );
            return;
          }

          gsap.fromTo(
            targets,
            {
              opacity: 0,
              y: 18,
              clipPath: "inset(0 0 100% 0)",
            },
            {
              opacity: 1,
              y: 0,
              clipPath: "inset(0 0 0% 0)",
              duration: 0.7,
              stagger: { amount: 0.18, from: "start", ease: "power2.out" },
              ease: "power3.out",
              clearProps: "transform,clipPath,opacity",
            },
          );
        },
      );
    },
    { scope: containerRef, dependencies: [selector, triggerKey] },
  );
}

/**
 * Non-uniform staggered editorial card/section entrance.
 */
export function useEditorialStagger(
  containerRef: RefObject<HTMLElement | null>,
  selector = "[data-gsap-stagger]",
  triggerKey?: unknown,
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const container = containerRef.current;
      if (!container) return;
      const items = container.querySelectorAll<HTMLElement>(selector);
      if (items.length === 0) return;

      const mm = gsap.matchMedia();
      mm.add(
        {
          reduce: "(prefers-reduced-motion: reduce)",
          normal: "(prefers-reduced-motion: no-preference)",
        },
        (context) => {
          const reduce = Boolean(context.conditions?.reduce);
          if (reduce) {
            gsap.fromTo(
              items,
              { opacity: 0 },
              { opacity: 1, duration: 0.16, clearProps: "opacity" },
            );
            return;
          }

          gsap.fromTo(
            items,
            { opacity: 0, y: 16, scale: 0.985 },
            {
              opacity: 1,
              y: 0,
              scale: 1,
              duration: 0.48,
              stagger: { amount: 0.24, ease: "power2.inOut" },
              ease: "power3.out",
              clearProps: "transform,opacity",
            },
          );
        },
      );
    },
    { scope: containerRef, dependencies: [selector, triggerKey] },
  );
}

/**
 * Scroll-triggered editorial section reveal (fires once when scrolled into view).
 */
export function useScrollReveal(
  targetRef: RefObject<HTMLElement | null>,
  options: { y?: number; scroller?: HTMLElement | null } = {},
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const el = targetRef.current;
      if (!el) return;

      const mm = gsap.matchMedia();
      mm.add(
        {
          reduce: "(prefers-reduced-motion: reduce)",
          normal: "(prefers-reduced-motion: no-preference)",
        },
        (context) => {
          const reduce = Boolean(context.conditions?.reduce);
          if (reduce) {
            gsap.set(el, { opacity: 1, clearProps: "transform" });
            return;
          }

          gsap.fromTo(
            el,
            { opacity: 0, y: options.y ?? 20 },
            {
              opacity: 1,
              y: 0,
              duration: 0.65,
              ease: "power3.out",
              clearProps: "transform,opacity",
              scrollTrigger: {
                trigger: el,
                scroller: options.scroller ?? undefined,
                start: "top 88%",
                once: true,
              },
            },
          );
        },
      );
    },
    { scope: targetRef, dependencies: [options.y] },
  );
}

/**
 * Layered photographic parallax using transform-only ScrollTrigger scrub.
 * Disabled on reduced-motion and coarse/mobile viewports to preserve scroll smoothness.
 */
export function useLayeredParallax(
  containerRef: RefObject<HTMLElement | null>,
  layerSelector = "[data-gsap-parallax]",
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const container = containerRef.current;
      if (!container) return;
      const layers = container.querySelectorAll<HTMLElement>(layerSelector);
      if (layers.length === 0) return;

      const mm = gsap.matchMedia();
      mm.add("(min-width: 768px) and (prefers-reduced-motion: no-preference)", () => {
        layers.forEach((layer) => {
          const speed = Number.parseFloat(layer.dataset.parallaxSpeed ?? "8");
          gsap.fromTo(
            layer,
            { yPercent: -speed / 2 },
            {
              yPercent: speed / 2,
              ease: "none",
              scrollTrigger: {
                trigger: container,
                start: "top bottom",
                end: "bottom top",
                scrub: true,
              },
            },
          );
        });
      });
    },
    { scope: containerRef, dependencies: [layerSelector] },
  );
}

/**
 * Slow documentary Ken Burns image movement (18s Stitch token) with lifecycle cleanup.
 */
export function useKenBurns(
  imageRef: RefObject<HTMLElement | null>,
  active = true,
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const el = imageRef.current;
      if (!el || !active) return;

      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(
          el,
          { scale: 1, xPercent: 0, yPercent: 0 },
          {
            scale: 1.06,
            xPercent: -1,
            yPercent: -0.6,
            duration: 18,
            ease: "sine.inOut",
            repeat: -1,
            yoyo: true,
          },
        );
      });
    },
    { scope: imageRef, dependencies: [active] },
  );
}

/**
 * Directional image-mask transition (e.g. destination banner swap).
 */
export function useDirectionalImageMask(
  frameRef: RefObject<HTMLElement | null>,
  triggerKey: string | number,
  direction: "forward" | "backward" = "forward",
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const el = frameRef.current;
      if (!el) return;

      const mm = gsap.matchMedia();
      mm.add(
        {
          reduce: "(prefers-reduced-motion: reduce)",
          normal: "(prefers-reduced-motion: no-preference)",
        },
        (context) => {
          const reduce = Boolean(context.conditions?.reduce);
          if (reduce) {
            gsap.fromTo(
              el,
              { opacity: 0.4 },
              { opacity: 1, duration: 0.16, clearProps: "opacity" },
            );
            return;
          }

          const startClip =
            direction === "forward"
              ? "inset(0 0 0 100%)"
              : "inset(0 100% 0 0)";
          gsap.fromTo(
            el,
            { clipPath: startClip, opacity: 0.85, scale: 1.02 },
            {
              clipPath: "inset(0 0 0 0%)",
              opacity: 1,
              scale: 1,
              duration: 0.6,
              ease: "power3.out",
              clearProps: "clipPath,transform,opacity",
            },
          );
        },
      );
    },
    { scope: frameRef, dependencies: [triggerKey, direction] },
  );
}

/**
 * Coordinated multi-element timeline for editorial hero / section choreography.
 */
export function useCoordinatedTimeline(
  containerRef: RefObject<HTMLElement | null>,
  triggerKey?: unknown,
): void {
  ensureGsapRegistered();

  useGSAP(
    () => {
      const container = containerRef.current;
      if (!container) return;

      const lead = container.querySelector<HTMLElement>("[data-timeline-role='lead']");
      const support = container.querySelectorAll<HTMLElement>("[data-timeline-role='support']");
      const decoration = container.querySelectorAll<HTMLElement>(
        "[data-timeline-role='decoration']",
      );

      const mm = gsap.matchMedia();
      mm.add(
        {
          reduce: "(prefers-reduced-motion: reduce)",
          normal: "(prefers-reduced-motion: no-preference)",
        },
        (context) => {
          const reduce = Boolean(context.conditions?.reduce);
          const tl = gsap.timeline({
            defaults: { ease: "power3.out" },
          });

          if (reduce) {
            tl.fromTo(
              [lead, ...Array.from(support), ...Array.from(decoration)].filter(Boolean),
              { opacity: 0 },
              { opacity: 1, duration: 0.16, clearProps: "opacity" },
            );
            return;
          }

          if (lead) {
            tl.fromTo(
              lead,
              { opacity: 0, y: 16 },
              { opacity: 1, y: 0, duration: 0.6, clearProps: "transform,opacity" },
              0,
            );
          }
          if (support.length > 0) {
            tl.fromTo(
              support,
              { opacity: 0, y: 10 },
              {
                opacity: 1,
                y: 0,
                duration: 0.45,
                stagger: 0.06,
                clearProps: "transform,opacity",
              },
              0.08,
            );
          }
          if (decoration.length > 0) {
            tl.fromTo(
              decoration,
              { opacity: 0 },
              { opacity: 1, duration: 0.4, clearProps: "opacity" },
              0.04,
            );
          }
        },
      );
    },
    { scope: containerRef, dependencies: [triggerKey] },
  );
}
