"use client";

import { useState } from "react";
import { MaterialIcon } from "@/components/ui/icon";
import { cn } from "@/lib/cn";

export function ResilientLandingPhoto({
  src,
  alt,
  width,
  height,
  fallbackTitle,
  className = "",
  imageClassName = "",
  priority = false,
}: {
  src: string;
  alt: string;
  width: number;
  height: number;
  fallbackTitle: string;
  className?: string;
  imageClassName?: string;
  priority?: boolean;
}) {
  const [failed, setFailed] = useState(false);

  if (failed || !src) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={cn(
          "w-full h-full bg-surface-container flex flex-col items-center justify-center gap-2 p-6 text-center text-on-surface-variant",
          className,
        )}
      >
        <MaterialIcon name="landscape" className="text-headline-md text-primary" />
        <p className="font-title text-title-md text-on-surface">{fallbackTitle}</p>
        <p className="font-body text-body-sm text-on-surface-variant">
          Editorial photograph unavailable
        </p>
      </div>
    );
  }

  return (
    // Bundled static WebP assets served directly with explicit dimensions and zero runtime provider calls
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={alt}
      width={width}
      height={height}
      loading={priority ? "eager" : "lazy"}
      decoding="async"
      fetchPriority={priority ? "high" : "auto"}
      onError={() => setFailed(true)}
      className={cn("w-full h-full object-cover block", imageClassName, className)}
    />
  );
}
