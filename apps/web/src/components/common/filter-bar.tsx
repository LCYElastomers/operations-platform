"use client";

import { ChevronDown, X } from "lucide-react";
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
  className?: string;
  id?: string;
};

/**
 * Compact multiselect: closed trigger shows a summary; open panel uses checkboxes
 * (period-filter popover pattern — bottom sheet on small screens).
 */
export function FilterMultiSelect({
  label,
  values,
  options,
  onChange,
  emptyLabel = "All",
  className,
  id,
}: FilterMultiSelectProps) {
  const [open, setOpen] = useState(false);
  const reactId = useId();
  const rootId = id ?? controlId(label);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const selected = new Set(values);
  const selectedLabels = options
    .filter((option) => selected.has(option.value))
    .map((option) => option.label);

  const summary =
    selectedLabels.length === 0
      ? emptyLabel
      : selectedLabels.length === 1
        ? selectedLabels[0]
        : `${selectedLabels.length} selected`;

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>("button, input")?.focus();
    const onPointer = (event: PointerEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open]);

  const toggle = (value: string) => {
    if (selected.has(value)) {
      onChange(values.filter((current) => current !== value));
    } else {
      onChange([...values, value]);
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
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${reactId}-panel` : undefined}
        aria-labelledby={`${rootId}-label ${rootId}-value`}
        onClick={() => setOpen((current) => !current)}
        className={cn(controlClasses, "flex items-center gap-2 text-left")}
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
                  onClick={() => onChange(options.map((option) => option.value))}
                >
                  Select all
                </button>
                <button
                  type="button"
                  className="rounded px-2 py-1 text-xs font-medium text-foreground hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none"
                  onClick={() => onChange([])}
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
            <ul className="max-h-60 overflow-y-auto p-1.5" role="presentation">
              {options.length === 0 ? (
                <li className="px-2 py-3 text-sm text-muted-foreground">No options</li>
              ) : (
                options.map((option) => {
                  const checked = selected.has(option.value);
                  return (
                    <li key={option.value} role="option" aria-selected={checked}>
                      <label
                        className={cn(
                          "flex min-h-9 cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm",
                          "hover:bg-muted focus-within:bg-muted pointer-coarse:min-h-11",
                        )}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          className="size-4 shrink-0 accent-primary"
                          onChange={() => toggle(option.value)}
                        />
                        <span className="min-w-0 truncate">{option.label}</span>
                      </label>
                    </li>
                  );
                })
              )}
            </ul>
          </div>
        </>
      ) : null}
    </div>
  );
}
