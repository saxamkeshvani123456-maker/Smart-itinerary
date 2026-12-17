"use client";

import Link from "next/link";
import { useState } from "react";
import { ModalDialog } from "@/components/ui/feedback";
import { ALL_LANDING_PHOTOS } from "@/lib/landing-assets";

export function SiteFooter({
  showPhotoCredits = false,
}: {
  showPhotoCredits?: boolean;
}) {
  const [creditsOpen, setCreditsOpen] = useState(false);

  return (
    <footer className="bg-surface-container-lowest border-t border-outline-variant py-10">
      <div className="max-w-7xl mx-auto px-6 md:px-10 flex flex-col gap-6">
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2 text-on-surface">
            <span className="font-headline text-title-lg">Smart Itinerary</span>
            <span className="text-on-surface-variant font-body text-body-sm">
              · The Cinematic Travel Journal
            </span>
          </div>

          <nav
            aria-label="Footer"
            className="flex flex-wrap items-center justify-center gap-6 font-label text-label-md text-on-surface-variant"
          >
            <Link
              href="/"
              className="py-2 hover:text-on-surface transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              Home
            </Link>
            <Link
              href="/plan"
              className="py-2 hover:text-on-surface transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              Plan a Trip
            </Link>
            <Link
              href="/trips"
              className="py-2 hover:text-on-surface transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              My Trips
            </Link>
            {showPhotoCredits ? (
              <button
                type="button"
                onClick={() => setCreditsOpen(true)}
                className="py-2 underline underline-offset-4 hover:text-on-surface transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm cursor-pointer"
              >
                Photography Credits
              </button>
            ) : null}
          </nav>
        </div>

        {showPhotoCredits ? (
          <p className="font-body text-body-sm text-on-surface-variant text-center sm:text-left">
            Destination photography sourced from Wikimedia Commons under Creative Commons licences (CC BY / CC BY-SA 2.0–4.0).
          </p>
        ) : null}
      </div>

      {showPhotoCredits ? (
        <ModalDialog
          open={creditsOpen}
          onOpenChange={setCreditsOpen}
          title="Photography Licences & Attribution"
          description="Curated static photography licensed under Creative Commons on Wikimedia Commons."
        >
          <ul className="flex flex-col gap-3 max-h-80 overflow-y-auto pr-1">
            {ALL_LANDING_PHOTOS.map((photo) => (
              <li
                key={photo.id}
                className="p-3 rounded-lg bg-surface-container-low border border-outline-variant text-body-sm flex flex-col gap-1"
              >
                <span className="type-title-md text-on-surface">{photo.title}</span>
                <span className="text-on-surface-variant">
                  Photographer: {photo.photographer} · Licence:{" "}
                  <a
                    href={photo.licenseUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary underline underline-offset-2"
                  >
                    {photo.licenseName}
                  </a>
                </span>
                <a
                  href={photo.sourceUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary underline underline-offset-2 w-fit"
                >
                  Wikimedia Commons File Page
                </a>
              </li>
            ))}
          </ul>
        </ModalDialog>
      ) : null}
    </footer>
  );
}
