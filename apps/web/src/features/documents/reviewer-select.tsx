"use client";

import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useId, useMemo, useState } from "react";

import { inputClass } from "@/features/admin/admin-shared";
import { cn } from "@/lib/utils";

import { fetchEligibleReviewers, type EligibleReviewer } from "./api";

/**
 * Searchable picker of active users with effective ``documentControl.review``.
 * Selection is a platform user id; eligibility is also enforced server-side.
 */
export function ReviewerSelect({
  id,
  label = "Assigned reviewer",
  value,
  selectedLabel,
  onChange,
  required,
  hint,
  error,
  disabled,
}: {
  id?: string;
  label?: string;
  value: string;
  /** Keep the current assignee visible when they are outside the search results. */
  selectedLabel?: string | null;
  onChange: (userId: string) => void;
  required?: boolean;
  hint?: string;
  error?: string | null;
  disabled?: boolean;
}) {
  const autoId = useId();
  const fieldId = id ?? autoId;
  const searchId = `${fieldId}-search`;
  const [search, setSearch] = useState("");
  const deferred = useDeferredValue(search.trim());

  const reviewers = useQuery({
    queryKey: ["documents", "reviewers", deferred],
    queryFn: ({ signal }) => fetchEligibleReviewers(deferred, signal),
    staleTime: 30_000,
  });

  const options = useMemo(() => {
    const rows = reviewers.data?.reviewers ?? [];
    if (value && !rows.some((row) => row.id === value)) {
      return [
        {
          id: value,
          name: selectedLabel?.trim() || "Current reviewer",
          email: "",
        } satisfies EligibleReviewer,
        ...rows,
      ];
    }
    return rows;
  }, [reviewers.data?.reviewers, selectedLabel, value]);

  return (
    <div className="space-y-2">
      <label className="block space-y-1" htmlFor={searchId}>
        <span className="text-sm font-medium">
          {label}
          {required ? <span className="text-destructive"> *</span> : null}
        </span>
        <input
          id={searchId}
          type="search"
          value={search}
          disabled={disabled}
          maxLength={100}
          placeholder="Search by name or email"
          onChange={(event) => setSearch(event.target.value)}
          className={cn(inputClass, error && "border-destructive")}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${fieldId}-error` : hint ? `${fieldId}-hint` : undefined}
        />
      </label>
      <label className="block space-y-1" htmlFor={fieldId}>
        <span className="sr-only">Select reviewer</span>
        <select
          id={fieldId}
          value={value}
          required={required}
          disabled={disabled || reviewers.isPending}
          aria-invalid={error ? true : undefined}
          onChange={(event) => onChange(event.target.value)}
          className={cn(inputClass, error && "border-destructive")}
        >
          <option value="">Select a reviewer</option>
          {options.map((user) => (
            <option key={user.id} value={user.id}>
              {user.email ? `${user.name} (${user.email})` : user.name}
            </option>
          ))}
        </select>
      </label>
      {error ? (
        <span id={`${fieldId}-error`} className="block text-xs text-destructive">
          {error}
        </span>
      ) : hint ? (
        <span id={`${fieldId}-hint`} className="block text-xs text-muted-foreground">
          {hint}
        </span>
      ) : reviewers.isError ? (
        <span role="alert" className="block text-xs text-destructive">
          Could not load eligible reviewers.
        </span>
      ) : !reviewers.isPending && options.length === 0 ? (
        <span className="block text-xs text-muted-foreground">
          No eligible reviewers match that search.
        </span>
      ) : null}
    </div>
  );
}
