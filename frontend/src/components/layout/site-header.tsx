"use client";

import Link from "next/link";
import { useState } from "react";
import { MaterialIcon } from "@/components/ui/icon";
import { NavigationDrawer } from "@/components/ui/navigation";
import { cn } from "@/lib/cn";

export type NavRouteKey = "home" | "plan" | "trips";

const NAV_ITEMS: ReadonlyArray<{
  key: NavRouteKey;
  label: string;
  href: string;
}> = [
  { key: "home", label: "Home", href: "/" },
  { key: "plan", label: "Plan a Trip", href: "/plan" },
  { key: "trips", label: "My Trips", href: "/trips" },
];

export function BrandLogoMark({
  variant = "hero",
}: {
  variant?: "hero" | "editorial";
}) {
  const isHero = variant === "hero";
  return (
    <Link
      href="/"
      className={cn(
        "inline-flex items-center gap-3 min-h-11 rounded-sm focus-visible:outline-none focus-visible:ring-2",
        isHero
          ? "text-on-primary focus-visible:ring-secondary"
          : "text-on-surface focus-visible:ring-primary",
      )}
    >
      <svg
        className={cn("w-8 h-8 shrink-0", isHero ? "text-secondary" : "text-primary")}
        viewBox="0 0 36 36"
        fill="none"
        aria-hidden="true"
      >
        <path
          d="M4 27L13.5 11L20 21.5L24.5 15L32 27H4Z"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinejoin="round"
        />
        {isHero ? (
          <path
            d="M10.5 27L16.5 17.5L22.5 27"
            stroke="#F7F5EF"
            strokeWidth="1.25"
            strokeLinejoin="round"
          />
        ) : null}
        <circle
          cx="26"
          cy="9"
          r="2"
          fill={isHero ? "currentColor" : "#CF9874"}
        />
      </svg>
      <span
        className={cn(
          "font-headline tracking-tight",
          isHero
            ? "text-headline-sm text-on-primary"
            : "text-title-lg text-on-surface",
        )}
      >
        Smart Itinerary
      </span>
    </Link>
  );
}

export function SiteHeader({
  activeRoute,
  variant = "editorial",
  ctaLabel = "Plan Your Journey",
  className = "",
}: {
  activeRoute: NavRouteKey;
  variant?: "hero" | "editorial";
  ctaLabel?: string;
  className?: string;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const isHero = variant === "hero";

  return (
    <>
      <header
        data-timeline-role={isHero ? "support" : undefined}
        className={cn(
          isHero
            ? "relative z-20 w-full max-w-7xl mx-auto px-6 md:px-10 py-6 flex items-center justify-between gap-6"
            : "bg-surface border-b border-outline-variant sticky top-0 z-30",
          className,
        )}
      >
        <div
          className={cn(
            isHero
              ? "w-full flex items-center justify-between gap-6"
              : "max-w-7xl mx-auto px-6 md:px-10 h-16 flex items-center justify-between gap-6",
          )}
        >
          <BrandLogoMark variant={variant} />

          <nav aria-label="Primary" className="hidden md:flex items-center gap-8">
            {NAV_ITEMS.map((item) => {
              const active = item.key === activeRoute;
              if (isHero) {
                return (
                  <Link
                    key={item.key}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "inline-flex items-center min-h-11 font-label text-label-lg transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary rounded-sm px-1 relative",
                      active
                        ? "text-on-primary after:content-[''] after:absolute after:inset-x-1 after:bottom-2 after:h-px after:bg-secondary"
                        : "text-on-primary/85 hover:text-on-primary",
                    )}
                  >
                    {item.label}
                  </Link>
                );
              }
              return (
                <Link
                  key={item.key}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "font-label text-label-lg transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm px-1 py-5",
                    active
                      ? "text-primary border-b-2 border-primary"
                      : "text-on-surface-variant hover:text-on-surface border-b-2 border-transparent",
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-3">
            <Link
              href="/plan"
              className={cn(
                "hidden sm:inline-flex items-center justify-center gap-2 rounded-full font-label text-label-lg transition-transform duration-state-change active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2",
                isHero
                  ? "px-5 py-2.5 min-h-11 bg-secondary text-on-secondary hover:opacity-95 focus-visible:ring-secondary focus-visible:ring-offset-charcoal"
                  : "px-4 py-2 min-h-11 bg-primary text-on-primary text-label-md hover:opacity-95 focus-visible:ring-primary focus-visible:ring-offset-surface",
              )}
            >
              <span>{ctaLabel}</span>
            </Link>

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation menu"
              aria-expanded={drawerOpen}
              className={cn(
                "md:hidden inline-flex items-center justify-center w-11 h-11 min-w-11 min-h-11 rounded-full border transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 cursor-pointer",
                isHero
                  ? "border-on-primary/35 text-on-primary hover:bg-charcoal/60 focus-visible:ring-secondary"
                  : "border-outline-variant text-on-surface hover:bg-surface-container-low focus-visible:ring-primary",
              )}
            >
              <MaterialIcon name="menu" className="text-title-lg" />
            </button>
          </div>
        </div>
      </header>

      <NavigationDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        title="Smart Itinerary"
      >
        <nav aria-label="Mobile Navigation" className="flex flex-col gap-2">
          {NAV_ITEMS.map((item) => {
            const active = item.key === activeRoute;
            return (
              <Link
                key={item.key}
                href={item.href}
                onClick={() => setDrawerOpen(false)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "font-title text-title-md py-3 min-h-11 flex items-center border-b border-outline-variant transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm",
                  active ? "text-primary font-semibold" : "text-on-surface",
                )}
              >
                {item.label}
              </Link>
            );
          })}
          <Link
            href="/plan"
            onClick={() => setDrawerOpen(false)}
            className="mt-4 inline-flex items-center justify-center gap-2 px-5 py-3 min-h-11 rounded-full bg-primary text-on-primary font-label text-label-lg hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
          >
            <span>{ctaLabel}</span>
            <MaterialIcon name="arrow_forward" className="text-title-md" />
          </Link>
        </nav>
      </NavigationDrawer>
    </>
  );
}
