---
name: "Smart Itinerary — The Cinematic Travel Journal"
description: "An editorial, warm-ivory and deep-forest-green design system pairing Playfair Display with Inter for a cinematic AI travel planning journal."
---

## Overview

Smart Itinerary is a cinematic, editorial travel planning platform that feels like a luxury travel magazine, a travel documentary, and a personal travel journal combined. Designed around calm, unhurried warmth, the interface pairs generous warm-ivory paper surfaces with deep forest green anchors, warm clay accents, and muted sage highlights.

- **Brand Personality:** Literary, grounded, observant, and quietly intelligent.
- **Target Audience:** Thoughtful travellers planning multi-destination journeys worldwide who value atmosphere, clarity, and authentic discovery over noisy booking aggregators.
- **Design Style:** Editorial Minimalism with tactile paper warmth, thin hairline borders, subtle topographic contour motifs, and authentic destination photography.
- **Do's and Don'ts:**
  - **Do** use generous whitespace, oversized editorial Playfair Display headings, thin `1px` borders, and natural warm-tinted shadows.
  - **Do** preserve user-entered destination order, clear provenance badges (User-provided, Default, Derived, AI-decided), and real Wikimedia/Wikipedia photo attributions.
  - **Don't** use glassmorphism (`backdrop-blur`), neon colors, purple AI gradients, generic SaaS cards, cartoon robots, budget/cost estimates, booking buttons, live weather, interactive route maps, or fabricated AI progress percentages.

## Colors

The palette is anchored on five core brand hues—**Warm Ivory** (`#F7F5EF`), **Deep Forest Green** (`#183E35`), **Muted Sage** (`#B9C7AC`), **Warm Clay** (`#CF9874`), and **Charcoal** (`#202522`)—expanded with tonal surface and semantic roles that meet WCAG AA contrast.

- **Warm Ivory (`#F7F5EF`):** Primary editorial paper canvas.
- **Deep Forest Green (`#183E35`):** Primary brand anchor, primary CTAs, active day indicators, and deep editorial contrast panels.
- **Muted Sage (`#B9C7AC`):** Calm secondary tint for subtle status pills, route accents, and botanical/topographic highlights.
- **Warm Clay (`#CF9874`):** Warm terracotta accent for compass needles, route lines, mandatory-visit markers, and editorial highlights.
- **Charcoal (`#202522`):** Primary ink color for crisp legibility on ivory surfaces.

```yaml
colors:
  warm-ivory: "#F7F5EF"
  deep-forest: "#183E35"
  muted-sage: "#B9C7AC"
  warm-clay: "#CF9874"
  charcoal: "#202522"
  primary: "#183E35"
  on-primary: "#FFFFFF"
  primary-container: "#D9E7CB"
  on-primary-container: "#141E0D"
  secondary: "#CF9874"
  on-secondary: "#202522"
  secondary-container: "#FFEDE4"
  on-secondary-container: "#311300"
  tertiary: "#B9C7AC"
  on-tertiary: "#141E0D"
  tertiary-container: "#E7F5D9"
  on-tertiary-container: "#141E0D"
  surface: "#F7F5EF"
  surface-container-lowest: "#FEFCF6"
  surface-container-low: "#F3F1EB"
  surface-container: "#EAE7DF"
  surface-container-high: "#E4E2DD"
  on-surface: "#202522"
  on-surface-variant: "#474743"
  outline: "#787772"
  outline-variant: "#C8C6C1"
  error: "#93000A"
  on-error: "#FFFFFF"
  error-container: "#FFDAD6"
  on-error-container: "#410002"
  warning: "#904D09"
  on-warning: "#FFFFFF"
  warning-container: "#FFDCC4"
  on-warning-container: "#2F1400"
  success: "#183E35"
  on-success: "#FFFFFF"
  success-container: "#D9E7CB"
  on-success-container: "#141E0D"
  info: "#1D4D5A"
  on-info: "#FFFFFF"
  info-container: "#DBF5FF"
  on-info-container: "#001F27"
```

## Typography

A classic editorial pairing: **Playfair Display** brings literary authority and expressive scale to hero titles, destination names, and section headers, while **Inter** provides crisp, neutral legibility for navigation, forms, timelines, and metadata.

