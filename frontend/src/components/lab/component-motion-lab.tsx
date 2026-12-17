"use client";

import { AnimatePresence } from "motion/react";
import { useState } from "react";
import {
  DestructiveButton,
  IconButton,
  PrimaryButton,
  SecondaryButton,
  TextButton,
} from "@/components/ui/button";
import {
  ActivityCard,
  DestinationPhotoCard,
  EditorialCard,
  EmptyStateCard,
  SavedTripCard,
  SelectablePreferenceCard,
  WarningCard,
} from "@/components/ui/card";
import {
  ActionChip,
  DestinationChip,
  FilterChip,
  IconChip,
  ProvenanceBadge,
} from "@/components/ui/chips";
import {
  ConfirmationDialog,
  EditorialTooltip,
  EmptyState,
  ErrorState,
  IndeterminateLoader,
  InlineAlert,
  ModalDialog,
  SkeletonCard,
  editorialToast,
} from "@/components/ui/feedback";
import {
  CheckboxField,
  DateField,
  NumericStepper,
  RadioGroup,
  SelectField,
  TextAreaField,
} from "@/components/ui/form-controls";
import { MaterialIcon } from "@/components/ui/icon";
import { TextField } from "@/components/ui/input-field";
import { MotionPreferenceStatus } from "@/components/ui/motion-status";
import {
  Breadcrumbs,
  DayPills,
  EditorialTabs,
  NavigationDrawer,
  PaginationControls,
  WizardStepper,
} from "@/components/ui/navigation";
import { GalleryLightbox } from "@/components/photography/gallery-lightbox";
import {
  AttractionThumbnail,
  ImageSkeleton,
  PhotoAttribution,
  PhotoCountOverlay,
  ResponsiveThumbnailGrid,
  type PhotoRecord,
} from "@/components/photography/photo-primitives";
import { MotionLabSection } from "./motion-lab-section";

const DEMO_PHOTOS: PhotoRecord[] = [
  {
    id: "photo-amber-fort",
    src: "/demo-photos/amber-fort-dawn.svg",
    thumbnailSrc: "/demo-photos/amber-fort-dawn.svg",
    alt: "Amer Fort limestone ramparts at dawn, Jaipur",
    source: "automatic",
    imageTitle: "Amer Fort Dawn Ramparts (Local Demo Plate)",
    author: "Smart Itinerary Editorial Plate",
    attribution: "Local licensed SVG architectural plate for offline Phase F1.4 testing",
    licenseName: "CC0 1.0",
    licenseUrl: "https://creativecommons.org/publicdomain/zero/1.0/",
    sourcePage: "https://commons.wikimedia.org/wiki/Main_Page",
    width: 1200,
    height: 800,
  },
  {
    id: "photo-fushimi-inari",
    src: "/demo-photos/fushimi-inari-gates.svg",
    thumbnailSrc: "/demo-photos/fushimi-inari-gates.svg",
    alt: "Fushimi Inari Taisha cedar trail and torii gates, Kyoto",
    source: "automatic",
    imageTitle: "Fushimi Inari Cedar Trail (Local Demo Plate)",
    author: "Smart Itinerary Editorial Plate",
    attribution: "Local licensed SVG architectural plate for offline Phase F1.4 testing",
    licenseName: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    sourcePage: "https://commons.wikimedia.org/wiki/Main_Page",
    width: 1200,
    height: 800,
  },
  {
    id: "photo-udaipur",
    src: "/demo-photos/udaipur-pichola.svg",
    thumbnailSrc: "/demo-photos/udaipur-pichola.svg",
    alt: "Lake Pichola pavilion reflections, Udaipur",
    source: "manual",
    imageTitle: "Traveller photograph — Lake Pichola",
    attribution: "Manual traveller upload preview",
    width: 1200,
    height: 800,
  },
];

const BROKEN_PHOTO: PhotoRecord = {
  id: "photo-broken",
  src: "/demo-photos/does-not-exist.png",
  alt: "Missing destination image fallback test",
  source: "automatic",
  imageTitle: "Broken image fallback test",
};

