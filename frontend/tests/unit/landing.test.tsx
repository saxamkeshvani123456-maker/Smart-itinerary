// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { FinalCtaSection } from "@/components/landing/final-cta-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { LandingHero } from "@/components/landing/landing-hero";
import { ResilientLandingPhoto } from "@/components/landing/resilient-photo";
import { SampleItinerarySection } from "@/components/landing/sample-itinerary-section";
import { WorldwideHorizonsSection } from "@/components/landing/worldwide-horizons-section";
import { SiteFooter } from "@/components/layout/site-footer";
import { ALL_LANDING_PHOTOS, HERO_SLIDES } from "@/lib/landing-assets";

beforeAll(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("no-preference") || query.includes("768px"),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
});

afterEach(() => {
  cleanup();
});

describe("Landing Page components, attribution, and motion lifecycle", () => {
  it("renders all five approved sections and editorial attribution cleanly", () => {
    render(
      <div>
        <LandingHero />
        <HowItWorksSection />
        <SampleItinerarySection />
        <WorldwideHorizonsSection />
        <FinalCtaSection />
        <SiteFooter showPhotoCredits />
      </div>,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "Plan. Travel. Explore." }),
    ).toBeDefined();
    expect(screen.getByText("Illustrative Sample Itinerary")).toBeDefined();
    expect(screen.getByText("Autumn Quietude: Kyoto & Nara")).toBeDefined();
    expect(screen.getByText("Worldwide Horizons")).toBeDefined();
    expect(
      screen.getByText("Your next journey deserves more than a spreadsheet."),
    ).toBeDefined();
    expect(screen.getByRole("button", { name: "Photography Credits" })).toBeDefined();
    expect(screen.queryByText(/images per attraction/i)).toBeNull();
  });

  it("switches featured hero destinations and toggles carousel pause control", () => {
    render(<LandingHero />);

    expect(screen.getByText("Amber Fort, Jaipur")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Udaipur" }));
    expect(screen.getByText("Udaipur, Rajasthan")).toBeDefined();

    const pauseBtn = screen.getByRole("button", {
      name: "Pause background destination motion",
    });
    expect(pauseBtn.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(pauseBtn);
    expect(
      screen
        .getByRole("button", { name: "Resume background destination motion" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
  });

  it("recovers gracefully when a landing photograph fails to load", () => {
    render(
      <ResilientLandingPhoto
        src="/images/landing/missing.webp"
        alt="Amber Fort"
        width={1920}
        height={1024}
        fallbackTitle="Amber Fort, Jaipur"
      />,
    );

    const img = document.querySelector("img")!;
    fireEvent.error(img);
    expect(screen.getByText("Amber Fort, Jaipur")).toBeDefined();
    expect(screen.getByText("Editorial photograph unavailable")).toBeDefined();
  });

  it("cleans up GSAP ScrollTrigger instances when navigating away from landing page", () => {
    const { unmount } = render(
      <div>
        <LandingHero />
        <HowItWorksSection />
        <SampleItinerarySection />
        <WorldwideHorizonsSection />
        <FinalCtaSection />
      </div>,
    );

    expect(ScrollTrigger.getAll().length).toBeGreaterThanOrEqual(1);
    unmount();
    expect(ScrollTrigger.getAll().length).toBe(0);
  });

  it("preserves complete attribution and Wikimedia licence metadata for all 6 landing assets", () => {
    expect(HERO_SLIDES).toHaveLength(5);
    expect(ALL_LANDING_PHOTOS).toHaveLength(6);
    for (const photo of ALL_LANDING_PHOTOS) {
      expect(photo.src.startsWith("/images/landing/")).toBe(true);
      expect(photo.photographer.length).toBeGreaterThan(0);
      expect(photo.licenseName).toMatch(/^CC /);
      expect(photo.licenseUrl.startsWith("https://creativecommons.org/")).toBe(true);
      expect(photo.sourceUrl.startsWith("https://commons.wikimedia.org/wiki/File:")).toBe(true);
    }
  });
});
