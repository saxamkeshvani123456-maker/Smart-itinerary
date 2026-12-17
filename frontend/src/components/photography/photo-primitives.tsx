"use client";

import { useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { PhotoRecord } from "@/lib/api/photo-records";
import { useKenBurns } from "@/lib/motion/gsap-choreography";
import { SecondaryButton, PrimaryButton } from "@/components/ui/button";
import { MaterialIcon } from "@/components/ui/icon";
import { Skeleton } from "@/components/ui/feedback";

export type { PhotoRecord };

export function formatPhotoCountLabel(count: number): string {
  return count === 1 ? "1 photograph" : `${count} photographs`;
}

export function isProtectedManualPhotoUrl(src: string): boolean {
  return src.startsWith("/api/bff/manual/");
}

export function ImageSkeleton({
  aspectClass = "aspect-[4/3]",
  className = "",
}: {
  aspectClass?: string;
  className?: string;
}) {
  return (
    <Skeleton
      className={cn("w-full rounded-md border border-outline-variant", aspectClass, className)}
    />
  );
}

export function MissingPhotoPlaceholder({
  label = "No photograph available",
  aspectClass = "aspect-[4/3]",
  action,
  className = "",
}: {
  label?: string;
  aspectClass?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "w-full rounded-md bg-surface-container border border-outline-variant flex flex-col items-center justify-center gap-2 p-4 text-center",
        aspectClass,
        className,
      )}
    >
      <MaterialIcon name="landscape" className="text-headline-md text-on-surface-variant" />
      <p className="type-body-sm text-on-surface-variant">{label}</p>
      {action}
    </div>
  );
}

export function PhotoCountOverlay({
  count,
  className = "",
}: {
  count: number;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-charcoal/85 text-warm-ivory type-label-sm tabular-nums",
        className,
      )}
    >
      <MaterialIcon name="photo_library" className="text-[13px]" />
      <span>{count}</span>
    </span>
  );
}

