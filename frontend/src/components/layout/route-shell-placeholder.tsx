import Link from "next/link";
import { MaterialIcon } from "@/components/ui/icon";
import { SiteFooter } from "./site-footer";
import { SiteHeader, type NavRouteKey } from "./site-header";

export function RouteShellPlaceholder({
  activeRoute,
  phaseBadge,
  title,
  description,
  primaryHref = "/",
  primaryLabel = "Return to Home",
}: {
  activeRoute: NavRouteKey;
  phaseBadge: string;
  title: string;
  description: string;
  primaryHref?: string;
  primaryLabel?: string;
}) {
  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface">
      <SiteHeader activeRoute={activeRoute} variant="editorial" />
      <main className="flex-1 max-w-4xl w-full mx-auto px-6 md:px-10 py-16 flex items-center justify-center">
        <section className="w-full rounded-xl bg-surface-container-lowest border border-outline-variant p-8 md:p-12 shadow-[var(--shadow-editorial)]">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container font-label text-label-md mb-4">
            <MaterialIcon name="architecture" className="text-body-md" />
            <span>{phaseBadge}</span>
          </span>
          <h1 className="font-headline text-display-lg text-on-surface text-balance">
            {title}
          </h1>
          <p className="font-body text-body-lg text-on-surface-variant mt-4 max-w-2xl text-pretty">
            {description}
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link
              href={primaryHref}
              className="inline-flex items-center gap-2 px-6 py-3 min-h-11 rounded-full bg-primary text-on-primary font-label text-label-lg hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
            >
              <span>{primaryLabel}</span>
              <MaterialIcon name="arrow_forward" className="text-title-md" />
            </Link>
            <Link
              href="/"
              className="inline-flex items-center px-5 py-3 min-h-11 rounded-full border border-outline-variant bg-surface text-on-surface font-label text-label-lg hover:bg-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              Back to Home
            </Link>
          </div>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}
