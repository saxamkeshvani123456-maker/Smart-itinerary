import type { ReactNode } from "react";
import { ACTIVITY_FALLBACK_ICONS } from "@/lib/api/guards";
import type { ActivityType } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { DestructiveButton, PrimaryButton } from "./button";
import { ProvenanceBadge } from "./chips";
import { MaterialIcon } from "./icon";

export function Card({
  children,
  className = "",
  as: Tag = "article",
}: {
  children: ReactNode;
  className?: string;
  as?: "article" | "div" | "section";
}) {
  return (
    <Tag
      className={cn(
        "bg-surface-container-lowest border border-outline-variant rounded-lg overflow-hidden shadow-[var(--shadow-editorial)] flex flex-col",
        className,
      )}
    >
      {children}
    </Tag>
  );
}

export function CardHeader({
  title,
  subtitle,
  action,
  className = "",
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("p-5 pb-3 flex items-start justify-between gap-3", className)}>
      <div className="min-w-0">
        {title}
        {subtitle ? <div className="mt-1">{subtitle}</div> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </header>
  );
}

export function CardMedia({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={cn("px-5", className)}>{children}</div>;
}

export function CardBody({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={cn("p-5 pt-3 flex-1", className)}>{children}</div>;
}

export function CardFooter({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <footer
      className={cn(
        "px-5 py-3.5 border-t border-outline-variant flex items-center justify-between gap-3",
        className,
      )}
    >
      {children}
    </footer>
  );
}

export function EditorialCard({
  title,
  meta,
  description,
  media,
  badge,
  className = "",
}: {
  title: string;
  meta?: string;
  description: string;
  media?: ReactNode;
  badge?: ReactNode;
  className?: string;
}) {
  return (
    <Card className={className}>
      <CardHeader
        title={<h3 className="type-headline-sm text-on-surface">{title}</h3>}
        subtitle={
          meta ? (
            <p className="type-body-sm text-on-surface-variant tabular-nums">{meta}</p>
          ) : undefined
        }
        action={badge}
      />
      {media ? <CardMedia>{media}</CardMedia> : null}
      <CardBody>
        <p className="type-body-md text-on-surface-variant">{description}</p>
      </CardBody>
    </Card>
  );
}

export function DestinationPhotoCard({
  title,
  location,
  photoCountLabel,
  media,
  onOpen,
  className = "",
}: {
  title: string;
  location: string;
  photoCountLabel: string;
  media: ReactNode;
  onOpen?: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "text-left bg-surface-container-lowest border border-outline-variant rounded-lg p-5 flex flex-col gap-3 editorial-hover-lift hover:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary cursor-pointer",
        className,
      )}
    >
      <div>
        <h3 className="type-title-lg text-on-surface">{title}</h3>
        <p className="type-body-sm text-on-surface-variant">{location}</p>
      </div>
      <div className="w-full">{media}</div>
      <p className="type-body-md text-on-surface-variant tabular-nums">
        {photoCountLabel}
      </p>
    </button>
  );
}