export function ComponentMotionLab() {
  const [loadingBtn, setLoadingBtn] = useState(false);
  const [travellers, setTravellers] = useState(2);
  const [tripType, setTripType] = useState("round_trip");
  const [accommodation, setAccommodation] = useState("standard");
  const [avoidNight, setAvoidNight] = useState(true);
  const [instructions, setInstructions] = useState(
    "Keep mornings unhurried and allow time for tea breaks.",
  );
  const [destinations, setDestinations] = useState([
    "Kyoto, Japan",
    "Fushimi Inari Taisha",
    "Nara, Japan",
  ]);
  const [newDest, setNewDest] = useState("");
  const [activeDay, setActiveDay] = useState(1);
  const [pageOffset, setPageOffset] = useState(0);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState(0);

  const addDestination = () => {
    const trimmed = newDest.trim();
    if (!trimmed) return;
    setDestinations((prev) => [...prev, trimmed]);
    setNewDest("");
  };

  return (
    <div className="min-h-dvh bg-surface text-on-surface">
      <header className="sticky top-0 z-30 border-b border-outline-variant bg-surface-container-lowest">
        <div className="max-w-7xl mx-auto px-4 md:px-8 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <IconButton label="Open navigation drawer" onClick={() => setDrawerOpen(true)}>
              <MaterialIcon name="menu" className="text-title-lg" />
            </IconButton>
            <div>
              <p className="type-title-md text-on-surface">Smart Itinerary</p>
              <p className="type-body-sm text-on-surface-variant">
                Phase F1.4 Development Component &amp; Motion Laboratory
              </p>
            </div>
          </div>
          <MotionPreferenceStatus />
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 md:px-8 py-8 md:py-16 flex flex-col gap-16">
        {/* 1. Typography & Colour System */}
        <section aria-labelledby="sec-type-color" className="flex flex-col gap-6">
          <div className="rounded-xl bg-surface-container-lowest border border-outline-variant p-6 md:p-10 shadow-[var(--shadow-editorial)]">
            <p className="type-label-md text-on-surface-variant mb-2">
              Internal Development Laboratory · Not Public Production UI
            </p>
            <h1 id="sec-type-color" className="type-display-xl text-on-surface max-w-3xl">
              Smart Itinerary — The Cinematic Travel Journal
            </h1>
            <p className="type-body-lg text-on-surface-variant mt-4 max-w-2xl">
              Interactive verification of all reusable Stitch Design System primitives,
              photography frames, accessible dialogs, GSAP choreography, and Motion physics.
            </p>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            {[
              { name: "Warm Ivory", hex: "#F7F5EF", bg: "bg-warm-ivory text-charcoal" },
              { name: "Deep Forest", hex: "#183E35", bg: "bg-deep-forest text-on-primary" },
              { name: "Muted Sage", hex: "#B9C7AC", bg: "bg-muted-sage text-on-tertiary" },
              { name: "Warm Clay", hex: "#CF9874", bg: "bg-warm-clay text-on-secondary" },
              { name: "Charcoal", hex: "#202522", bg: "bg-charcoal text-warm-ivory" },
            ].map((swatch) => (
              <div
                key={swatch.name}
                className={`${swatch.bg} rounded-md border border-outline-variant p-4 flex flex-col justify-between min-h-20`}
              >
                <span className="type-title-md">{swatch.name}</span>
                <span className="type-body-sm tabular-nums">{swatch.hex}</span>
              </div>
            ))}
          </div>
        </section>

        {/* 2. Buttons & Form Controls */}
        <section aria-labelledby="sec-buttons-forms" className="flex flex-col gap-6">
          <h2 id="sec-buttons-forms" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            2. Buttons &amp; Form Controls
          </h2>

          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-wrap items-center gap-3">
            <PrimaryButton>Plan Your Journey</PrimaryButton>
            <SecondaryButton>Discover How It Works</SecondaryButton>
            <TextButton>Skip Optional Step</TextButton>
            <DestructiveButton onClick={() => setConfirmOpen(true)}>
              Delete Itinerary
            </DestructiveButton>
            <PrimaryButton
              loading={loadingBtn}
              loadingLabel="Validating..."
              onClick={() => {
                setLoadingBtn(true);
                setTimeout(() => setLoadingBtn(false), 900);
              }}
            >
              Test Loading State
            </PrimaryButton>
            <PrimaryButton disabled>Disabled</PrimaryButton>
            <IconButton label="Explore destinations">
              <MaterialIcon name="explore" className="text-title-lg" />
            </IconButton>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-6">
            <TextField
              label="Starting location"
              leadingIcon="location_on"
              defaultValue="Kyoto Station, Kyoto"
              maxLength={200}
              showCharCount
              hint="Required text, 1–200 characters."
            />
            <SelectField
              label="Accommodation style"
              value={accommodation}
              onChange={(e) => setAccommodation(e.target.value)}
              options={[
                { value: "auto", label: "Auto (balanced)" },
                { value: "standard", label: "Standard" },
                { value: "affordable", label: "Affordable" },
                { value: "luxury", label: "Luxury" },
                { value: "hostel", label: "Hostel" },
                { value: "resort", label: "Resort" },
              ]}
            />
            <DateField
              label="Start date"
              defaultValue="2027-04-10"
              hint="Inclusive calendar day anchor."
            />
            <NumericStepper
              label="Traveller count"
              value={travellers}
              onChange={setTravellers}
              min={1}
              max={14}
              unitLabel="travellers"
              hint="Supports 1–14 days for itinerary generation."
            />
            <div className="md:col-span-2">
              <RadioGroup
                name="trip-type-demo"
                legend="Trip structure"
                value={tripType}
                onChange={setTripType}
                options={[
                  {
                    value: "round_trip",
                    label: "Round trip",
                    description: "Returns to your starting location.",
                  },
                  {
                    value: "one_way",
                    label: "One way",
                    description: "Ends at your final destination or specified endpoint.",
                  },
                ]}
              />
            </div>
            <div className="md:col-span-2">
              <CheckboxField
                label="Keep mornings quiet"
                description="Prefer calm early walks before midday sightseeing."
                defaultChecked
              />
            </div>
            <div className="md:col-span-2">
              <TextAreaField
                label="Special instructions"
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                maxLength={4000}
                hint="Natural language preserved verbatim up to 4,000 characters."
              />
            </div>
          </div>
        </section>

        {/* 3. Destination Chips & Preference Cards */}
        <section aria-labelledby="sec-chips-prefs" className="flex flex-col gap-6">
          <h2 id="sec-chips-prefs" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            3. Destination Chips &amp; Preference Cards
          </h2>

          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col gap-5">
            <div className="flex flex-wrap items-end gap-3">
              <div className="flex-1 min-w-60">
                <TextField
                  label="Add ordered destination"
                  leadingIcon="add_location_alt"
                  value={newDest}
                  onChange={(e) => setNewDest(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addDestination();
                    }
                  }}
                  placeholder="e.g., Arashiyama Bamboo Grove"
                />
              </div>
              <PrimaryButton onClick={addDestination}>Add Destination</PrimaryButton>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <AnimatePresence mode="popLayout">
                {destinations.map((dest, index) => (
                  <DestinationChip
                    key={dest}
                    label={dest}
                    orderIndex={index}
                    canMoveUp={index > 0}
                    canMoveDown={index < destinations.length - 1}
                    onMoveUp={() =>
                      setDestinations((prev) => {
                        const copy = [...prev];
                        const item = copy[index];
                        const prevItem = copy[index - 1];
                        if (item && prevItem) {
                          copy[index - 1] = item;
                          copy[index] = prevItem;
                        }
                        return copy;
                      })
                    }
                    onMoveDown={() =>
                      setDestinations((prev) => {
                        const copy = [...prev];
                        const item = copy[index];
                        const nextItem = copy[index + 1];
                        if (item && nextItem) {
                          copy[index + 1] = item;
                          copy[index] = nextItem;
                        }
                        return copy;
                      })
                    }
                    onRemove={() =>
                      setDestinations((prev) => prev.filter((item) => item !== dest))
                    }
                  />
                ))}
              </AnimatePresence>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-outline-variant">
              <ActionChip icon="schedule">Avoid night travel</ActionChip>
              <FilterChip selected={avoidNight} onClick={() => setAvoidNight((v) => !v)}>
                Avoid crowded places
              </FilterChip>
              <IconChip icon="auto_awesome">Let AI decide</IconChip>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-outline-variant">
              <ProvenanceBadge kind="user-provided" />
              <ProvenanceBadge kind="default" />
              <ProvenanceBadge kind="derived" />
              <ProvenanceBadge kind="ai-decided" />
              <ProvenanceBadge kind="requested-attraction" />
              <ProvenanceBadge kind="optional-discovery" />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {[
              {
                id: "standard",
                title: "Standard",
                description: "Well-located boutique stays with reliable transit access.",
              },
              {
                id: "luxury",
                title: "Luxury",
                description: "Heritage palaces, ryokans, and quiet refined retreats.",
              },
              {
                id: "affordable",
                title: "Affordable",
                description: "Clean, characterful guesthouses close to transit hubs.",
              },
            ].map((item) => (
              <SelectablePreferenceCard
                key={item.id}
                title={item.title}
                description={item.description}
                selected={accommodation === item.id}
                onSelect={() => setAccommodation(item.id)}
              />
            ))}
          </div>
        </section>

        {/* 4. Navigation & Tabs */}
        <section aria-labelledby="sec-nav-tabs" className="flex flex-col gap-6">
          <h2 id="sec-nav-tabs" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            4. Navigation &amp; Tabs
          </h2>

          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-col gap-6">
            <Breadcrumbs
              items={[
                { label: "Home", href: "#" },
                { label: "My Trips", href: "#" },
                { label: "Southern Kyoto & Overnight Arrival" },
              ]}
            />
            <WizardStepper
              steps={[
                { id: "route", label: "Destinations & Dates" },
                { id: "prefs", label: "Travel Preferences" },
                { id: "review", label: "Review Your Journey" },
              ]}
              activeStepId="prefs"
              completedIds={["route"]}
            />
            <DayPills
              days={[
                { dayNumber: 1, label: "Arrival", dateLabel: "Apr 10" },
                { dayNumber: 2, label: "Shrines", dateLabel: "Apr 11" },
                { dayNumber: 3, label: "Nara", dateLabel: "Apr 12" },
              ]}
              activeDay={activeDay}
              onSelectDay={setActiveDay}
            />
            <EditorialTabs
              ariaLabel="Itinerary preview tabs"
              items={[
                {
                  value: "overview",
                  label: "Overview",
                  content: (
                    <p className="type-body-md text-on-surface-variant">
                      Viewing Day {activeDay} overview summary with accessible roving tab focus.
                    </p>
                  ),
                },
                {
                  value: "photos",
                  label: "Attractions & Photos",
                  icon: "photo_library",
                  content: (
                    <p className="type-body-md text-on-surface-variant">
                      Curated Wikimedia Commons and traveller photograph galleries.
                    </p>
                  ),
                },
                {
                  value: "stay",
                  label: "Travel & Stay",
                  icon: "luggage",
                  content: (
                    <p className="type-body-md text-on-surface-variant">
                      Estimated transport modes and neighborhood lodging guidance.
                    </p>
                  ),
                },
              ]}
            />
            <PaginationControls
              offset={pageOffset}
              limit={10}
              nextOffset={pageOffset < 20 ? pageOffset + 10 : null}
              onPrevious={() => setPageOffset((o) => Math.max(0, o - 10))}
              onNext={() => setPageOffset((o) => o + 10)}
            />
          </div>
        </section>

        {/* 5. Editorial Cards */}
        <section aria-labelledby="sec-cards" className="flex flex-col gap-6">
          <h2 id="sec-cards" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            5. Editorial Cards
          </h2>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <EditorialCard
              title="Kyoto & Nara Autumn"
              meta="6 Days · 2 Travellers"
              description="A calm rail-first itinerary weaving temple gardens, cedar trails, and quiet tea houses."
              badge={<ProvenanceBadge kind="ai-decided" />}
            />
            <DestinationPhotoCard
              title="Fushimi Inari Taisha"
              location="Kyoto, Japan"
              photoCountLabel="3 photographs available"
              media={<AttractionThumbnail photo={DEMO_PHOTOS[1] ?? null} />}
              onOpen={() => {
                setLightboxIndex(1);
                setLightboxOpen(true);
              }}
            />
            <SavedTripCard
              title="Jaipur & Udaipur Heritage"
              createdLabel="Created Dec 14, 2026"
              summaryLine="5 days · Round trip from New Delhi · 2 travellers"
              onOpen={() => editorialToast.info("Opening saved itinerary preview")}
              onDelete={() => setConfirmOpen(true)}
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <ActivityCard
              timeWindow="08:00 – 10:15"
              durationMinutes={135}
              title="Visit Fushimi Inari Taisha"
              location="Fushimi Inari Taisha, Kyoto"
              description="Explore the lower mountain torii trails at dawn before midday crowds."
              activityType="sightseeing"
              mandatory
              timingNote="+0d · Local EST"
              thumbnail={
                <AttractionThumbnail
                  photo={DEMO_PHOTOS[1] ?? null}
                  onClick={() => {
                    setLightboxIndex(1);
                    setLightboxOpen(true);
                  }}
                />
              }
            />
            <ActivityCard
              timeWindow="12:30 – 13:30"
              durationMinutes={60}
              title="Midday Matcha & Soba Break"
              location="Uji Rail Corridor, Kyoto"
              description="Non-sightseeing activities use editorial icons cleanly without unrelated stock photos."
              activityType="meal"
              mandatory={false}
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <WarningCard
              title="Meal window advisory"
              message="Day 2 covers the midday meal window without a scheduled break."
            />
            <EmptyStateCard
              title="No manual photos yet"
              description="Upload up to 8 still JPEG, PNG, or WebP photographs to personalize this attraction."
              action={
                <SecondaryButton onClick={() => setModalOpen(true)}>
                  Add Photo
                </SecondaryButton>
              }
            />
          </div>
        </section>

        {/* 6. Photograph Components */}
        <section aria-labelledby="sec-photos" className="flex flex-col gap-6">
          <h2 id="sec-photos" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            6. Photograph Components
          </h2>

          <ResponsiveThumbnailGrid
            photos={DEMO_PHOTOS}
            onSelectPhoto={(index) => {
              setLightboxIndex(index);
              setLightboxOpen(true);
            }}
          />

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-4 flex flex-col gap-2">
              <p className="type-label-md text-on-surface-variant">Image Skeleton</p>
              <ImageSkeleton />
            </div>
            <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-4 flex flex-col gap-2">
              <p className="type-label-md text-on-surface-variant">Missing Recovery &amp; Count</p>
              <div className="relative">
                <ResponsiveThumbnailGrid
                  photos={[]}
                  emptyLabel="No Wikimedia match found"
                  onRetrySearch={() =>
                    editorialToast.info("Retry Photo Search keeps itinerary intact")
                  }
                  onAddManualPhoto={() => setModalOpen(true)}
                />
                <PhotoCountOverlay count={0} className="absolute top-2.5 right-2.5" />
              </div>
            </div>
            <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-4 flex flex-col gap-2">
              <p className="type-label-md text-on-surface-variant">Graceful Load Error &amp; Attribution</p>
              <AttractionThumbnail photo={BROKEN_PHOTO} />
              <PhotoAttribution photo={DEMO_PHOTOS[0]!} />
            </div>
          </div>
        </section>

        {/* 7. Gallery Lightbox */}
        <section aria-labelledby="sec-lightbox" className="flex flex-col gap-4">
          <h2 id="sec-lightbox" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            7. Gallery Lightbox
          </h2>
          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="type-title-md text-on-surface">
                Accessible Gallery Lightbox Primitive
              </p>
              <p className="type-body-md text-on-surface-variant">
                Supports ArrowLeft/ArrowRight navigation, Escape dismissal, swipe gestures, and full attribution.
              </p>
            </div>
            <PrimaryButton
              onClick={() => {
                setLightboxIndex(0);
                setLightboxOpen(true);
              }}
            >
              Open Gallery Lightbox
            </PrimaryButton>
          </div>
        </section>

        {/* 8. Dialogs & Feedback */}
        <section aria-labelledby="sec-feedback" className="flex flex-col gap-6">
          <h2 id="sec-feedback" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            8. Dialogs &amp; Feedback
          </h2>

          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-wrap items-center gap-3">
            <PrimaryButton onClick={() => setModalOpen(true)}>
              Open Standard Modal
            </PrimaryButton>
            <DestructiveButton onClick={() => setConfirmOpen(true)}>
              Open Delete AlertDialog
            </DestructiveButton>
            <SecondaryButton
              onClick={() =>
                editorialToast.success(
                  "Itinerary saved",
                  "Added to My Trips on your local PostgreSQL store.",
                )
              }
            >
              Trigger Toast
            </SecondaryButton>
            <EditorialTooltip label="Estimated local travel times">
              <SecondaryButton>Hover or Focus for Tooltip</SecondaryButton>
            </EditorialTooltip>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <InlineAlert
              tone="info"
              title="Draft saved without automatic photos"
              message="Retry photo lookup anytime without regenerating your itinerary."
            />
            <IndeterminateLoader
              label="Crafting your itinerary"
              detail="Validating routes and destination timing—no synthetic progress percentages."
            />
            <ErrorState
              title="Photo lookup temporarily unavailable"
              message="Wikimedia Commons did not respond within the timeout budget."
              requestId="6c99a1bcaf704516955cb7d3ef6a5969"
            />
            <EmptyState
              title="No saved trips yet"
              description="Create your first journey to collect routes and destination photography."
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <SkeletonCard />
            <SkeletonCard />
          </div>
        </section>

        {/* 9. Cinematic Motion Demonstrations */}
        <section aria-labelledby="sec-motion" className="flex flex-col gap-6">
          <h2 id="sec-motion" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            9. Cinematic Motion Demonstrations
          </h2>
          <MotionLabSection
            photos={DEMO_PHOTOS}
            onOpenDialogDemo={() => setModalOpen(true)}
            onOpenLightboxDemo={() => {
              setLightboxIndex(0);
              setLightboxOpen(true);
            }}
          />
        </section>

        {/* 10. Accessibility & Reduced Motion */}
        <section aria-labelledby="sec-a11y" className="flex flex-col gap-6">
          <h2 id="sec-a11y" className="type-headline-lg text-on-surface border-b border-outline-variant pb-3">
            10. Accessibility &amp; Reduced-Motion Standards
          </h2>
          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-6 flex flex-wrap items-center justify-between gap-4">
            <div className="max-w-xl">
              <p className="type-title-md text-on-surface">
                Keyboard Navigation &amp; Motion Restraint
              </p>
              <p className="type-body-md text-on-surface-variant mt-1">
                All interactive controls maintain ≥44×44px effective hit targets, visible focus rings,
                instant keyboard shortcuts, and opacity-only fallbacks when{" "}
                <code>prefers-reduced-motion: reduce</code> is enabled.
              </p>
            </div>
            <MotionPreferenceStatus />
          </div>
        </section>
      </main>

      <NavigationDrawer open={drawerOpen} onOpenChange={setDrawerOpen}>
        <nav aria-label="Laboratory sections" className="flex flex-col gap-3">
          {[
            ["#sec-type-color", "1. Typography & Colour"],
            ["#sec-buttons-forms", "2. Buttons & Forms"],
            ["#sec-chips-prefs", "3. Chips & Preferences"],
            ["#sec-nav-tabs", "4. Navigation & Tabs"],
            ["#sec-cards", "5. Editorial Cards"],
            ["#sec-photos", "6. Photographs"],
            ["#sec-lightbox", "7. Lightbox"],
            ["#sec-feedback", "8. Dialogs & Feedback"],
            ["#sec-motion", "9. Cinematic Motion"],
            ["#sec-a11y", "10. Accessibility"],
          ].map(([href, label]) => (
            <a
              key={href}
              href={href}
              onClick={() => setDrawerOpen(false)}
              className="type-body-lg text-on-surface py-1.5 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
            >
              {label}
            </a>
          ))}
        </nav>
      </NavigationDrawer>

      <ModalDialog
        open={modalOpen}
        onOpenChange={setModalOpen}
        title="Add your own photo"
        description="JPEG, PNG, or WebP up to 5 MiB (max 8 per gallery)."
        footer={
          <>
            <SecondaryButton onClick={() => setModalOpen(false)}>Cancel</SecondaryButton>
            <PrimaryButton
              onClick={() => {
                setModalOpen(false);
                editorialToast.success("Modal action confirmed");
              }}
            >
              Upload Photo
            </PrimaryButton>
          </>
        }
      >
        <p className="type-body-md text-on-surface-variant">
          Drop a photograph here or browse your device. Focus is trapped inside this dialog and returns to the trigger on Escape.
        </p>
      </ModalDialog>

      <ConfirmationDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="Delete saved itinerary?"
        description="This journey will be permanently removed from My Trips."
        confirmLabel="Delete Itinerary"
        cancelLabel="Keep Itinerary"
        onConfirm={() => editorialToast.warning("Simulated deletion confirmed")}
      />

      <GalleryLightbox
        open={lightboxOpen}
        onOpenChange={setLightboxOpen}
        photos={DEMO_PHOTOS}
        activeIndex={lightboxIndex}
        onIndexChange={setLightboxIndex}
      />
    </div>
  );
}
