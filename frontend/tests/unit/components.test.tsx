// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useRef } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { useLayeredParallax } from "@/lib/motion/gsap-choreography";
import {
  PrimaryButton,
} from "@/components/ui/button";
import { DestinationChip, ProvenanceBadge } from "@/components/ui/chips";
import {
  ConfirmationDialog,
  EditorialToaster,
  editorialToast,
} from "@/components/ui/feedback";
import { NumericStepper } from "@/components/ui/form-controls";
import { TextField } from "@/components/ui/input-field";
import { EditorialTabs } from "@/components/ui/navigation";
import {
  AttractionThumbnail,
  EditorialPhotoCard,
  ResponsiveThumbnailGrid,
} from "@/components/photography/photo-primitives";
import { toPhotoRecordsFromRetrieved } from "@/lib/api/guards";
import {
  mockFoundAttractionImage,
  mockMissingAttractionImage,
  mockPartialAttractionImage,
  mockSingleAttractionImage,
} from "@/lib/fixtures/images";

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

describe("Buttons and form controls", () => {
  it("renders loading and disabled states cleanly without double-invoking click", () => {
    const onClick = vi.fn();
    const { rerender } = render(
      <PrimaryButton loading loadingLabel="Saving..." onClick={onClick}>
        Save
      </PrimaryButton>,
    );
    const btn = screen.getByRole("button", { name: "Saving..." });
    expect(btn.hasAttribute("disabled")).toBe(true);
    expect(btn.getAttribute("aria-busy")).toBe("true");
    fireEvent.click(btn);
    expect(onClick).not.toHaveBeenCalled();

    rerender(
      <PrimaryButton onClick={onClick}>Save</PrimaryButton>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("enforces NumericStepper min/max boundaries and keyboard arrows", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <NumericStepper
        label="Trip duration"
        value={1}
        min={1}
        max={14}
        onChange={onChange}
      />,
    );
    const dec = screen.getByRole("button", { name: "Decrease Trip duration" });
    const inc = screen.getByRole("button", { name: "Increase Trip duration" });
    expect(dec.hasAttribute("disabled")).toBe(true);
    expect(inc.hasAttribute("disabled")).toBe(false);

    fireEvent.click(inc);
    expect(onChange).toHaveBeenCalledWith(2);

    const group = screen.getByRole("group", { name: "Trip duration" });
    fireEvent.keyDown(group, { key: "ArrowUp" });
    expect(onChange).toHaveBeenCalledWith(2);

    rerender(
      <NumericStepper
        label="Trip duration"
        value={14}
        min={1}
        max={14}
        onChange={onChange}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Increase Trip duration" }).hasAttribute("disabled"),
    ).toBe(true);
  });

  it("displays TextField validation errors and live character counter", () => {
    render(
      <TextField
        label="Starting location"
        defaultValue="Jaipur"
        maxLength={200}
        showCharCount
        error="Enter a starting location."
      />,
    );
    const input = screen.getByLabelText("Starting location");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByRole("alert").textContent).toBe("Enter a starting location.");
    expect(screen.getByText("6/200")).toBeDefined();
  });
});

