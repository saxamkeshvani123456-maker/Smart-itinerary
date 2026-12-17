"use client";

import { Dialog } from "@base-ui/react/dialog";
import { motion, useReducedMotion } from "motion/react";
import { useCallback, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { cn } from "@/lib/cn";
import { MOTION_CURVES } from "@/lib/motion/tokens";
import { SharedImageFrame } from "@/components/motion/motion-primitives";
import { IconButton } from "@/components/ui/button";
import { MaterialIcon } from "@/components/ui/icon";
import { PhotoAttribution, type PhotoRecord } from "./photo-primitives";

export interface GalleryLightboxProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  photos: readonly PhotoRecord[];
  activeIndex: number;
  onIndexChange: (index: number) => void;
  title?: string;
}

export function GalleryLightbox({
  open,
  onOpenChange,
  photos,
  activeIndex,
  onIndexChange,
  title = "Attraction Photograph Gallery",
}: GalleryLightboxProps) {
  const reduce = useReducedMotion();
  const safeIndex =
    photos.length > 0 ? Math.max(0, Math.min(activeIndex, photos.length - 1)) : 0;
  const activePhoto = photos[safeIndex];

  const goPrev = useCallback(() => {
    if (photos.length <= 1) return;
    onIndexChange((safeIndex - 1 + photos.length) % photos.length);
  }, [photos.length, safeIndex, onIndexChange]);

  const goNext = useCallback(() => {
    if (photos.length <= 1) return;
    onIndexChange((safeIndex + 1) % photos.length);
  }, [photos.length, safeIndex, onIndexChange]);

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      goPrev();
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      goNext();
    }
  };

  if (!activePhoto) {
    return null;
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-charcoal/80 transition-opacity duration-200 data-[starting-style]:opacity-0 data-[ending-style]:opacity-0 motion-reduce:transition-none" />
        <Dialog.Popup
          onKeyDown={handleKeyDown}
          className="fixed inset-3 sm:inset-6 z-50 mx-auto max-w-5xl rounded-xl bg-surface-container-lowest text-on-surface border border-outline-variant shadow-[var(--shadow-editorial)] flex flex-col overflow-hidden transition-[transform,opacity] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] data-[starting-style]:opacity-0 data-[starting-style]:scale-[0.96] data-[ending-style]:opacity-0 data-[ending-style]:scale-[0.96] motion-reduce:transition-none focus-visible:outline-none"
        >
          <header className="px-5 py-4 border-b border-outline-variant flex items-center justify-between gap-4 bg-surface-container-lowest">
            <div className="min-w-0">
              <Dialog.Title className="type-headline-sm text-on-surface truncate">
                {title}
              </Dialog.Title>
              <Dialog.Description className="type-body-sm text-on-surface-variant tabular-nums">
                Photograph {safeIndex + 1} of {photos.length} · {activePhoto.alt}
              </Dialog.Description>
            </div>
            <Dialog.Close
              aria-label="Close lightbox"
              render={<IconButton label="Close lightbox" />}
            >
              <MaterialIcon name="close" className="text-title-md" />
            </Dialog.Close>
          </header>

          <div className="relative flex-1 min-h-0 bg-surface-container flex items-center justify-center p-4 overflow-hidden">
            <motion.div
              drag={photos.length > 1 && !reduce ? "x" : false}
              dragConstraints={{ left: 0, right: 0 }}
              dragElastic={0.18}
              onDragEnd={(_event, info) => {
                if (info.offset.x > 60 || info.velocity.x > 300) {
                  goPrev();
                } else if (info.offset.x < -60 || info.velocity.x < -300) {
                  goNext();
                }
              }}
              transition={{ duration: 0.2, ease: MOTION_CURVES.easeOutStrong }}
              className="w-full h-full flex items-center justify-center"
            >
              <SharedImageFrame
                src={activePhoto.src}
                alt={activePhoto.alt}
                className="w-full max-h-[56vh] aspect-[16/10] rounded-lg border border-outline-variant"
              />
            </motion.div>

            {photos.length > 1 ? (
              <>
                <IconButton
                  label="Previous photograph"
                  onClick={goPrev}
                  className="absolute left-3 sm:left-5 top-1/2 -translate-y-1/2 shadow-[var(--shadow-editorial)]"
                >
                  <MaterialIcon name="chevron_left" className="text-title-lg" />
                </IconButton>
                <IconButton
                  label="Next photograph"
                  onClick={goNext}
                  className="absolute right-3 sm:right-5 top-1/2 -translate-y-1/2 shadow-[var(--shadow-editorial)]"
                >
                  <MaterialIcon name="chevron_right" className="text-title-lg" />
                </IconButton>
              </>
            ) : null}
          </div>

          <footer className="px-5 py-4 border-t border-outline-variant bg-surface-container-lowest flex flex-col gap-3">
            <PhotoAttribution photo={activePhoto} />

            {photos.length > 1 ? (
              <div className="flex items-center gap-2 overflow-x-auto pt-1">
                {photos.map((photo, idx) => {
                  const selected = idx === safeIndex;
                  return (
                    <button
                      key={photo.id}
                      type="button"
                      onClick={() => onIndexChange(idx)}
                      aria-label={`Select photograph ${idx + 1}: ${photo.alt}`}
                      aria-current={selected ? "true" : undefined}
                      className={cn(
                        "w-16 h-12 rounded overflow-hidden border-2 shrink-0 transition-opacity focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary cursor-pointer",
                        selected
                          ? "border-primary opacity-100"
                          : "border-outline-variant opacity-65 hover:opacity-100",
                      )}
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={photo.thumbnailSrc ?? photo.src}
                        alt=""
                        className="w-full h-full object-cover block"
                      />
                    </button>
                  );
                })}
              </div>
            ) : null}
          </footer>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
