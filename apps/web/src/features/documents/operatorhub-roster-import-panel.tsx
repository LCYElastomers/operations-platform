"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { FilterSelect } from "@/components/common/filter-bar";
import { panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  createOperatorHubRosterImportApproval,
  executeOperatorHubRosterImport,
  getOperatorHubRosterImportRun,
  listOperatorHubRosterImportRuns,
  previewOperatorHubRosterImport,
  type ImportApproval,
  type ImportRunDetail,
  type OperatorHubRosterPreview,
  type OperatorHubRosterPreviewRow,
  type OperatorHubRosterRowResolution,
} from "./api";

type WorkflowStage = "preview" | "approval" | "results";

type AttentionFilter =
  | "all"
  | "attention"
  | "unresolved"
  | "import_ready"
  | "inactive"
  | "missing_shift"
  | "missing_function"
  | "duplicates"
  | "preserve_manual"
  | "group_change"
  | "email_overwrite";

const DISPOSITIONS: Record<OperatorHubRosterPreviewRow["disposition"], string> = {
  new_employee: "New employee",
  potential_update: "Potential update",
  duplicate_in_extract: "Duplicate in extract",
  preserve_manual: "Preserve manual",
  manual_review: "Requires manual review",
};

const GROUP_OPTIONS = [
  { value: "", label: "No group assignment" },
  { value: "A_FINISHING", label: "A Finishing" },
  { value: "A_REACTION", label: "A Reaction" },
  { value: "A_SUPERVISOR", label: "A Supervisor" },
  { value: "B_FINISHING", label: "B Finishing" },
  { value: "B_REACTION", label: "B Reaction" },
  { value: "B_SUPERVISOR", label: "B Supervisor" },
  { value: "C_FINISHING", label: "C Finishing" },
  { value: "C_REACTION", label: "C Reaction" },
  { value: "C_SUPERVISOR", label: "C Supervisor" },
  { value: "D_FINISHING", label: "D Finishing" },
  { value: "D_REACTION", label: "D Reaction" },
  { value: "D_SUPERVISOR", label: "D Supervisor" },
];

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (
      (error.detail?.message as string | undefined) ??
      "OperatorHub roster import could not complete this step."
    );
  }
  return error instanceof Error
    ? error.message
    : "OperatorHub roster import could not complete this step.";
}

function hasException(row: OperatorHubRosterPreviewRow, code: string): boolean {
  return row.exceptionTypes.includes(code);
}

function matchesFilter(row: OperatorHubRosterPreviewRow, filter: AttentionFilter): boolean {
  if (filter === "attention") return !row.importReady || row.exceptionTypes.length > 0;
  if (filter === "unresolved") return row.resolutionStatus === "unresolved";
  if (filter === "import_ready") return row.importReady;
  if (filter === "inactive") return hasException(row, "inactive_source_employee");
  if (filter === "missing_shift") return hasException(row, "missing_shift");
  if (filter === "missing_function") return hasException(row, "missing_function");
  if (filter === "duplicates") {
    return (
      hasException(row, "duplicate_employee_number_in_extract") ||
      hasException(row, "employee_number_conflict")
    );
  }
  if (filter === "preserve_manual") return row.disposition === "preserve_manual";
  if (filter === "group_change") return hasException(row, "group_change_requires_review");
  if (filter === "email_overwrite") return hasException(row, "email_overwrite_requires_review");
  return true;
}