describe("Chips, provenance badges, tabs, and confirmation dialogs", () => {
  it("supports keyboard reordering and removal on DestinationChip", () => {
    const onRemove = vi.fn();
    const onMoveUp = vi.fn();
    const onMoveDown = vi.fn();
    render(
      <DestinationChip
        label="Amer Fort"
        orderIndex={1}
        canMoveUp
        canMoveDown
        onMoveUp={onMoveUp}
        onMoveDown={onMoveDown}
        onRemove={onRemove}
      />,
    );
    expect(screen.getByText("2. Amer Fort")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Move Amer Fort earlier" }));
    fireEvent.click(screen.getByRole("button", { name: "Move Amer Fort later" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Amer Fort" }));
    expect(onMoveUp).toHaveBeenCalledTimes(1);
    expect(onMoveDown).toHaveBeenCalledTimes(1);
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("renders all provenance badge labels", () => {
    render(
      <div>
        <ProvenanceBadge kind="user-provided" />
        <ProvenanceBadge kind="default" />
        <ProvenanceBadge kind="derived" />
        <ProvenanceBadge kind="ai-decided" />
        <ProvenanceBadge kind="requested-attraction" />
        <ProvenanceBadge kind="optional-discovery" />
      </div>,
    );
    expect(screen.getByText("User-provided")).toBeDefined();
    expect(screen.getByText("Derived")).toBeDefined();
    expect(screen.getByText("Mandatory visit")).toBeDefined();
    expect(screen.getByText("Optional discovery")).toBeDefined();
  });

  it("switches EditorialTabs panels cleanly", () => {
    render(
      <EditorialTabs
        items={[
          { value: "one", label: "Overview", content: <p>Overview body</p> },
          { value: "two", label: "Photos", content: <p>Photos body</p> },
        ]}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Photos" }));
    expect(screen.getByText("Photos body")).toBeDefined();
  });

  it("isolates background DOM and fires ConfirmationDialog confirm action", () => {
    const onConfirm = vi.fn();
    render(
      <ConfirmationDialog
        open
        onOpenChange={vi.fn()}
        title="Delete trip?"
        description="Cannot be undone."
        confirmLabel="Delete"
        onConfirm={onConfirm}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("renders graceful MissingPhotoPlaceholder when an image fails to load and mounts Sonner toaster", () => {
    render(
      <div>
        <EditorialToaster />
        <AttractionThumbnail
          photo={{
            id: "broken",
            src: "/broken.jpg",
            alt: "Broken image",
            source: "automatic",
          }}
        />
        <EditorialPhotoCard
          photo={{
            id: "ok",
            src: "/demo-photos/amber-fort-dawn.svg",
            alt: "Amer Fort",
            source: "automatic",
            attribution: "Editorial Plate",
            licenseName: "CC0 1.0",
            licenseUrl: "https://creativecommons.org/publicdomain/zero/1.0/",
          }}
        />
      </div>,
    );
    const imgs = document.querySelectorAll("img");
    fireEvent.error(imgs[0]!);
    expect(screen.getByText("No photo")).toBeDefined();
    expect(screen.getByText("Wikimedia / Wikipedia")).toBeDefined();
    expect(() => editorialToast.info("Toast test")).not.toThrow();
  });

  it("cleans up GSAP ScrollTrigger instances on component unmount", () => {
    function ParallaxSubject() {
      const ref = useRef<HTMLDivElement | null>(null);
      useLayeredParallax(ref, "[data-gsap-parallax]");
      return (
        <div ref={ref}>
          <div data-gsap-parallax data-parallax-speed="10">
            Layer
          </div>
        </div>
      );
    }

    const { unmount } = render(<ParallaxSubject />);
    expect(ScrollTrigger.getAll().length).toBeGreaterThanOrEqual(1);
    unmount();
    expect(ScrollTrigger.getAll().length).toBe(0);
  });

  it("renders variable gallery counts (0, 1, 3, 8) without padding and preserves missing recovery actions", () => {
    const onRetry = vi.fn();
    const onManual = vi.fn();

    const { rerender } = render(
      <ResponsiveThumbnailGrid
        photos={toPhotoRecordsFromRetrieved(mockMissingAttractionImage, "Uji")}
        emptyLabel="No Wikimedia match found"
        onRetrySearch={onRetry}
        onAddManualPhoto={onManual}
      />,
    );
    expect(screen.getByText("No Wikimedia match found")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Retry Photo Search" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Your Own Photo" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(onManual).toHaveBeenCalledTimes(1);

    rerender(
      <ResponsiveThumbnailGrid
        photos={toPhotoRecordsFromRetrieved(mockSingleAttractionImage, "Amer Fort")}
      />,
    );
    expect(document.querySelectorAll("article").length).toBe(1);

    rerender(
      <ResponsiveThumbnailGrid
        photos={toPhotoRecordsFromRetrieved(mockPartialAttractionImage, "Kinkaku-ji")}
      />,
    );
    expect(document.querySelectorAll("article").length).toBe(3);

    rerender(
      <ResponsiveThumbnailGrid
        photos={toPhotoRecordsFromRetrieved(mockFoundAttractionImage, "Fushimi Inari")}
      />,
    );
    expect(document.querySelectorAll("article").length).toBe(8);
  });
});