```yaml
typography:
  display-xl:
    fontFamily: "Playfair Display"
    fontSize: 64px
    fontWeight: 600
    lineHeight: 70px
    letterSpacing: -1px
  display-xl-mobile:
    fontFamily: "Playfair Display"
    fontSize: 32px
    fontWeight: 600
    lineHeight: 38px
    letterSpacing: -0.5px
  display-lg:
    fontFamily: "Playfair Display"
    fontSize: 48px
    fontWeight: 600
    lineHeight: 54px
    letterSpacing: -0.75px
  display-lg-mobile:
    fontFamily: "Playfair Display"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Playfair Display"
    fontSize: 36px
    fontWeight: 600
    lineHeight: 44px
    letterSpacing: -0.5px
  headline-lg-mobile:
    fontFamily: "Playfair Display"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 30px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Playfair Display"
    fontSize: 28px
    fontWeight: 500
    lineHeight: 36px
    letterSpacing: -0.25px
  headline-sm:
    fontFamily: "Playfair Display"
    fontSize: 22px
    fontWeight: 500
    lineHeight: 28px
    letterSpacing: 0px
  title-lg:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 26px
    letterSpacing: -0.1px
  title-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 26px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0.1px
  label-lg:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.3px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.5px
```

## Layout & Spacing

Desktop (`1440px`) and laptop (`1280px`) layouts use a **Fixed-Max-Width Grid** (`max-w-7xl` / `1280px`) with generous outer margins and asymmetric editorial splits (50/50 split-screen planner, 280px sticky day navigator + fluid timeline). Tablet (`768px`) collapses sidebars into horizontal scrollers, and Mobile (`390px`) uses a single-column **Fluid Grid** with `16px`–`24px` page margins.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 64px
  page-margin: 32px
```

## Elevation & Depth

Hierarchy is established primarily through **tonal paper layering** (`surface` `#F7F5EF` -> `surface-container-lowest` `#FEFCF6` -> `surface-container-low` `#F3F1EB`) and crisp `1px` `outline-variant` borders. Elevated cards, modals, and floating controls use soft, warm-tinted ambient shadows (`0 12px 32px -8px rgba(32, 37, 34, 0.08)`). Backdrop blurs and glassmorphism are intentionally avoided.

## Shapes

Tasteful, editorial corner radii soften interactive surfaces without feeling bubbly: `8px` for inputs and chips, `12px`–`16px` for editorial cards and photography frames, `24px` for large split-screen panels and modals, and `9999px` for pill buttons and destination tags.

```yaml
rounded:
  sm: 4px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Motion is unhurried, organic, and atmospheric—evoking the turn of a journal page or the slow pan of a documentary camera. Functional inputs stay crisp and immediate (`150ms`), while editorial reveals and destination crossfades decelerate smoothly. All animations respect `prefers-reduced-motion` and animate only `transform` and `opacity`.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 320ms
    delay: 0ms
    timingFunction: cubic-bezier(0.22, 1, 0.36, 1)
  cinematic-reveal:
    duration: 700ms
    delay: 0ms
    timingFunction: cubic-bezier(0.16, 1, 0.3, 1)
  ken-burns:
    duration: 18000ms
    delay: 0ms
    timingFunction: ease-in-out
```

## Voice & Content Strategy

- **Tone of Voice:** Warm, literary, observant, and reassuring. Sounds like a seasoned travel editor, never like a chatbot or booking engine.
- **Capitalisation:** Sentence case for editorial headlines, form labels, and descriptions. Concise action-verb phrases for buttons (`Plan Your Journey`, `Create My Itinerary`, `Retry Photo Search`, `Open Itinerary`).
- **Terminology:** Always use **Journey**, **Itinerary**, **Destinations**, **Travellers**, and **Attractions**. Never use "Booking", "Deals", "Checkout", "Budget", or "Profile".
- **Empty, Loading & Error States:** Honest and calm. Never display fabricated AI percentages, countdowns, or fake progress bars. Always distinguish user-provided values, defaults, derived dates, and AI decisions.
- **Numbers & Dates:** Use `tabular-nums` for traveller counts, day numbers, image counts, and estimated activity times (`09:00 – 11:30`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Modal** → `@components/modal.html` — `modal-standard`, `modal-alert`, `modal-drawer`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
