"use client";

import {
  useId,
  type InputHTMLAttributes,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { cn } from "@/lib/cn";
import { MaterialIcon } from "./icon";

export interface TextAreaFieldProps
  extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "id"> {
  label: string;
  hint?: string;
  error?: string;
  showCharCount?: boolean;
  id?: string;
}

export function TextAreaField({
  label,
  hint,
  error,
  showCharCount = true,
  id: providedId,
  className = "",
  value,
  defaultValue,
  maxLength = 4000,
  rows = 4,
  ...props
}: TextAreaFieldProps) {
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
      <textarea
        id={inputId}
        rows={rows}
        value={value}
        defaultValue={defaultValue}
        maxLength={maxLength}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "w-full px-4 py-3 rounded bg-surface-container-lowest border text-body-lg md:text-body-md text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-1 transition-colors duration-state-change ease-state-change resize-y",
          error
            ? "border-error focus:border-error focus:ring-error"
            : "border-outline-variant focus:border-primary focus:ring-primary",
        )}
        {...props}
      />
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

export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectFieldProps
  extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "id"> {
  label: string;
  options: readonly SelectOption[];
  hint?: string;
  error?: string;
  id?: string;
}

export function SelectField({
  label,
  options,
  hint,
  error,
  id: providedId,
  className = "",
  ...props
}: SelectFieldProps) {
  const generatedId = useId();
  const selectId = providedId ?? generatedId;
  const hintId = hint ? `${selectId}-hint` : undefined;
  const errorId = error ? `${selectId}-error` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={cn("flex flex-col gap-1.5 w-full", className)}>
      <label
        htmlFor={selectId}
        className="font-label text-label-lg text-on-surface"
      >
        {label}
      </label>
      <div className="relative flex items-center">
        <select
          id={selectId}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={cn(
            "w-full appearance-none pl-4 pr-10 py-3 rounded bg-surface-container-lowest border text-body-lg md:text-body-md text-on-surface focus:outline-none focus:ring-1 transition-colors duration-state-change ease-state-change",
            error
              ? "border-error focus:border-error focus:ring-error"
              : "border-outline-variant focus:border-primary focus:ring-primary",
          )}
          {...props}
        >
          {options.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <MaterialIcon
          name="expand_more"
          className="text-on-surface-variant text-title-lg absolute right-3 pointer-events-none"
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

export interface DateFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "type"> {
  label: string;
  hint?: string;
  error?: string;
  id?: string;
}

export function DateField({
  label,
  hint,
  error,
  id: providedId,
  className = "",
  ...props
}: DateFieldProps) {
  const generatedId = useId();
  const dateId = providedId ?? generatedId;
  const hintId = hint ? `${dateId}-hint` : undefined;
  const errorId = error ? `${dateId}-error` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={cn("flex flex-col gap-1.5 w-full", className)}>
      <label
        htmlFor={dateId}
        className="font-label text-label-lg text-on-surface"
      >
        {label}
      </label>
      <input
        id={dateId}
        type="date"
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "w-full px-4 py-3 rounded bg-surface-container-lowest border text-body-lg md:text-body-md text-on-surface tabular-nums focus:outline-none focus:ring-1 transition-colors duration-state-change ease-state-change",
          error
            ? "border-error focus:border-error focus:ring-error"
            : "border-outline-variant focus:border-primary focus:ring-primary",
        )}
        {...props}
      />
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

export interface NumericStepperProps {
  label: string;
  editable?: boolean;
  value: number;
  onChange: (next: number) => void;
  min?: number;
  max?: number;
  unitLabel?: string;
  hint?: string;
  error?: string;
  id?: string;
  className?: string;
}

export function NumericStepper({
  label,
  editable = false,
  value,
  onChange,
  min = 1,
  max = 100,
  unitLabel,
  hint,
  error,
  id: providedId,
  className = "",
}: NumericStepperProps) {
  const generatedId = useId();
  const groupId = providedId ?? generatedId;
  const hintId = hint ? `${groupId}-hint` : undefined;
  const errorId = error ? `${groupId}-error` : undefined;

  const decrement = () => {
    if (value > min) onChange(value - 1);
  };
  const increment = () => {
    if (value < max) onChange(Math.max(min, value + 1));
  };

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <span id={`${groupId}-label`} className="font-label text-label-lg text-on-surface">
        {label}
      </span>
      <div
        role="group"
        aria-labelledby={`${groupId}-label`}
        aria-describedby={[errorId, hintId].filter(Boolean).join(" ") || undefined}
        onKeyDown={(e) => {
          if (e.key === "ArrowUp" || e.key === "ArrowRight") {
            e.preventDefault();
            increment();
          } else if (e.key === "ArrowDown" || e.key === "ArrowLeft") {
            e.preventDefault();
            decrement();
          }
        }}
        className="inline-flex items-center justify-between gap-3 px-2 py-1.5 rounded bg-surface-container-lowest border border-outline-variant w-full sm:w-auto sm:min-w-56"
      >
        <button
          type="button"
          onClick={decrement}
          disabled={value <= min}
          aria-label={`Decrease ${label}`}
          className="inline-flex items-center justify-center w-11 h-11 rounded-full border border-outline-variant bg-surface-container-low text-on-surface hover:bg-surface-container active:scale-[0.96] transition-transform duration-state-change ease-state-change disabled:opacity-40 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <MaterialIcon name="remove" className="text-title-md" />
        </button>

        <div className="flex items-baseline gap-1.5 px-2">
          {editable ? <input
            id={groupId}
            type="number"
            inputMode="numeric"
            step={1}
            min={min}
            max={max}
            value={value || ""}
            aria-labelledby={`${groupId}-label`}
            aria-describedby={[errorId, hintId].filter(Boolean).join(" ") || undefined}
            aria-invalid={Boolean(error)}
            onChange={(event) => {
              const raw = event.target.value;
              if (!raw && !event.target.validity.badInput) onChange(0);
              else if (/^\d+$/.test(raw)) onChange(Number(raw));
            }}
            className="w-18 min-h-11 rounded bg-surface-container-low text-center text-on-surface tabular-nums focus-visible:ring-2 focus-visible:ring-primary"
          /> : <span
            data-testid={`${groupId}-value`}
            className="type-title-lg text-on-surface tabular-nums"
          >
            {value}
          </span>}
          {unitLabel ? (
            <span className="type-body-sm text-on-surface-variant">{unitLabel}</span>
          ) : null}
        </div>

        <button
          type="button"
          onClick={increment}
          disabled={value >= max}
          aria-label={`Increase ${label}`}
          className="inline-flex items-center justify-center w-11 h-11 rounded-full border border-outline-variant bg-surface-container-low text-on-surface hover:bg-surface-container active:scale-[0.96] transition-transform duration-state-change ease-state-change disabled:opacity-40 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <MaterialIcon name="add" className="text-title-md" />
        </button>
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

export interface CheckboxFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "id"> {
  label: string;
  description?: string;
  id?: string;
}

export function CheckboxField({
  label,
  description,
  id: providedId,
  className = "",
  ...props
}: CheckboxFieldProps) {
  const generatedId = useId();
  const boxId = providedId ?? generatedId;

  return (
    <label
      htmlFor={boxId}
      className={cn(
        "flex items-start gap-3 p-3 rounded bg-surface-container-lowest border border-outline-variant cursor-pointer hover:bg-surface-container-low transition-colors duration-state-change ease-state-change",
        className,
      )}
    >
      <input
        id={boxId}
        type="checkbox"
        className="mt-0.5 w-5 h-5 accent-primary rounded-sm cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        {...props}
      />
      <span className="flex flex-col">
        <span className="type-label-lg text-on-surface">{label}</span>
        {description ? (
          <span className="type-body-sm text-on-surface-variant">{description}</span>
        ) : null}
      </span>
    </label>
  );
}

export interface RadioOption {
  value: string;
  label: string;
  description?: string;
}

export interface RadioGroupProps {
  name: string;
  legend: string;
  options: readonly RadioOption[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
}

export function RadioGroup({
  name,
  legend,
  options,
  value,
  onChange,
  className = "",
}: RadioGroupProps) {
  return (
    <fieldset className={cn("flex flex-col gap-2.5", className)}>
      <legend className="font-label text-label-lg text-on-surface mb-1">
        {legend}
      </legend>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3" role="radiogroup">
        {options.map((opt) => {
          const checked = value === opt.value;
          return (
            <label
              key={opt.value}
              className={cn(
                "flex items-start gap-3 p-3.5 rounded border cursor-pointer transition-colors duration-state-change ease-state-change",
                checked
                  ? "bg-primary-container/60 border-primary"
                  : "bg-surface-container-lowest border-outline-variant hover:bg-surface-container-low",
              )}
            >
              <input
                type="radio"
                name={name}
                value={opt.value}
                checked={checked}
                onChange={() => onChange(opt.value)}
                className="mt-1 w-4 h-4 accent-primary cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              />
              <span className="flex flex-col">
                <span className="type-label-lg text-on-surface">{opt.label}</span>
                {opt.description ? (
                  <span className="type-body-sm text-on-surface-variant">
                    {opt.description}
                  </span>
                ) : null}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