export function SelectablePreferenceCard({
  title,
  subtitle = "Accommodation preference",
  description,
  selected,
  onSelect,
  className = "",
}: {
  title: string;
  subtitle?: string;
  description: string;
  selected: boolean;
  onSelect: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={cn(
        "text-left rounded-lg p-5 flex flex-col gap-2 border transition-colors duration-state-change ease-state-change active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary cursor-pointer",
        selected
          ? "bg-primary-container/60 border-primary"
          : "bg-surface-container-lowest border-outline-variant hover:border-primary",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-2 w-full">
        <div>
          <h3 className="type-title-lg text-on-surface">{title}</h3>
          <p className="type-body-sm text-on-surface-variant">{subtitle}</p>
        </div>
        <span
          aria-hidden="true"
          className={cn(
            "w-6 h-6 rounded-full border flex items-center justify-center shrink-0",
            selected
              ? "bg-primary border-primary text-on-primary"
              : "border-outline-variant bg-surface",
          )}
        >
          {selected ? <MaterialIcon name="check" className="text-body-sm" /> : null}
        </span>
      </div>
      <p className="type-body-md text-on-surface-variant">{description}</p>
    </button>
  );
}

export function SavedTripCard({
  title,
  createdLabel,
  summaryLine,
  media,
  onOpen,
  onDelete,
  className = "",
}: {
  title: string;
  createdLabel: string;
  summaryLine: string;
  media?: ReactNode;
  onOpen?: () => void;
  onDelete?: () => void;
  className?: string;
}) {
  return (
    <Card className={cn("justify-between", className)}>
      <div>
        <CardHeader
          title={<h3 className="type-headline-sm text-on-surface">{title}</h3>}
          subtitle={
            <p className="type-body-sm text-on-surface-variant tabular-nums">
              {createdLabel}
            </p>
          }
        />
        {media ? <CardMedia>{media}</CardMedia> : null}
        <CardBody>
          <p className="type-body-md text-on-surface-variant tabular-nums">
            {summaryLine}
          </p>
        </CardBody>
      </div>
      <CardFooter>
        <PrimaryButton onClick={onOpen} className="px-4 py-2 min-h-10 text-label-md">
          Open Itinerary
        </PrimaryButton>
        <DestructiveButton
          onClick={onDelete}
          className="px-3.5 py-2 min-h-10 bg-transparent text-error hover:bg-error-container text-label-md"
        >
          Delete
        </DestructiveButton>
      </CardFooter>
    </Card>
  );
}

export function ActivityCard({
  timeWindow,
  durationMinutes,
  title,
  location,
  description,
  activityType,
  mandatory,
  timingNote,
  thumbnail,
  activityIcon,
  className = "",
}: {
  timeWindow: string;
  durationMinutes: number;
  title: string;
  location: string;
  description: string;
  activityType: string;
  mandatory: boolean;
  timingNote?: string | null;
  thumbnail?: ReactNode;
  activityIcon?: string;
  className?: string;
}) {
  const resolvedIcon =
    activityIcon ??
    ACTIVITY_FALLBACK_ICONS[activityType as ActivityType] ??
    "event";

  return (
    <Card className={cn("p-5 gap-3", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="type-label-lg text-primary tabular-nums">{timeWindow}</span>
          <span className="type-body-sm text-on-surface-variant tabular-nums">
            ({durationMinutes} min)
          </span>
          {timingNote ? (
            <span className="px-2.5 py-0.5 rounded-full bg-info-container text-on-info-container type-label-sm tabular-nums">
              {timingNote}
            </span>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2.5 py-0.5 rounded-full bg-surface-container text-on-surface-variant type-label-sm">
            {activityType}
          </span>
          <ProvenanceBadge
            kind={mandatory ? "requested-attraction" : "optional-discovery"}
          />
        </div>
      </div>

      <div className="flex flex-col sm:flex-row gap-4 items-start">
        <div className="flex-1 min-w-0">
          <h3 className="type-title-lg text-on-surface flex items-center gap-2">
            <MaterialIcon
              name={resolvedIcon}
              className="text-title-md text-primary shrink-0"
            />
            <span>{title}</span>
          </h3>
          <p className="type-body-sm text-on-surface-variant mt-0.5 flex items-center gap-1">
            <MaterialIcon name="location_on" className="text-body-md shrink-0" />
            <span>{location}</span>
          </p>
          <p className="type-body-md text-on-surface-variant mt-2">{description}</p>
        </div>
        {thumbnail ? (
          <div className="w-full sm:w-32 shrink-0">{thumbnail}</div>
        ) : (
          <div
            aria-hidden="true"
            className="hidden sm:flex w-16 h-16 shrink-0 rounded-lg bg-surface-container-low border border-outline-variant items-center justify-center text-primary"
          >
            <MaterialIcon name={resolvedIcon} className="text-headline-sm" />
          </div>
        )}
      </div>
    </Card>
  );
}

export function WarningCard({
  title,
  message,
  action,
  className = "",
}: {
  title: string;
  message: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      role="status"
      className={cn(
        "rounded-lg bg-warning-container text-on-warning-container border border-warning/40 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4",
        className,
      )}
    >
      <div className="flex items-start gap-3">
        <MaterialIcon name="warning" className="text-title-lg shrink-0 mt-0.5" />
        <div>
          <h3 className="type-title-md">{title}</h3>
          <p className="type-body-md mt-1">{message}</p>
        </div>
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

export function EmptyStateCard({
  icon = "explore",
  title,
  description,
  action,
  className = "",
}: {
  icon?: string;
  title: string;
  description: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("p-8 items-center text-center gap-3", className)}>
      <span className="inline-flex items-center justify-center w-12 h-12 rounded-full bg-surface-container text-primary border border-outline-variant">
        <MaterialIcon name={icon} className="text-headline-sm" />
      </span>
      <h3 className="type-headline-sm text-on-surface">{title}</h3>
      <p className="type-body-md text-on-surface-variant max-w-md">{description}</p>
      {action ? <div className="mt-2">{action}</div> : null}
    </Card>
  );
}
