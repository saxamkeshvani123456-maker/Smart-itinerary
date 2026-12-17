import type { ReactNode } from "react";
import { SiteHeader } from "@/components/layout/site-header";
import { SiteFooter } from "@/components/layout/site-footer";
import { PlannerProvider } from "@/components/planner/planner-state";

export default function PlanLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-surface text-on-surface">
      <SiteHeader variant="editorial" activeRoute="plan" />
      <PlannerProvider>{children}</PlannerProvider>
      <SiteFooter showPhotoCredits />
    </div>
  );
}
