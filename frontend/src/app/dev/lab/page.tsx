import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ComponentMotionLab } from "@/components/lab/component-motion-lab";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Component & Motion Laboratory — Smart Itinerary",
  robots: { index: false, follow: false },
};

export default function DevelopmentLabPage() {
  const isDevLabAllowed =
    process.env.NODE_ENV !== "production" ||
    process.env.SMART_ITINERARY_DEV_LAB === "1";

  if (!isDevLabAllowed) {
    notFound();
  }

  return <ComponentMotionLab />;
}
