"use client";

import { Check, ChevronDown, X } from "lucide-react";
import {
  useDeferredValue,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";

import { FilterMultiSelect } from "@/components/common/filter-bar";
import { cn } from "@/lib/utils";

import type {
  AssignmentPreviewEmployee,
  AssignmentPreviewOut,
  AssignmentSelectionPayload,
  ReviewEmployee,
  ReviewGroup,
} from "./api";

export const SHIFT_FILTER_OPTIONS = [
  { value: "A", label: "All A Shift" },
  { value: "B", label: "All B Shift" },
  { value: "C", label: "All C Shift" },
  { value: "D", label: "All D Shift" },
] as const;

export const FUNCTION_FILTER_OPTIONS = [
  { value: "FINISHING", label: "All Finishing" },
  { value: "REACTION", label: "All Reaction" },
  { value: "SUPERVISOR", label: "All Supervisors" },
] as const;

const SHIFT_CODES = ["A", "B", "C", "D"] as const;
const FUNCTION_CODES = [
  { value: "FINISHING", short: "Finishing" },
  { value: "REACTION", short: "Reaction" },
  { value: "SUPERVISOR", short: "Supervisor" },
] as const;

export const SHIFT_FUNCTION_PAIR_OPTIONS = SHIFT_CODES.flatMap((shift) =>
  FUNCTION_CODES.map((fn) => ({
    value: `${shift}|${fn.value}`,
    label: `Shift ${shift} - ${fn.short}`,
    shift,
    function: fn.value,
  })),
);

export type ReviewerAssignmentSelection = AssignmentSelectionPayload;

export const EMPTY_REVIEWER_SELECTION: ReviewerAssignmentSelection = {
  groupIds: [],
  shifts: [],
  functions: [],
  shiftFunctionPairs: [],
  employeeIds: [],
};

export function selectionHasAssignees(selection: ReviewerAssignmentSelection): boolean {
  return (
    selection.groupIds.length > 0 ||
    selection.shifts.length > 0 ||
    selection.functions.length > 0 ||
    (selection.shiftFunctionPairs?.length ?? 0) > 0 ||
    selection.employeeIds.length > 0
  );
}

function encodePair(shift: string, functionCode: string): string {
  return `${shift}|${functionCode}`;
}

function pairsToValues(pairs: { shift: string; function: string }[] | undefined): string[] {
  return (pairs ?? []).map((pair) => encodePair(pair.shift, pair.function));
}

function valuesToPairs(values: string[]): { shift: string; function: string }[] {
  const pairs: { shift: string; function: string }[] = [];
  for (const value of values) {
    const [shift, functionCode] = value.split("|");
    if (!shift || !functionCode) continue;
    pairs.push({ shift, function: functionCode });
  }
  return pairs;
}

function employeeSearchBlob(employee: ReviewEmployee): string {
  return [
    employee.fullName,
    employee.employeeNumber ?? "",
    employee.shift ?? "",
    employee.functionalArea ?? "",
    employee.email ?? "",
  ]
    .join(" ")
    .toLowerCase();
}

function employeeEmailCaption(employee: ReviewEmployee): string {
  if (!employee.emailAvailable) return "Needs paper";
  if (employee.notificationEligible) return employee.email ?? "Email ready";
  return `${employee.email ?? "Email"} (unverified)`;
}

/**
 * Compact roster participant picker: three cumulative multiselects (shifts,
 * functions, shift×function), plus searchable additional employees.
 * Overlaps resolve once by roster employee id on the server.
 */
export function ReviewerAssignmentPicker({
  groups: _groups,
  employees,
  value,
  onChange,
  excludeEmployeeIds,
  excludeGroupIds: _excludeGroupIds,
  preview,
  previewLoading,
  disabled,
  className,
}: {
  groups: ReviewGroup[];
  employees: ReviewEmployee[];
  value: ReviewerAssignmentSelection;
  onChange: (next: ReviewerAssignmentSelection) => void;
  excludeEmployeeIds?: number[];
  excludeGroupIds?: number[];
  preview?: AssignmentPreviewOut | null;
  previewLoading?: boolean;
  disabled?: boolean;
  className?: string;
}) {
  const [showSelected, setShowSelected] = useState(false);
  const excludedEmployees = useMemo(
    () => new Set(excludeEmployeeIds ?? []),
    [excludeEmployeeIds],
  );

  const activeEmployees = useMemo(
    () =>
      employees
        .filter((employee) => employee.active && !excludedEmployees.has(employee.id))
        .slice()
        .sort((a, b) => a.fullName.localeCompare(b.fullName)),
    [employees, excludedEmployees],
  );

  const pairValues = useMemo(
    () => pairsToValues(value.shiftFunctionPairs),
    [value.shiftFunctionPairs],
  );

  const hasSelection = selectionHasAssignees(value);
  const uniqueCount = preview?.uniqueEmployeeCount ?? 0;
  const emailReady = preview?.withEmailCount ?? 0;
  const emailMissing = preview?.withoutEmailCount ?? 0;
  const previewEmployees = preview?.employees ?? [];

  return (
    <div className={cn("space-y-3", className)}>
      <div className="space-y-1">
        <p className="text-sm font-medium">Select reviewers</p>
        <p className="text-xs text-muted-foreground">
          Selections are cumulative. Overlapping employees are counted once.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
        <FilterMultiSelect
          label="Shifts"
          emptyLabel="Select shifts"
          unitLabel="shifts"
          disabled={disabled}
          values={value.shifts}
          options={SHIFT_FILTER_OPTIONS.map((option) => ({
            value: option.value,
            label: option.label,
          }))}
          onChange={(next) => onChange({ ...value, shifts: next })}
        />
        <FilterMultiSelect
          label="Functions"
          emptyLabel="Select functions"
          unitLabel="functions"
          disabled={disabled}
          values={value.functions}
          options={FUNCTION_FILTER_OPTIONS.map((option) => ({
            value: option.value,
            label: option.label,
          }))}
          onChange={(next) => onChange({ ...value, functions: next })}
        />
        <FilterMultiSelect
          label="Shift + Function"
          emptyLabel="Select groups"
          unitLabel="groups"
          disabled={disabled}
          values={pairValues}
          options={SHIFT_FUNCTION_PAIR_OPTIONS.map((option) => ({
            value: option.value,
            label: option.label,
          }))}
          onChange={(next) =>
            onChange({
              ...value,
              shiftFunctionPairs: valuesToPairs(next),
            })
          }
        />
      </div>

      {hasSelection ? (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <span className="font-medium">Selected Reviewers</span>
            {previewLoading && !preview ? (
              <span className="text-muted-foreground">Calculating…</span>
            ) : (
              <span className="text-muted-foreground">
                <span className="tabular-nums">{uniqueCount}</span> unique employee
                {uniqueCount === 1 ? "" : "s"}
                <span aria-hidden className="mx-1.5 text-border">
                  ·
                </span>
                <span className="tabular-nums">{emailReady}</span> email ready
                {emailMissing > 0 ? (
                  <>
                    <span aria-hidden className="mx-1.5 text-border">
                      ·
                    </span>
                    <span className="tabular-nums">{emailMissing}</span> email missing
                  </>
                ) : null}
              </span>
            )}
          </div>
          {previewEmployees.length > 0 ? (
            <div>
              <button
                type="button"
                className="text-xs font-medium text-foreground underline-offset-2 hover:underline"
                disabled={disabled}
                onClick={() => setShowSelected((current) => !current)}
              >
                {showSelected ? "Hide selected employees" : "View selected employees"}
              </button>
              {showSelected ? (
                <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto rounded-md border border-border/70 bg-muted/15 px-2 py-1.5">
                  {previewEmployees.map((employee) => (
                    <SelectedEmployeeRow key={employee.id} employee={employee} />
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      <AdditionalEmployeesSelect
        employees={activeEmployees}
        selectedIds={value.employeeIds}
        disabled={disabled}
        onChange={(employeeIds) => onChange({ ...value, employeeIds })}
      />
    </div>
  );
}

function SelectedEmployeeRow({ employee }: { employee: AssignmentPreviewEmployee }) {
  return (
    <li className="flex items-start justify-between gap-2 py-1 text-sm">
      <span className="min-w-0">
        <span className="font-medium">{employee.fullName}</span>
        <span className="mt-0.5 block truncate text-xs text-muted-foreground">
          {[
            employee.employeeNumber ?? "No #",
            employee.shiftLabel ?? (employee.shift ? `Shift ${employee.shift}` : null),
            employee.functionalArea,
          ]
            .filter(Boolean)
            .join(" · ")}
        </span>
      </span>
      <span
        className={cn(
          "shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium",
          employee.emailAvailable
            ? employee.notificationEligible
              ? "bg-emerald-500/10 text-emerald-800"
              : "bg-amber-500/10 text-amber-900"
            : "bg-muted text-muted-foreground",
        )}
      >
        {employee.emailAvailable
          ? employee.notificationEligible
            ? "Email ready"
            : "Unverified"
          : "Needs paper"}
      </span>
    </li>
  );
}

function AdditionalEmployeesSelect({
  employees,
  selectedIds,
  onChange,
  disabled,
}: {
  employees: ReviewEmployee[];
  selectedIds: number[];
  onChange: (ids: number[]) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const reactId = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const selected = useMemo(() => new Set(selectedIds), [selectedIds]);

  const filtered = useMemo(() => {
    if (!deferredQuery) return employees;
    return employees.filter((employee) =>
      employeeSearchBlob(employee).includes(deferredQuery),
    );
  }, [deferredQuery, employees]);

  const summary =
    selectedIds.length === 0
      ? "None selected"
      : selectedIds.length === 1
        ? (employees.find((row) => row.id === selectedIds[0])?.fullName ?? "1 selected")
        : `${selectedIds.length} employees selected`;

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    listRef.current?.focus();
    const onPointer = (event: PointerEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open]);

  const toggle = (id: number) => {
    if (selected.has(id)) {
      onChange(selectedIds.filter((row) => row !== id));
    } else {
      onChange([...selectedIds, id]);
    }
  };

  return (
    <div ref={root} className="relative flex min-w-0 flex-col gap-1">
      <span id={`${reactId}-label`} className="text-xs font-medium text-muted-foreground">
        Additional Employees
      </span>
      <button
        ref={trigger}
        type="button"
        id={`${reactId}-trigger`}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${reactId}-panel` : undefined}
        aria-labelledby={`${reactId}-label ${reactId}-value`}
        onClick={() => {
          if (disabled) return;
          setOpen((current) => !current);
        }}
        className={cn(
          "flex h-9 w-full items-center gap-2 rounded-md border border-input bg-background px-3 text-left text-sm",
          "outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/55",
          disabled && "cursor-not-allowed opacity-60",
        )}
      >
        <span id={`${reactId}-value`} className="min-w-0 flex-1 truncate">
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
            id={`${reactId}-panel`}
            role="listbox"
            aria-multiselectable="true"
            aria-label="Additional Employees"
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.stopPropagation();
                close();
              }
            }}
            className={cn(
              "z-40 border bg-popover bg-card text-sm shadow-lg",
              "fixed inset-x-0 bottom-0 max-h-[min(28rem,85dvh)] overflow-hidden rounded-t-xl",
              "sm:absolute sm:inset-x-auto sm:top-full sm:bottom-auto sm:left-0 sm:mt-1 sm:w-full sm:min-w-[18rem] sm:max-w-[28rem] sm:rounded-md",
            )}
          >
            <div className="flex items-center justify-between gap-2 border-b px-3 py-2">
              <p className="truncate text-xs font-semibold tracking-wide text-muted-foreground uppercase sm:sr-only">
                Additional Employees
              </p>
              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  className="rounded px-2 py-1 text-xs font-medium text-foreground hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none"
                  onClick={(event) => {
                    event.stopPropagation();
                    const merged = new Set(selectedIds);
                    for (const employee of filtered) merged.add(employee.id);
                    onChange([...merged]);
                  }}
                >
                  Select all
                </button>
                <button
                  type="button"
                  className="rounded px-2 py-1 text-xs font-medium text-foreground hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none"
                  onClick={(event) => {
                    event.stopPropagation();
                    onChange([]);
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
            <div className="border-b px-3 py-2">
              <input
                type="search"
                value={query}
                placeholder="Search name, #, shift, function, email"
                onChange={(event) => setQuery(event.target.value)}
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/55"
              />
            </div>
            <div
              ref={listRef}
              tabIndex={-1}
              className="max-h-[min(18rem,55dvh)] overflow-y-auto p-1.5 outline-none"
            >
              {filtered.length === 0 ? (
                <p className="px-2 py-3 text-sm text-muted-foreground">
                  No active employees match this search.
                </p>
              ) : (
                <ul className="space-y-0.5" role="presentation">
                  {filtered.map((employee) => {
                    const checked = selected.has(employee.id);
                    return (
                      <li key={employee.id} role="presentation">
                        <button
                          type="button"
                          role="option"
                          aria-selected={checked}
                          onClick={(event) => {
                            event.preventDefault();
                            event.stopPropagation();
                            toggle(employee.id);
                          }}
                          className={cn(
                            "flex w-full min-h-9 cursor-pointer items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm",
                            "hover:bg-muted focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-ring/55 focus-visible:outline-none",
                            "pointer-coarse:min-h-11",
                            checked && "bg-muted/70",
                          )}
                        >
                          <span
                            aria-hidden
                            className={cn(
                              "mt-0.5 grid size-4 shrink-0 place-items-center rounded-sm border border-input",
                              checked && "border-primary bg-primary text-primary-foreground",
                            )}
                          >
                            {checked ? <Check className="size-3" strokeWidth={3} /> : null}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate font-medium">{employee.fullName}</span>
                            <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                              {[
                                employee.employeeNumber ?? "No #",
                                employee.shift ? `Shift ${employee.shift}` : null,
                                employee.functionalArea,
                                employeeEmailCaption(employee),
                              ]
                                .filter(Boolean)
                                .join(" · ")}
                            </span>
                          </span>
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

export function AssignmentSummaryPanel({
  selection,
  labels,
  uniqueCount,
  withEmailCount,
  withoutEmailCount,
  unverifiedGeneratedCount = 0,
  assignmentDate,
  dueDate,
  loading,
}: {
  selection?: ReviewerAssignmentSelection | null;
  labels: string[];
  uniqueCount: number;
  withEmailCount: number;
  withoutEmailCount: number;
  unverifiedGeneratedCount?: number;
  assignmentDate?: string | null;
  dueDate?: string | null;
  loading?: boolean;
}) {
  const shiftLabels = (selection?.shifts ?? []).map(
    (shift) => SHIFT_FILTER_OPTIONS.find((row) => row.value === shift)?.label ?? `All ${shift}`,
  );
  const functionLabels = (selection?.functions ?? []).map(
    (fn) =>
      FUNCTION_FILTER_OPTIONS.find((row) => row.value === fn)?.label ?? `All ${fn}`,
  );
  const pairLabels = (selection?.shiftFunctionPairs ?? []).map((pair) => {
    const key = encodePair(pair.shift, pair.function);
    return (
      SHIFT_FUNCTION_PAIR_OPTIONS.find((row) => row.value === key)?.label ??
      `Shift ${pair.shift} - ${pair.function}`
    );
  });
  const additionalCount = selection?.employeeIds.length ?? 0;

  return (
    <div className="space-y-2 rounded-md border border-border/80 bg-muted/20 p-3">
      <p className="text-sm font-medium">Assignment summary</p>
      {loading ? (
        <p className="text-sm text-muted-foreground">Calculating unique employees…</p>
      ) : (
        <>
          {labels.length > 0 ? (
            <p className="text-xs text-muted-foreground">{labels.join(" · ")}</p>
          ) : null}
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            {shiftLabels.length > 0 ? (
              <div className="sm:col-span-2">
                <dt className="text-muted-foreground">Selected shifts</dt>
                <dd className="font-medium">{shiftLabels.join(", ")}</dd>
              </div>
            ) : null}
            {functionLabels.length > 0 ? (
              <div className="sm:col-span-2">
                <dt className="text-muted-foreground">Selected functions</dt>
                <dd className="font-medium">{functionLabels.join(", ")}</dd>
              </div>
            ) : null}
            {pairLabels.length > 0 ? (
              <div className="sm:col-span-2">
                <dt className="text-muted-foreground">Selected shift/function groups</dt>
                <dd className="font-medium">{pairLabels.join(", ")}</dd>
              </div>
            ) : null}
            {additionalCount > 0 ? (
              <div>
                <dt className="text-muted-foreground">Additional individuals</dt>
                <dd className="font-medium tabular-nums">{additionalCount}</dd>
              </div>
            ) : null}
            <div>
              <dt className="text-muted-foreground">Total unique employees</dt>
              <dd className="font-medium tabular-nums">{uniqueCount}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Employees with email</dt>
              <dd className="font-medium tabular-nums">{withEmailCount}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Employees without email</dt>
              <dd className="font-medium tabular-nums">{withoutEmailCount}</dd>
            </div>
            {unverifiedGeneratedCount > 0 ? (
              <div>
                <dt className="text-muted-foreground">Unverified generated</dt>
                <dd className="font-medium tabular-nums">{unverifiedGeneratedCount}</dd>
              </div>
            ) : null}
            {assignmentDate ? (
              <div>
                <dt className="text-muted-foreground">Assignment date</dt>
                <dd className="font-medium">{assignmentDate}</dd>
              </div>
            ) : null}
            {dueDate ? (
              <div>
                <dt className="text-muted-foreground">Due date</dt>
                <dd className="font-medium">{dueDate}</dd>
              </div>
            ) : null}
          </dl>
        </>
      )}
    </div>
  );
}