export function PhotoAttribution({
  photo,
  compact = false,
  className = "",
}: {
  photo: Pick<
    PhotoRecord,
    | "source"
    | "author"
    | "attribution"
    | "licenseName"
    | "licenseUrl"
    | "sourcePage"
    | "filePage"
    | "imageTitle"
  >;
  compact?: boolean;
  className?: string;
}) {
  const isManual = photo.source === "manual";

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={cn(
            "px-2 py-0.5 rounded-full type-label-sm border",
            isManual
              ? "bg-secondary-container text-on-secondary-container border-secondary/40"
              : "bg-tertiary-container text-on-tertiary-container border-tertiary",
          )}
        >
          {isManual ? "Manual upload" : "Wikimedia / Wikipedia"}
        </span>
        {photo.licenseName && photo.licenseUrl ? (
          <a
            href={photo.licenseUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="type-body-sm text-primary underline underline-offset-2 hover:opacity-80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
          >
            {photo.licenseName}
          </a>
        ) : photo.licenseName ? (
          <span className="type-body-sm text-on-surface-variant">{photo.licenseName}</span>
        ) : null}
      </div>

      {!compact ? (
        <p className="type-body-sm text-on-surface-variant">
          {photo.attribution ?? photo.author ?? (isManual ? "Traveller photograph" : "Attribution pending")}
        </p>
      ) : null}

      {!compact && (photo.sourcePage || photo.filePage) ? (
        <div className="flex flex-wrap items-center gap-3 type-body-sm">
          {photo.sourcePage ? (
            <a
              href={photo.sourcePage}
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary underline underline-offset-2 hover:opacity-80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              Source page
            </a>
          ) : null}
          {photo.filePage && photo.filePage !== photo.sourcePage ? (
            <a
              href={photo.filePage}
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary underline underline-offset-2 hover:opacity-80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              File page
            </a>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function DestinationHeroImage({
  photo,
  kenBurns = true,
  aspectClass = "aspect-[16/9]",
  className = "",
  children,
}: {
  photo: PhotoRecord | null;
  kenBurns?: boolean;
  aspectClass?: string;
  className?: string;
  children?: ReactNode;
}) {
  const imageRef = useRef<HTMLImageElement | null>(null);
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  useKenBurns(imageRef, kenBurns && Boolean(photo?.src) && failedSrc !== photo?.src);

  const hasError = !photo?.src || failedSrc === photo.src;

  return (
    <div
      className={cn(
        "relative w-full overflow-hidden rounded-xl border border-outline-variant bg-primary",
        aspectClass,
        className,
      )}
    >
      {hasError ? (
        <MissingPhotoPlaceholder
          label="Destination photograph unavailable"
          aspectClass="h-full"
          className="border-0 rounded-none"
        />
      ) : (
        // Protected manual BFF images & local SVG plates bypass Next shared optimization cache
        // eslint-disable-next-line @next/next/no-img-element
        <img
          ref={imageRef}
          src={photo.src}
          alt={photo.alt}
          width={photo.width ?? 1200}
          height={photo.height ?? 800}
          onError={() => setFailedSrc(photo.src)}
          className="w-full h-full object-cover block"
        />
      )}
      {children}
    </div>
  );
}

export function EditorialPhotoCard({
  photo,
  countOverlay,
  onOpen,
  aspectClass = "aspect-[4/3]",
  className = "",
}: {
  photo: PhotoRecord;
  countOverlay?: number;
  onOpen?: () => void;
  aspectClass?: string;
  className?: string;
}) {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const displaySrc = photo.thumbnailSrc ?? photo.src;

  return (
    <article
      className={cn(
        "rounded-lg bg-surface-container-lowest border border-outline-variant overflow-hidden flex flex-col shadow-[var(--shadow-editorial)]",
        className,
      )}
    >
      <div className={cn("relative w-full bg-surface-container overflow-hidden", aspectClass)}>
        {!loaded && !failed ? (
          <ImageSkeleton aspectClass="h-full" className="absolute inset-0 border-0 rounded-none" />
        ) : null}

        {failed ? (
          <MissingPhotoPlaceholder
            label="Could not load photograph"
            aspectClass="h-full"
            className="border-0 rounded-none"
          />
        ) : (
          <button
            type="button"
            onClick={onOpen}
            disabled={!onOpen}
            aria-label={onOpen ? `Open ${photo.alt} in gallery` : photo.alt}
            className={cn(
              "w-full h-full block focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary",
              onOpen ? "cursor-pointer" : "cursor-default",
            )}
          >
            {/* Always render protected /api/bff/manual/* bytes directly via img without Next shared cache */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={displaySrc}
              alt={photo.alt}
              loading="lazy"
              width={photo.width ?? 640}
              height={photo.height ?? 480}
              onLoad={() => setLoaded(true)}
              onError={() => {
                setFailed(true);
                setLoaded(true);
              }}
              className={cn(
                "w-full h-full object-cover transition-opacity duration-300",
                loaded ? "opacity-100" : "opacity-0",
              )}
            />
          </button>
        )}

        {countOverlay && countOverlay > 1 ? (
          <PhotoCountOverlay count={countOverlay} className="absolute bottom-2.5 right-2.5" />
        ) : null}
      </div>

      <div className="p-4 flex flex-col gap-2">
        <p className="type-title-md text-on-surface">{photo.imageTitle ?? photo.alt}</p>
        <PhotoAttribution photo={photo} />
      </div>
    </article>
  );
}

export function AttractionThumbnail({
  photo,
  onClick,
  className = "",
}: {
  photo: PhotoRecord | null;
  onClick?: () => void;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);

  if (!photo || failed) {
    return (
      <MissingPhotoPlaceholder
        label="No photo"
        aspectClass="aspect-[4/3]"
        className={cn("p-2", className)}
      />
    );
  }

  const imgNode = (
    <>
      {/* Bypass Next shared image cache for protected manual BFF photographs */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={photo.thumbnailSrc ?? photo.src}
        alt={photo.alt}
        loading="lazy"
        width={photo.width ?? 480}
        height={photo.height ?? 360}
        onError={() => setFailed(true)}
        className="w-full h-full object-cover block"
      />
    </>
  );

  const frameClass = cn(
    "relative w-full aspect-[4/3] rounded-md overflow-hidden border border-outline-variant bg-surface-container block",
    onClick
      ? "hover:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary cursor-pointer"
      : "",
    className,
  );

  if (!onClick) {
    return <div className={frameClass}>{imgNode}</div>;
  }

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`View ${photo.alt}`}
      className={frameClass}
    >
      {imgNode}
    </button>
  );
}

export function ResponsiveThumbnailGrid({
  photos,
  onSelectPhoto,
  emptyLabel = "Photographs are not available for this attraction yet.",
  onRetrySearch,
  retryingSearch = false,
  onAddManualPhoto,
  className = "",
  compact = false,
}: {
  photos: readonly PhotoRecord[];
  onSelectPhoto?: (index: number) => void;
  emptyLabel?: string;
  onRetrySearch?: () => void;
  retryingSearch?: boolean;
  onAddManualPhoto?: () => void;
  className?: string;
  compact?: boolean;
}) {
  if (photos.length === 0) {
    return (
      <MissingPhotoPlaceholder
        label={emptyLabel}
        aspectClass="min-h-56"
        action={
          onRetrySearch || onAddManualPhoto ? (
            <div className="flex flex-wrap items-center justify-center gap-2.5 mt-2">
              {onRetrySearch ? (
                <PrimaryButton
                  onClick={onRetrySearch}
                  loading={retryingSearch}
                  loadingLabel="Searching..."
                  className="px-4 py-2 min-h-10 text-label-md"
                >
                  Retry Photo Search
                </PrimaryButton>
              ) : null}
              {onAddManualPhoto ? (
                <SecondaryButton
                  onClick={onAddManualPhoto}
                  className="px-4 py-2 min-h-10 text-label-md"
                >
                  Add Your Own Photo
                </SecondaryButton>
              ) : null}
            </div>
          ) : undefined
        }
        className={className}
      />
    );
  }

  if (compact) return (
    <div data-photo-grid className={cn("grid grid-cols-2 gap-2", className)}>
      {photos.map((photo, index) => <AttractionThumbnail key={photo.id} photo={photo}
        onClick={onSelectPhoto ? () => onSelectPhoto(index) : undefined} />)}
    </div>
  );

  const gridColsClass =
    photos.length === 1
      ? "grid-cols-1 max-w-md"
      : photos.length === 2
        ? "grid-cols-1 sm:grid-cols-2"
        : photos.length === 3
          ? "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3"
          : "grid-cols-2 sm:grid-cols-3 lg:grid-cols-4";

  return (
    <div className={cn("grid gap-4", gridColsClass, className)}>
      {photos.map((photo, index) => (
        <EditorialPhotoCard
          key={photo.id}
          photo={photo}
          onOpen={onSelectPhoto ? () => onSelectPhoto(index) : undefined}
        />
      ))}
    </div>
  );
}
