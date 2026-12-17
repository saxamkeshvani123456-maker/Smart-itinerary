import { useId, type InputHTMLAttributes } from "react";
import { cn } from "@/lib/cn";
import { MaterialIcon } from "./icon";

export interface TextFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: string;
  hint?: string;
  error?: string;
  leadingIcon?: string;
  showCharCount?: boolean;
  id?: string;
}

export function TextField({
  label,
  hint,
  error,
  leadingIcon,
  showCharCount = false,
  id: providedId,
  className = "",
  value,
  defaultValue,
  maxLength,
  ...inputProps
}: TextFieldProps) {
  const generatedId = useId();
  const inputId = providedId ?? generatedId;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const errorId = error ? `${inputId}-error` : undefined;
  const countId = showCharCount && maxLength ? `${inputId}-count` : undefined;
  const describedBy =
    [errorId, hintId, countId].filter(Boolean).join(" ") || undefined;

  const currentLen =
    typeof value === "string"
      ? value.length
      : typeof defaultValue === "string"
        ? defaultValue.length
        : 0;

  return (
    <div className={cn("flex flex-col gap-1.5 w-full", className)}>
      <div className="flex items-baseline justify-between gap-2">
        <label
          htmlFor={inputId}
          className="font-label text-label-lg text-on-surface"
        >
          {label}
        </label>
        {showCharCount && maxLength ? (
          <span
            id={countId}
            aria-live="polite"
            className="type-body-sm text-on-surface-variant tabular-nums"
          >
            {currentLen}/{maxLength}
          </span>
        ) : null}
      </div>
      <div className="relative flex items-center">
        {leadingIcon ? (
          <MaterialIcon
            name={leadingIcon}
            className="text-on-surface-variant text-title-lg absolute left-3.5 pointer-events-none"
          />
        ) : null}
        <input
          id={inputId}
          value={value}
          defaultValue={defaultValue}
          maxLength={maxLength}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={cn(
            "w-full py-3 rounded bg-surface-container-lowest border text-body-lg md:text-body-md text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-1 transition-colors duration-state-change ease-state-change disabled:bg-surface-container-low disabled:opacity-60",
            leadingIcon ? "pl-11 pr-4" : "px-4",
            error
              ? "border-error focus:border-error focus:ring-error"
              : "border-outline-variant focus:border-primary focus:ring-primary",
          )}
          {...inputProps}
        />
      </div>
      {error ? (
        <span id={errorId} role="alert" className="text-body-sm text-error">
          {error}
        </span>
      ) : null}
      {hint ? (
        <span id={hintId} className="text-body-sm text-on-surface-variant">
          {hint}
        </span>
      ) : null}
    </div>
  );
}
