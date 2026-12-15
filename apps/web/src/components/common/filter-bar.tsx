"use client";

import { Check, ChevronDown, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import { cn } from "@/lib/utils";

type FilterBarProps = {
  children: React.ReactNode;
  /** Right-aligned controls such as reset or export. */
  actions?: React.ReactNode;
  className?: string;
};

export function FilterBar({ children, actions, className }: FilterBarProps) {
  return (
    <div
      role="group"
      aria-label="Filters"
      className={cn(
        "flex flex-col gap-2.5 border-b border-border pb-3 md:flex-row md:items-end md:justify-between",
        className,
      )}
    >
      <div className="grid flex-1 grid-cols-1 gap-2.5 sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]">
        {children}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

const controlClasses = cn(
  "h-9 w-full rounded-md border border-input bg-background px-3 text-sm transition-interaction",
  "outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/55",
  "disabled:cursor-not-allowed disabled:opacity-60",
);

function controlId(label: string) {
  return `filter-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
}

type FilterInputProps = React.ComponentProps<"input"> & { label: string };

export function FilterInput({ label, id, className, ...props }: FilterInputProps) {
  const inputId = id ?? controlId(label);

  return (
    <label htmlFor={inputId} className="flex min-w-0 flex-col gap-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <input id={inputId} className={cn(controlClasses, className)} {...props} />
    </label>
  );
}

type FilterSelectOption = { value: string; label: string };

type FilterSelectProps = Omit<React.ComponentProps<"select">, "children"> & {
  label: string;
  options: FilterSelectOption[];
  /** Label of the empty "not filtered" option; false when a value is always required. */
  placeholder?: string | false;
};

export function FilterSelect({
  label,
  options,
  placeholder = "All",
  id,
  className,
  ...props
}: FilterSelectProps) {
  const selectId = id ?? controlId(label);

  return (
    <label htmlFor={selectId} className="flex min-w-0 flex-col gap-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <span className="relative">
        <select
          id={selectId}
          className={cn(controlClasses, "appearance-none pr-8", className)}
          {...props}
        >
          {placeholder !== false && <option value="">{placeholder}</option>}
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown
          aria-hidden
          className="pointer-events-none absolute top-1/2 right-2.5 size-4 -translate-y-1/2 text-muted-foreground"
        />
      </span>
    </label>
  );
}

type FilterMultiSelectProps = {
  label: string;
  values: string[];
  options: FilterSelectOption[];
  onChange: (values: string[]) => void;
  /** Shown when nothing is selected. */
  emptyLabel?: string;
  /**
   * Plural noun for multi-select summaries, e.g. "shifts" → "2 shifts selected".
   * Single selections still show the option label.
   */
  unitLabel?: string;
  className?: string;
  id?: string;
  disabled?: boolean;
};

/**
 * Compact multiselect: closed trigger shows a summary; open panel uses explicit
 * option buttons (not native checkbox+label) to avoid double-activation.
 * Period-filter popover pattern — bottom sheet on small screens.
 */
export function FilterMultiSelect({
  label,
  values,
  options,
  onChange,
  emptyLabel = "All",
  unitLabel,
  className,
  id,
  disabled,
}: FilterMultiSelectProps) {
  const [open, setOpen] = useState(false);
  const reactId = useId();
  const rootId = id ?? controlId(label);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  // Normalize to strings so number/string id mismatches never mark every row.
  const selected = new Set(values.map(String));
  const selectedLabels = options
    .filter((option) => selected.has(String(option.value)))
    .map((option) => option.label);

  const summary =
    selectedLabels.length === 0
      ? emptyLabel
      : selectedLabels.length === 1
        ? selectedLabels[0]
        : unitLabel
          ? `${selectedLabels.length} ${unitLabel} selected`
          : `${selectedLabels.length} selected`;

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    // Focus the options list — never Select all (that caused accidental select-all).
    listRef.current?.focus();
    const onPointer = (event: PointerEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open]);

  const setSelected = (next: string[]) => {
    // De-dupe while preserving order; always emit string values.
    const seen = new Set<string>();
    const normalized: string[] = [];
    for (const value of next) {
      const key = String(value);
      if (!key || seen.has(key)) continue;
      seen.add(key);
      normalized.push(key);
    }
    onChange(normalized);
  };

  const toggle = (value: string) => {
    const key = String(value);
    if (selected.has(key)) {
      setSelected(values.map(String).filter((current) => current !== key));
    } else {
      setSelected([...values.map(String), key]);
    }
  };

  return (
    <div ref={root} className={cn("relative flex min-w-0 flex-col gap-1", className)}>
      <span id={`${rootId}-label`} className="text-xs font-medium text-muted-foreground">
        {label}
      </span>
      <button
        ref={trigger}
        type="button"
        id={rootId}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${reactId}-panel` : undefined}
        aria-labelledby={`${rootId}-label ${rootId}-value`}
        onClick={() => {
          if (disabled) return;
          setOpen((current) => !current);
        }}
        className={cn(
          controlClasses,
          "flex items-center gap-2 text-left",
          disabled && "cursor-not-allowed opacity-60",
        )}
      >
        <span id={`${rootId}-value`} className="min-w-0 flex-1 truncate">
          {summary}
        </span>
        <ChevronDown aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      </button>
      {open ? (
        <>
          <div
            aria-hidden
            className="fixed inset-0 z-30 bg-slate-950/40 sm:hidden"
            onClick={() => close(false)}
          />
          <div
            ref={panel}
            id={`${reactId}-panel`}
            role="listbox"
            aria-multiselectable="true"
            aria-label={label}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.stopPropagation();
                close();
              }
            }}
            className={cn(
              "z-40 border bg-popover bg-card text-sm shadow-lg",
              "fixed inset-x-0 bottom-0 max-h-[min(24rem,85dvh)] overflow-hidden rounded-t-xl",
              "sm:absolute sm:inset-x-auto sm:top-full sm:bottom-auto sm:left-0 sm:mt-1 sm:w-full sm:min-w-[14rem] sm:max-w-[20rem] sm:rounded-md",
            )}
          >
            <div className="flex items-center justify-between gap-2 border-b px-3 py-2">
              <p className="truncate text-xs font-semibold tracking-wide text-muted-foreground uppercase sm:sr-only">
                {label}
              </p>
              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  className="rounded px-2 py-1 text-xs font-medium text-foreground hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none"
                  onClick={(event) => {
                    event.stopPropagation();
                    setSelected(options.map((option) => String(option.value)));
                  }}
                >
                  Select all
                </button>
                <button
                  type="button"
                  className="rounded px-2 py-1 text-xs font-medium text-foreground hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none"
                  onClick={(event) => {
                    event.stopPropagation();
                    setSelected([]);
                  }}
                >
                  Clear
                </button>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => close()}
                className="grid size-9 place-items-center rounded-md text-muted-foreground hover:bg-muted sm:hidden"
              >
                <X className="size-4" />
              </button>
            </div>
            <div
              ref={listRef}
              tabIndex={-1}
              className="max-h-60 overflow-y-auto p-1.5 outline-none"
              role="presentation"
            >
              {options.length === 0 ? (
                <p className="px-2 py-3 text-sm text-muted-foreground">No options</p>
              ) : (
                <ul className="space-y-0.5" role="presentation">
                  {options.map((option) => {
                    const value = String(option.value);
                    const checked = selected.has(value);
                    return (
                      <li key={value} role="presentation">
                        <button
                          type="button"
                          role="option"
                          aria-selected={checked}
                          onClick={(event) => {
                            event.preventDefault();
                            event.stopPropagation();
                            toggle(value);
                          }}
                          className={cn(
                            "flex w-full min-h-9 cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm",
                            "hover:bg-muted focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none",
                            "pointer-coarse:min-h-11",
                            checked && "bg-muted/70",
                          )}
                        >
                          <span
                            aria-hidden
                            className={cn(
                              "grid size-4 shrink-0 place-items-center rounded-sm border border-input",
                              checked && "border-primary bg-primary text-primary-foreground",
                            )}
                          >
                            {checked ? <Check className="size-3" strokeWidth={3} /> : null}
                          </span>
                          <span className="min-w-0 flex-1 truncate">{option.label}</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