function Summary({ label, value }: { label: string; value: number | string }) {
  return (
    <div className={cn(panelClassName, "p-3")}>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}

export function OperatorHubRosterImportPanel() {
  const queryClient = useQueryClient();
  const [preview, setPreview] = useState<OperatorHubRosterPreview | null>(null);
  const [rowResolutions, setRowResolutions] = useState<
    Record<string, OperatorHubRosterRowResolution>
  >({});
  const [filter, setFilter] = useState<AttentionFilter>("attention");
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [stage, setStage] = useState<WorkflowStage>("preview");
  const [approvedSourceIds, setApprovedSourceIds] = useState<string[]>([]);
  const [approval, setApproval] = useState<ImportApproval | null>(null);
  const [importResult, setImportResult] = useState<ImportRunDetail | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [executeConfirmText, setExecuteConfirmText] = useState("");

  const historyQuery = useQuery({
    queryKey: ["documents", "operatorhub-roster-import-runs"],
    queryFn: listOperatorHubRosterImportRuns,
  });

  const runDetailQuery = useQuery({
    queryKey: ["documents", "operatorhub-roster-import-run", selectedRunId],
    queryFn: () => getOperatorHubRosterImportRun(selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const previewMutation = useMutation({
    mutationFn: () => previewOperatorHubRosterImport({ rowResolutions }),
    onSuccess: (data) => {
      setPreview(data);
      setFormError(null);
      setStage("preview");
      setApproval(null);
      setImportResult(null);
      setApprovedSourceIds(data.rows.filter((row) => row.importReady).map((row) => row.sourceId));
      if (!selectedSourceId && data.rows.length > 0) {
        setSelectedSourceId(data.rows[0]?.sourceId ?? null);
      }
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const approveMutation = useMutation({
    mutationFn: () =>
      createOperatorHubRosterImportApproval({
        approvedSourceIds,
        rowResolutions,
      }),
    onSuccess: (data) => {
      setApproval(data);
      setStage("approval");
      setFormError(null);
      setExecuteConfirmText("");
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const executeMutation = useMutation({
    mutationFn: () => {
      if (!approval) throw new Error("Missing approval");
      return executeOperatorHubRosterImport(approval.approvalId, {
        approvedSourceIds,
        rowResolutions,
        confirm: true,
      });
    },
    onSuccess: (data) => {
      setImportResult(data);
      setStage("results");
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ["documents", "review-employees"] });
      void queryClient.invalidateQueries({ queryKey: ["documents", "review-groups"] });
      void queryClient.invalidateQueries({
        queryKey: ["documents", "operatorhub-roster-import-runs"],
      });
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const selectedRow = useMemo(
    () => preview?.rows.find((row) => row.sourceId === selectedSourceId) ?? null,
    [preview, selectedSourceId],
  );

  const filteredRows = useMemo(() => {
    if (!preview) return [];
    return preview.rows.filter((row) => matchesFilter(row, filter));
  }, [preview, filter]);

  const patchResolution = (sourceId: string, patch: OperatorHubRosterRowResolution) => {
    setRowResolutions((current) => ({
      ...current,
      [sourceId]: { ...current[sourceId], ...patch },
    }));
  };

  const columns = useMemo<DataTableColumn<OperatorHubRosterPreviewRow>[]>(
    () => [
      {
        accessorKey: "fullName",
        header: "Name",
        cell: ({ row }) => (
          <button
            type="button"
            className="text-left font-medium underline-offset-2 hover:underline"
            onClick={() => setSelectedSourceId(row.original.sourceId)}
          >
            {row.original.fullName ?? "—"}
          </button>
        ),
      },
      {
        accessorKey: "employeeNumber",
        header: "Employee #",
        cell: ({ row }) => row.original.employeeNumber ?? "—",
      },
      {
        accessorKey: "disposition",
        header: "Disposition",
        cell: ({ row }) => DISPOSITIONS[row.original.disposition],
      },
      {
        accessorKey: "shift",
        header: "Shift",
        cell: ({ row }) => row.original.shift ?? "—",
      },
      {
        accessorKey: "functionalArea",
        header: "Function",
        cell: ({ row }) => row.original.functionalArea ?? "—",
      },
      {
        accessorKey: "email",
        header: "Email",
        cell: ({ row }) => (
          <span className="text-xs">
            {row.original.email ?? "—"}
            {row.original.emailOverwriteRequiresReview ? (
              <StatusBadge tone="warning" className="ml-1 inline-flex">
                Overwrite
              </StatusBadge>
            ) : null}
          </span>
        ),
      },
      {
        accessorKey: "proposedGroupCode",
        header: "Proposed group",
        cell: ({ row }) => row.original.proposedGroupName ?? row.original.proposedGroupCode ?? "—",
      },
      {
        accessorKey: "active",
        header: "Source status",
        cell: ({ row }) =>
          row.original.active ? (
            <StatusBadge tone="success">Active</StatusBadge>
          ) : (
            <StatusBadge tone="neutral">Inactive</StatusBadge>
          ),
      },
      {
        accessorKey: "importReady",
        header: "Ready",
        cell: ({ row }) =>
          row.original.importReady ? (
            <StatusBadge tone="success">Yes</StatusBadge>
          ) : (
            <StatusBadge tone="warning">Review</StatusBadge>
          ),
      },
      {
        id: "approve",
        header: "Include",
        enableSorting: false,
        cell: ({ row }) => (
          <input
            type="checkbox"
            checked={approvedSourceIds.includes(row.original.sourceId)}
            disabled={!row.original.importReady}
            onChange={(event) => {
              const checked = event.target.checked;
              setApprovedSourceIds((current) => {
                if (checked) return [...new Set([...current, row.original.sourceId])];
                return current.filter((id) => id !== row.original.sourceId);
              });
            }}
            aria-label={`Include ${row.original.fullName ?? row.original.employeeNumber}`}
          />
        ),
      },
    ],
    [approvedSourceIds],
  );

  return (
    <div className={cn(panelClassName, "space-y-4 p-4")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">Refresh from OperatorHub</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Manual extract → preview → review exceptions → approve → import. SELECT-only from
            OperatorHub; never overwrites manual roster rows.
          </p>
        </div>
        <Button
          onClick={() => previewMutation.mutate()}
          disabled={previewMutation.isPending}
          className="pointer-coarse:h-11"
        >
          <Users />
          {previewMutation.isPending ? "Extracting…" : "Extract & preview"}
        </Button>
      </div>

      {formError ? <p className="text-sm text-destructive">{formError}</p> : null}

      {preview ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Summary label="Extracted" value={preview.extractedCount} />
            <Summary label="Import ready" value={preview.summary.importReadyRecords} />
            <Summary label="Needs attention" value={preview.summary.attentionRecords} />
            <Summary label="Inactive source" value={preview.summary.inactiveEmployees} />
            <Summary label="Missing shift" value={preview.summary.missingShift} />
            <Summary label="Missing function" value={preview.summary.missingFunction} />
            <Summary label="Duplicate numbers" value={preview.summary.duplicateEmployeeNumbers} />
            <Summary label="Preserve manual" value={preview.summary.preserveManual} />
            <Summary label="Email changes" value={preview.summary.emailChanges} />
            <Summary
              label="Email overwrites"
              value={preview.summary.emailOverwritesRequiringReview}
            />
            <Summary label="Missing email" value={preview.summary.missingEmail} />
          </div>

          <p className="text-xs text-muted-foreground">
            Destination: {preview.destinationDatabase}
            {preview.destinationHost ? ` @ ${preview.destinationHost}` : ""}
            {preview.destinationUser ? ` (${preview.destinationUser})` : ""}
          </p>

          <FilterSelect
            label="Show"
            value={filter}
            options={[
              { value: "attention", label: "Needs attention" },
              { value: "import_ready", label: "Import ready" },
              { value: "unresolved", label: "Unresolved exceptions" },
              { value: "inactive", label: "Inactive source" },
              { value: "missing_shift", label: "Missing shift" },
              { value: "missing_function", label: "Missing function" },
              { value: "duplicates", label: "Duplicates" },
              { value: "preserve_manual", label: "Preserve manual" },
              { value: "group_change", label: "Group changes" },
              { value: "email_overwrite", label: "Email overwrites" },
              { value: "all", label: "All rows" },
            ]}
            placeholder={false}
            onChange={(e) => setFilter(e.target.value as AttentionFilter)}
          />

          <DataTable
            columns={columns}
            data={filteredRows}
            enableSorting={false}
            caption="OperatorHub roster import preview"
            emptyState={
              <EmptyState
                variant="plain"
                icon={Users}
                title="No rows match this filter"
                description="Try another filter or re-run extract after correcting exceptions."
              />
            }
          />

          {selectedRow ? (
            <div className={cn(panelClassName, "space-y-3 p-4")}>
              <h3 className="text-sm font-semibold">Exception review</h3>
              <p className="text-sm text-muted-foreground">
                {selectedRow.fullName ?? "Unnamed"} · #{selectedRow.employeeNumber ?? "—"} ·{" "}
                {DISPOSITIONS[selectedRow.disposition]}
              </p>
              {selectedRow.warnings.length > 0 ? (
                <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                  {selectedRow.warnings.map((warning) => (
                    <li key={`${selectedRow.sourceId}-${warning.code}`}>
                      {warning.message}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">No warnings for this row.</p>
              )}

              {(selectedRow.emailChange ||
                selectedRow.emailOverwriteRequiresReview ||
                selectedRow.currentEmail) && (
                <dl className="grid gap-2 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-muted-foreground">Current email</dt>
                    <dd>{selectedRow.currentEmail ?? "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Proposed email</dt>
                    <dd>{selectedRow.email ?? "—"}</dd>
                  </div>
                </dl>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1 text-sm">
                  <span className="text-muted-foreground">Full name override</span>
                  <input
                    className="w-full rounded-md border border-border bg-background px-3 py-2"
                    value={rowResolutions[selectedRow.sourceId]?.fullName ?? ""}
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        fullName: e.target.value || null,
                      })
                    }
                  />
                </label>
                <label className="space-y-1 text-sm">
                  <span className="text-muted-foreground">Employee number override</span>
                  <input
                    className="w-full rounded-md border border-border bg-background px-3 py-2"
                    value={rowResolutions[selectedRow.sourceId]?.employeeNumber ?? ""}
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        employeeNumber: e.target.value || null,
                      })
                    }
                  />
                </label>
                <label className="space-y-1 text-sm">
                  <span className="text-muted-foreground">Shift override</span>
                  <select
                    className="w-full rounded-md border border-border bg-background px-3 py-2"
                    value={rowResolutions[selectedRow.sourceId]?.shift ?? ""}
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        shift: e.target.value || null,
                      })
                    }
                  >
                    <option value="">Keep mapped / blank</option>
                    <option value="A">A</option>
                    <option value="B">B</option>
                    <option value="C">C</option>
                    <option value="D">D</option>
                  </select>
                </label>
                <label className="space-y-1 text-sm">
                  <span className="text-muted-foreground">Function override</span>
                  <select
                    className="w-full rounded-md border border-border bg-background px-3 py-2"
                    value={rowResolutions[selectedRow.sourceId]?.functionalArea ?? ""}
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        functionalArea: e.target.value || null,
                      })
                    }
                  >
                    <option value="">Keep mapped / blank</option>
                    <option value="FINISHING">Finishing</option>
                    <option value="REACTION">Reaction</option>
                    <option value="SUPERVISOR">Supervisor</option>
                  </select>
                </label>
                <label className="space-y-1 text-sm sm:col-span-2">
                  <span className="text-muted-foreground">Proposed group (manual correction)</span>
                  <select
                    className="w-full rounded-md border border-border bg-background px-3 py-2"
                    value={
                      rowResolutions[selectedRow.sourceId]?.proposedGroupCode ??
                      selectedRow.proposedGroupCode ??
                      ""
                    }
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        proposedGroupCode: e.target.value,
                        applyGroupMembership: Boolean(e.target.value),
                      })
                    }
                  >
                    {GROUP_OPTIONS.map((option) => (
                      <option key={option.value || "none"} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {hasException(selectedRow, "group_change_requires_review") ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={Boolean(
                      rowResolutions[selectedRow.sourceId]?.confirmGroupChange,
                    )}
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        confirmGroupChange: e.target.checked,
                      })
                    }
                  />
                  Confirm group membership change
                </label>
              ) : null}

              {selectedRow.emailOverwriteRequiresReview ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={Boolean(
                      rowResolutions[selectedRow.sourceId]?.confirmEmailOverwrite,
                    )}
                    onChange={(e) =>
                      patchResolution(selectedRow.sourceId, {
                        confirmEmailOverwrite: e.target.checked,
                      })
                    }
                  />
                  Confirm overwriting the stored email with the OperatorHub value
                </label>
              ) : null}

              <Button
                variant="outline"
                size="sm"
                disabled={previewMutation.isPending}
                onClick={() => previewMutation.mutate()}
              >
                Re-preview with corrections
              </Button>
            </div>
          ) : null}

          <div className="flex flex-wrap gap-2">
            <Button
              disabled={
                approvedSourceIds.length === 0 ||
                approveMutation.isPending ||
                stage === "results"
              }
              onClick={() => approveMutation.mutate()}
            >
              {approveMutation.isPending ? "Approving…" : "Approve selected"}
            </Button>
            {approval ? (
              <>
                <input
                  className="min-w-[12rem] flex-1 rounded-md border border-border bg-background px-3 py-2 text-sm"
                  placeholder='Type IMPORT to confirm'
                  value={executeConfirmText}
                  onChange={(e) => setExecuteConfirmText(e.target.value)}
                />
                <Button
                  disabled={
                    executeConfirmText.trim().toUpperCase() !== "IMPORT" ||
                    executeMutation.isPending
                  }
                  onClick={() => executeMutation.mutate()}
                >
                  {executeMutation.isPending ? "Importing…" : "Confirm import"}
                </Button>
              </>
            ) : null}
          </div>

          {importResult ? (
            <div className={cn(panelClassName, "space-y-2 p-4")}>
              <h3 className="text-sm font-semibold">Import result</h3>
              <p className="text-sm text-muted-foreground">
                Status {importResult.status}: created {importResult.createdCount}, updated{" "}
                {importResult.updatedCount}, skipped {importResult.skippedCount}, rejected{" "}
                {importResult.rejectedCount}.
              </p>
            </div>
          ) : null}
        </>
      ) : (
        <EmptyState
          icon={Users}
          title="No OperatorHub extract yet"
          description="Run Extract & preview to review employees, proposed groups, and exceptions before importing."
        />
      )}

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Recent roster imports</h3>
        {historyQuery.isError ? (
          <p className="text-sm text-destructive">{describeError(historyQuery.error)}</p>
        ) : (historyQuery.data?.items.length ?? 0) === 0 ? (
          <p className="text-sm text-muted-foreground">No roster import runs yet.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {historyQuery.data?.items.map((run) => (
              <li key={run.runId}>
                <button
                  type="button"
                  className="underline-offset-2 hover:underline"
                  onClick={() => setSelectedRunId(run.runId)}
                >
                  {new Date(run.startedAt).toLocaleString()} · {run.status} · +
                  {run.createdCount} / ~{run.updatedCount}
                </button>
              </li>
            ))}
          </ul>
        )}
        {runDetailQuery.data ? (
          <p className="text-xs text-muted-foreground">
            Selected run {runDetailQuery.data.runId}: {runDetailQuery.data.status}
          </p>
        ) : null}
      </div>
    </div>
  );
}
