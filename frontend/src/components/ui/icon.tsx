import type { HTMLAttributes } from "react";

export interface MaterialIconProps extends HTMLAttributes<HTMLSpanElement> {
  /** Material Symbols Outlined ligature name (e.g. "explore", "close", "location_on"). */
  name: string;
}

export function MaterialIcon({ name, className = "", ...props }: MaterialIconProps) {
  return (
    <span
      aria-hidden="true"
      className={`material-symbols-outlined select-none ${className}`.trim()}
      {...props}
    >
      {name}
    </span>
  );
}
