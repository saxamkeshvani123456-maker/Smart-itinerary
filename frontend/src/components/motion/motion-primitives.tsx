"use client";

import {
  AnimatePresence,
  MotionConfig,
  motion,
  useReducedMotion,
} from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { MOTION_CURVES, SPRING_CONFIGS } from "@/lib/motion/tokens";

export function MotionProvider({ children }: { children: ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

/**
 * Interactive tactile card surface using Motion hardware-accelerated transforms.
 * Never attached to elements simultaneously controlled by GSAP.
 */
export function MotionInteractiveCard({
  children,
  className = "",
  onClick,
}: {
  children: ReactNode;
  className?: string;
  onClick?: () => void;
}) {
  const reduce = useReducedMotion();
  return (
    <motion.div
      whileHover={reduce ? undefined : { y: -2 }}
      whileTap={reduce ? undefined : { scale: 0.985 }}
      transition={{ duration: 0.15, ease: MOTION_CURVES.easeOutStrong }}
      onClick={onClick}
      className={className}
    >
      {children}
    </motion.div>
  );
}

/**
 * Interruptible expandable section for itinerary disclosures, assumptions, and warnings.
 */
export function MotionExpandable({
  open,
  children,
  className = "",
}: {
  open: boolean;
  children: ReactNode;
  className?: string;
}) {
  const reduce = useReducedMotion();

  return (
    <AnimatePresence initial={false}>
      {open ? (
        <motion.div
          key="expandable-content"
          initial={reduce ? { opacity: 0 } : { opacity: 0, height: 0 }}
          animate={reduce ? { opacity: 1 } : { opacity: 1, height: "auto" }}
          exit={reduce ? { opacity: 0 } : { opacity: 0, height: 0 }}
          transition={
            reduce
              ? { duration: 0.14 }
              : { duration: 0.24, ease: MOTION_CURVES.easeSurfaceEnter }
          }
          className={cn("overflow-hidden", className)}
        >
          {children}
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

/**
 * Preloads an image URL before resolving, preventing white flashes or broken swaps.
 */
export function preloadImageUrl(src: string): Promise<boolean> {
  if (typeof window === "undefined" || !src) {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    const img = new window.Image();
    img.onload = () => resolve(true);
    img.onerror = () => resolve(false);
    img.src = src;
  });
}

export interface SharedImageFrameProps {
  src: string;
  alt: string;
  layoutId?: string;
  className?: string;
  imageClassName?: string;
  fallback?: ReactNode;
  crossfadeOnly?: boolean;
  fetchPriority?: "high" | "low" | "auto";
  width?: number;
  height?: number;
  onImageError?: (src: string) => void;
  onImageChange?: (src: string) => void;
}

/**
 * Reusable shared-image transition frame.
 * Preloads the incoming src before swapping so the previous frame stays visible
 * until the new photograph is decoded, eliminating white or broken flashes.
 */
export function SharedImageFrame({
  src,
  alt,
  layoutId,
  className = "",
  imageClassName = "",
  fallback,
  crossfadeOnly = false,
  fetchPriority,
  width,
  height,
  onImageError,
  onImageChange,
}: SharedImageFrameProps) {
  const reduce = useReducedMotion();
  const [activeImage, setActiveImage] = useState<{ src: string; alt: string }>({
    src,
    alt,
  });
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    if (!src) {
      return;
    }
    preloadImageUrl(src).then((ok) => {
      if (cancelled) return;
      if (ok) {
        setFailed(false);
        setActiveImage({ src, alt });
      } else {
        setFailed(true);
        onImageError?.(src);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [src, alt, onImageError]);

  useEffect(() => {
    if (!failed && activeImage.src) onImageChange?.(activeImage.src);
  }, [failed, activeImage.src, onImageChange]);

  if (failed || !src) {
    return (
      <div
        className={cn(
          "relative overflow-hidden bg-surface-container border border-outline-variant flex items-center justify-center",
          className,
        )}
      >
        {fallback ?? (
          <span className="type-body-sm text-on-surface-variant">
            Photograph unavailable
          </span>
        )}
      </div>
    );
  }

  return (
    <motion.div
      layoutId={reduce ? undefined : layoutId}
      transition={SPRING_CONFIGS.snappy}
      className={cn("relative overflow-hidden bg-surface-container", className)}
    >
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.img
          key={activeImage.src}
          src={activeImage.src}
          alt={activeImage.alt}
          width={width}
          height={height}
          fetchPriority={fetchPriority}
          onError={() => {
            if (activeImage.src === src) setFailed(true);
            onImageError?.(activeImage.src);
          }}
          initial={reduce ? false : crossfadeOnly ? { opacity: 0 } : { opacity: 0, scale: 1.02 }}
          animate={reduce || crossfadeOnly ? { opacity: 1 } : { opacity: 1, scale: 1 }}
          exit={{ opacity: reduce ? 1 : 0 }}
          transition={{ duration: reduce ? 0 : 0.45, ease: MOTION_CURVES.easeSurfaceEnter }}
          className={cn("w-full h-full object-cover block", imageClassName)}
        />
      </AnimatePresence>
    </motion.div>
  );
}
