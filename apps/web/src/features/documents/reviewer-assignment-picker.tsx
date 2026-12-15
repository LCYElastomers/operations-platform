"use client";

import { useDeferredValue, useMemo, useState } from "react";

import { FilterMultiSelect } from "@/components/common/filter-bar";
import { inputClass } from "@/features/admin/admin-shared";
import { cn } from "@/lib/utils";

import type { AssignmentSelectionPayload, ReviewEmployee, ReviewGroup } from "./api";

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

function toggleValue(values: string[], value: string, checked: boolean): string[] {
  if (checked) return values.filter((row) => row !== value);
  if (values.includes(value)) return values;
  return [...values, value];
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

/**
 * Compact roster participant picker: dynamic shift/function filters, the 12
 * review groups, and a searchable individual multiselect. Does not select
 * application users (coordinator stays on ReviewerSelect).
 */
export function ReviewerAssignmentPicker({
  groups,
  employees,
  value,
  onChange,
  excludeEmployeeIds,
  excludeGroupIds,
  disabled,
  className,
}: {
  groups: ReviewGroup[];
  employees: ReviewEmployee[];
  value: ReviewerAssignmentSelection;
  onChange: (next: ReviewerAssignmentSelection) => void;
  excludeEmployeeIds?: number[];
  excludeGroupIds?: number[];
  disabled?: boolean;
  className?: string;
}) {
  const [employeeQuery, setEmployeeQuery] = useState("");
  const deferredQuery = useDeferredValue(employeeQuery.trim().toLowerCase());
  const excludedEmployees = useMemo(
    () => new Set(excludeEmployeeIds ?? []),
    [excludeEmployeeIds],
  );
  const excludedGroups = useMemo(() => new Set(excludeGroupIds ?? []), [excludeGroupIds]);

  const activeGroups = useMemo(
    () =>
      groups
        .filter((group) => group.active && !excludedGroups.has(group.id))
        .slice()
        .sort((a, b) => a.displayOrder - b.displayOrder || a.name.localeCompare(b.name)),
    [excludedGroups, groups],
  );

  const activeEmployees = useMemo(
    () =>
      employees
        .filter((employee) => employee.active && !excludedEmployees.has(employee.id))
        .slice()
        .sort((a, b) => a.fullName.localeCompare(b.fullName)),
    [employees, excludedEmployees],
  );

  const filteredEmployees = useMemo(() => {
    if (!deferredQuery) return activeEmployees;
    return activeEmployees.filter((employee) =>
      employeeSearchBlob(employee).includes(deferredQuery),
    );
  }, [activeEmployees, deferredQuery]);

  const selectedEmployeeSet = useMemo(() => new Set(value.employeeIds), [value.employeeIds]);

  return (
    <div className={cn("space-y-4", className)}>
      <div className="space-y-2">
        <p className="text-sm font-medium">Select reviewers</p>
        <p className="text-xs text-muted-foreground">
          Choose entire shifts, functions, or both. Overlaps are counted once.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <ul className="space-y-1.5 rounded-md border border-border/80 p-3">
            {SHIFT_FILTER_OPTIONS.map((option) => {
              const checked = value.shifts.includes(option.value);
              return (
                <li key={option.value}>
                  <label className="flex cursor-pointer items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="size-4"
                      disabled={disabled}
                      checked={checked}
                      onChange={() =>
                        onChange({
                          ...value,
                          shifts: toggleValue(value.shifts, option.value, checked),
                        })
                      }
                    />
                    <span>{option.label}</span>
                  </label>
                </li>
              );
            })}
          </ul>
          <ul className="space-y-1.5 rounded-md border border-border/80 p-3">
            {FUNCTION_FILTER_OPTIONS.map((option) => {
              const checked = value.functions.includes(option.value);
              return (
                <li key={option.value}>
                  <label className="flex cursor-pointer items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="size-4"
                      disabled={disabled}
                      checked={checked}
                      onChange={() =>
                        onChange({
                          ...value,
                          functions: toggleValue(value.functions, option.value, checked),
                        })
                      }
                    />
                    <span>{option.label}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </div>
      </div>

      <FilterMultiSelect
        label="Shift × function groups"
        emptyLabel="None selected"
        values={value.groupIds.map(String)}
        options={activeGroups.map((group) => ({
          value: String(group.id),
          label: `${group.name} (${group.code})`,
        }))}
        onChange={(next) =>
          onChange({
            ...value,
            groupIds: next.map((row) => Number(row)).filter((row) => Number.isFinite(row)),
          })
        }
      />

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">Additional employees</p>
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <span className="tabular-nums">{value.employeeIds.length} selected</span>
            {value.employeeIds.length > 0 ? (
              <button
                type="button"
                className="underline-offset-2 hover:underline"
                disabled={disabled}
                onClick={() => onChange({ ...value, employeeIds: [] })}
              >
                Clear selection
              </button>
            ) : null}
          </div>
        </div>
        <input
          type="search"
          value={employeeQuery}
          disabled={disabled}
          placeholder="Search name, employee #, shift, function, email"
          onChange={(event) => setEmployeeQuery(event.target.value)}
          className={cn(inputClass, "w-full")}
        />
        <ul className="max-h-44 space-y-1 overflow-y-auto rounded-md border border-border/80 p-2">
          {filteredEmployees.length === 0 ? (
            <li className="px-1 py-2 text-sm text-muted-foreground">
              No active employees match this search.
            </li>
          ) : (
            filteredEmployees.map((employee) => {
              const checked = selectedEmployeeSet.has(employee.id);
              return (
                <li key={employee.id}>
                  <label className="flex cursor-pointer items-start gap-2 rounded-md px-1 py-1.5 text-sm hover:bg-muted/40">
                    <input
                      type="checkbox"
                      className="mt-0.5 size-4 shrink-0"
                      disabled={disabled}
                      checked={checked}
                      onChange={() =>
                        onChange({
                          ...value,
                          employeeIds: checked
                            ? value.employeeIds.filter((row) => row !== employee.id)
                            : [...value.employeeIds, employee.id],
                        })
                      }
                    />
                    <span className="min-w-0">
                      <span className="font-medium">{employee.fullName}</span>
                      <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                        {[
                          employee.employeeNumber ?? "No #",
                          employee.shift ? `Shift ${employee.shift}` : null,
                          employee.functionalArea,
                          employee.emailAvailable
                            ? employee.notificationEligible
                              ? employee.email
                              : `${employee.email} (unverified)`
                            : "Needs paper",
                          employee.active ? null : "Inactive",
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                  </label>
                </li>
              );
            })
          )}
        </ul>
      </div>
    </div>
  );
}

export function AssignmentSummaryPanel({
  labels,
  uniqueCount,
  withEmailCount,
  withoutEmailCount,
  unverifiedGeneratedCount = 0,
  assignmentDate,
  dueDate,
  loading,
}: {
  labels: string[];
  uniqueCount: number;
  withEmailCount: number;
  withoutEmailCount: number;
  unverifiedGeneratedCount?: number;
  assignmentDate?: string | null;
  dueDate?: string | null;
  loading?: boolean;
}) {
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
            <div>
              <dt className="text-muted-foreground">Unique employees</dt>
              <dd className="font-medium tabular-nums">{uniqueCount}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Email addresses available</dt>
              <dd className="font-medium tabular-nums">{withEmailCount}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Need paper distribution</dt>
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
                <dt className="text-muted-foreground">Review deadline</dt>
                <dd className="font-medium">{dueDate}</dd>
              </div>
            ) : null}
          </dl>
        </>
      )}
    </div>
  );
}
