"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database } from "lucide-react";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { FilterSelect } from "@/components/common/filter-bar";
import { panelClassName } from "@/components/common/panel";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  createOperatorHubImportApproval,
  executeOperatorHubImport,
  getOperatorHubImportRun,
  listOperatorHubImportRuns,
  previewOperatorHubImport,
  type ImportApproval,
  type ImportRunDetail,
  type OperatorHubPreview,
  type OperatorHubPreviewRow,
  type OperatorHubRowResolution,
} from "./api";

type WorkflowStage = "preview" | "approval" | "results";

type AttentionFilter =
  | "all"
  | "attention"
  | "unresolved"
  | "import_ready"
  | "missing_revision"
  | "missing_title"
  | "missing_due"
  | "missing_link"
  | "unusual_number"
  | "duplicates";

const DISPOSITIONS: Record<OperatorHubPreviewRow["disposition"], string> = {
  new_document: "New document",
  potential_update: "Potential update",
  duplicate_in_workbook: "Duplicate",
  manual_review: "Requires manual review",
};

const STATUS_OPTIONS = [
  { value: "", label: "Keep source status" },
  { value: "active", label: "Active" },
  { value: "inactive", label: "Inactive" },
  { value: "archived", label: "Archived" },
];

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (
      (error.detail?.message as string | undefined) ??
      "OperatorHub import could not complete this step."
    );
  }
  return error instanceof Error
    ? error.message
    : "OperatorHub import could not complete this step.";
}

function hasException(row: OperatorHubPreviewRow, code: string): boolean {
  return row.exceptionTypes.includes(code);
}

function matchesFilter(row: OperatorHubPreviewRow, filter: AttentionFilter): boolean {
  if (filter === "attention") return !row.importReady || row.exceptionTypes.length > 0;
  if (filter === "unresolved") return row.resolutionStatus === "unresolved";
  if (filter === "import_ready") return row.importReady;
  if (filter === "missing_revision") return hasException(row, "missing_revision");
  if (filter === "missing_title") return hasException(row, "missing_title");
  if (filter === "missing_due") return hasException(row, "missing_due_next");
  if (filter === "missing_link") {
    return (
      hasException(row, "missing_sharepoint_url") ||
      hasException(row, "sharepoint_url_not_https")
    );
  }
  if (filter === "unusual_number") return hasException(row, "unusual_document_number");
  if (filter === "duplicates") return hasException(row, "document_number_conflict");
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

export function OperatorHubImportPanel() {
  const queryClient = useQueryClient();
  const [preview, setPreview] = useState<OperatorHubPreview | null>(null);
  const [rowResolutions, setRowResolutions] = useState<Record<string, OperatorHubRowResolution>>(
    {},
  );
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
    queryKey: ["documents", "operatorhub-import-runs"],
    queryFn: listOperatorHubImportRuns,
  });

  const runDetailQuery = useQuery({
    queryKey: ["documents", "operatorhub-import-runs", selectedRunId],
    queryFn: () => getOperatorHubImportRun(selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const applyPreview = (result: OperatorHubPreview, resetResolutions: boolean) => {
    setPreview(result);
    if (resetResolutions) {
      setRowResolutions({});
      setSelectedSourceId(null);
      setApprovedSourceIds(
        result.rows
          .filter((row) => row.importReady && row.disposition === "new_document")
          .map((row) => row.sourceId),
      );
    } else {
      const ready = new Set(result.rows.filter((row) => row.importReady).map((row) => row.sourceId));
      setApprovedSourceIds((current) => {
        const retained = current.filter((id) => ready.has(id));
        const creates = result.rows
          .filter((row) => row.importReady && row.disposition === "new_document")
          .map((row) => row.sourceId);
        return [...new Set([...retained, ...creates])];
      });
    }
    setStage("preview");
    setApproval(null);
    setImportResult(null);
    setExecuteConfirmText("");
  };

  const previewMutation = useMutation({
    mutationFn: previewOperatorHubImport,
    onSuccess: (result) => {
      setFormError(null);
      applyPreview(result, false);
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const approveMutation = useMutation({
    mutationFn: createOperatorHubImportApproval,
    onSuccess: (result) => {
      setFormError(null);
      setApproval(result);
      setStage("approval");
      setExecuteConfirmText("");
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const executeMutation = useMutation({
    mutationFn: ({
      approvalId,
      body,
    }: {
      approvalId: string;
      body: {
        approvedSourceIds: string[];
        rowResolutions: Record<string, OperatorHubRowResolution>;
        confirm: boolean;
      };
    }) => executeOperatorHubImport(approvalId, body),
    onSuccess: (result) => {
      setFormError(null);
      setImportResult(result);
      setStage("results");
      void queryClient.invalidateQueries({ queryKey: ["documents", "operatorhub-import-runs"] });
      void queryClient.invalidateQueries({ queryKey: ["documents", "import-runs"] });
    },
    onError: (error) => setFormError(describeError(error)),
  });

  function cleanedResolutions(): Record<string, OperatorHubRowResolution> {
    return Object.fromEntries(
      Object.entries(rowResolutions).filter(([, value]) => Object.keys(value).length > 0),
    );
  }

  function runPreview(resetResolutions: boolean) {
    setFormError(null);
    if (resetResolutions) {
      setRowResolutions({});
      previewMutation.mutate({ rowResolutions: {} });
      return;
    }
    previewMutation.mutate({ rowResolutions: cleanedResolutions() });
  }

  function runApprovePlan() {
    setFormError(null);
    if (!approvedSourceIds.length) {
      setFormError("Select at least one import-ready SOP to approve.");
      return;
    }
    approveMutation.mutate({
      approvedSourceIds,
      rowResolutions: cleanedResolutions(),
    });
  }

  function runExecuteImport() {
    setFormError(null);
    if (!approval) {
      setFormError("Approve the import plan before importing.");
      return;
    }
    if (!preview) {
      setFormError("Preview OperatorHub SOPs before importing.");
      return;
    }
    if (executeConfirmText.trim() !== preview.destinationDatabase) {
      setFormError(
        `Type the destination database name (${preview.destinationDatabase}) to confirm execution.`,
      );
      return;
    }
    const confirmed = window.confirm(
      `Import approved OperatorHub SOPs into ${preview.destinationDatabase}? ` +
        "Source UUIDs are preserved. Existing Document Control review history is not overwritten. " +
        "OperatorHub is not modified.",
    );
    if (!confirmed) return;
    executeMutation.mutate({
      approvalId: approval.approvalId,
      body: {
        approvedSourceIds,
        rowResolutions: cleanedResolutions(),
        confirm: true,
      },
    });
  }

  function toggleApproved(sourceId: string, checked: boolean) {
    setApprovedSourceIds((current) => {
      if (checked) return [...new Set([...current, sourceId])];
      return current.filter((id) => id !== sourceId);
    });
    setApproval(null);
    setStage("preview");
    setExecuteConfirmText("");
  }

  function updateResolution(sopUuid: string, patch: Partial<OperatorHubRowResolution>) {
    setRowResolutions((current) => ({
      ...current,
      [sopUuid]: { ...current[sopUuid], ...patch },
    }));
    setApproval(null);
    setStage("preview");
  }

  const visibleRows = useMemo(
    () => (preview?.rows ?? []).filter((row) => matchesFilter(row, filter)),
    [preview, filter],
  );

  const selected = useMemo(
    () => preview?.rows.find((row) => row.sourceId === selectedSourceId) ?? null,
    [preview, selectedSourceId],
  );

  const selectedResolution = selected ? (rowResolutions[selected.sopUuid] ?? {}) : {};

  const readyRows = useMemo(
    () => (preview?.rows ?? []).filter((row) => row.importReady),
    [preview],
  );

  const approvedCreates = useMemo(() => {
    if (!preview) return 0;
    const approved = new Set(approvedSourceIds);
    return preview.rows.filter(
      (row) => approved.has(row.sourceId) && row.disposition === "new_document",
    ).length;
  }, [preview, approvedSourceIds]);

  const approvedUpdates = useMemo(() => {
    if (!preview) return 0;
    const approved = new Set(approvedSourceIds);
    return preview.rows.filter(
      (row) => approved.has(row.sourceId) && row.disposition === "potential_update",
    ).length;
  }, [preview, approvedSourceIds]);

  const columns = useMemo<DataTableColumn<OperatorHubPreviewRow>[]>(
    () => [
      {
        id: "documentNumber",
        header: "Document number",
        cell: ({ row }) => row.original.documentNumber ?? "—",
      },
      {
        id: "title",
        header: "Title",
        cell: ({ row }) => row.original.title ?? "—",
      },
      {
        id: "revision",
        header: "Revision",
        cell: ({ row }) => row.original.revision ?? "Not Verified",
      },
      {
        id: "department",
        header: "Department",
        cell: ({ row }) =>
          row.original.departmentCode
            ? `${row.original.departmentName} (${row.original.departmentCode})`
            : "—",
      },
      {
        id: "plantAreas",
        header: "Plant areas",
        cell: ({ row }) =>
          row.original.plantAreaCodes.length ? row.original.plantAreaCodes.join(", ") : "—",
      },
      {
        id: "dueNext",
        header: "Due next",
        cell: ({ row }) => row.original.dueNext ?? "—",
      },
      {
        id: "disposition",
        header: "Disposition",
        cell: ({ row }) => DISPOSITIONS[row.original.disposition],
      },
      {
        id: "exceptions",
        header: "Exceptions",
        cell: ({ row }) =>
          row.original.exceptionTypes.length ? row.original.exceptionTypes.join("; ") : "—",
      },
      {
        id: "importReady",
        header: "Import ready",
        cell: ({ row }) => (row.original.importReady ? "Yes" : "No"),
      },
      {
        id: "actions",
        header: "Review",
        cell: ({ row }) => (
          <Button
            type="button"
            size="sm"
            variant={selectedSourceId === row.original.sourceId ? "default" : "outline"}
            onClick={() => setSelectedSourceId(row.original.sourceId)}
          >
            Resolve
          </Button>
        ),
      },
    ],
    [selectedSourceId],
  );

  return (
    <div className="space-y-5">
      <section className={cn(panelClassName, "space-y-4 p-4")}>
        <p className="text-sm text-muted-foreground">
          Extract → Preview → Resolve Exceptions → Approve → Confirm → Import → Verify. Source is
          OperatorHub (`operator_exam`) read-only. Writes happen only after explicit approval and a
          separate execution confirmation. OperatorHub is never modified.
        </p>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:flex-wrap">
          <Button
            type="button"
            disabled={previewMutation.isPending}
            onClick={() => runPreview(true)}
          >
            {preview ? "Re-extract preview" : "Preview OperatorHub SOPs"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!preview || previewMutation.isPending}
            onClick={() => runPreview(false)}
          >
            Revalidate with corrections
          </Button>
        </div>
        {formError ? <p className="text-sm text-destructive">{formError}</p> : null}
      </section>

      {preview ? (
        <>
          <section className={cn(panelClassName, "space-y-2 p-4 text-sm")}>
            <h2 className="text-sm font-semibold">Verified database identity</h2>
            <dl className="grid gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">Source</dt>
                <dd className="font-mono text-xs">
                  {preview.sourceDatabase} / {preview.sourceWorksheet}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Destination</dt>
                <dd className="font-mono text-xs">
                  {preview.destinationDatabase}
                  {preview.destinationHost ? ` @ ${preview.destinationHost}` : ""}
                  {preview.destinationUser ? ` (${preview.destinationUser})` : ""}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Mapped department</dt>
                <dd>
                  {preview.departmentName} ({preview.departmentCode})
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Extract fingerprint</dt>
                <dd className="font-mono text-xs">{preview.sourceSha256.slice(0, 16)}…</dd>
              </div>
            </dl>
            {preview.destinationDatabase === "operations_platform" ? (
              <p className="text-sm text-amber-800 dark:text-amber-200">
                Production Import: You are importing SOP records into the live Operations Platform
                database. Only approved records will be imported.
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">
                Development Import: Records will be imported into operations_platform_dev.
              </p>
            )}
          </section>

          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Summary label="SOPs extracted" value={preview.summary.totalRows} />
            <Summary label="Import ready" value={preview.summary.importReadyRecords} />
            <Summary label="Needs attention" value={preview.summary.attentionRecords} />
            <Summary label="Manual review" value={preview.summary.manualReview} />
            <Summary label="New documents" value={preview.summary.newDocuments} />
            <Summary label="Potential updates" value={preview.summary.potentialUpdates} />
            <Summary label="Missing revisions" value={preview.summary.missingRevision} />
            <Summary label="Duplicate conflicts" value={preview.summary.duplicateConflicts} />
            <Summary label="Missing titles" value={preview.summary.missingTitle} />
            <Summary label="Missing due dates" value={preview.summary.missingDueNext} />
            <Summary label="Missing SharePoint" value={preview.summary.missingSharepointUrl} />
            <Summary label="Unusual numbers" value={preview.summary.unusualDocumentNumbers} />
          </section>

          {preview.notices.length ? (
            <section className={cn(panelClassName, "space-y-1 p-4 text-sm")}>
              {preview.notices.map((notice) => (
                <p key={`${notice.code}-${notice.message}`}>{notice.message}</p>
              ))}
            </section>
          ) : null}

          <section className={cn(panelClassName, "space-y-3 p-4")}>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <h2 className="text-sm font-semibold">Exception review</h2>
                <p className="text-sm text-muted-foreground">
                  Resolve blocking exceptions, then revalidate. Source UUIDs stay on each row for
                  duplicate protection.
                </p>
              </div>
              <FilterSelect
                label="Show"
                placeholder={false}
                value={filter}
                options={[
                  { value: "attention", label: "Requiring attention" },
                  { value: "unresolved", label: "Unresolved" },
                  { value: "import_ready", label: "Import ready" },
                  { value: "all", label: "All SOPs" },
                  { value: "missing_revision", label: "Missing revision" },
                  { value: "missing_title", label: "Missing title" },
                  { value: "missing_due", label: "Missing due date" },
                  { value: "missing_link", label: "Missing / invalid SharePoint" },
                  { value: "unusual_number", label: "Unusual document numbers" },
                  { value: "duplicates", label: "Duplicate conflicts" },
                ]}
                onChange={(event) => setFilter(event.target.value as AttentionFilter)}
              />
            </div>
            <DataTable
              columns={columns}
              data={visibleRows}
              enableSorting={false}
              caption="OperatorHub exception review"
              emptyState={
                <EmptyState
                  icon={Database}
                  title="No rows in this view"
                  description="Try another filter."
                />
              }
            />
          </section>

          {selected ? (
            <section className={cn(panelClassName, "space-y-3 p-4")}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold">
                    Resolve {selected.documentNumber ?? selected.sourceId}
                  </h2>
                  <p className="text-xs text-muted-foreground font-mono">{selected.sourceId}</p>
                </div>
                <Button type="button" variant="outline" size="sm" onClick={() => setSelectedSourceId(null)}>
                  Close
                </Button>
              </div>
              <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                {selected.warnings.map((warning) => (
                  <li key={`${warning.code}-${warning.message}`}>{warning.message}</li>
                ))}
              </ul>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1 text-sm font-medium">
                  Title override
                  <input
                    className="block w-full rounded-md border bg-background px-3 py-2 text-sm font-normal"
                    value={selectedResolution.title ?? ""}
                    placeholder={selected.title ?? "Enter title"}
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        title: event.target.value || null,
                      })
                    }
                  />
                </label>
                <label className="space-y-1 text-sm font-medium">
                  SharePoint URL override
                  <input
                    className="block w-full rounded-md border bg-background px-3 py-2 text-sm font-normal"
                    value={selectedResolution.sharepointUrl ?? ""}
                    placeholder={selected.sharepointUrl ?? "https://…"}
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        sharepointUrl: event.target.value || null,
                      })
                    }
                  />
                </label>
                <label className="space-y-1 text-sm font-medium">
                  Review frequency (days)
                  <input
                    type="number"
                    min={1}
                    className="block w-full rounded-md border bg-background px-3 py-2 text-sm font-normal"
                    value={selectedResolution.reviewFrequencyDays ?? ""}
                    placeholder={
                      selected.reviewFrequencyDays != null
                        ? String(selected.reviewFrequencyDays)
                        : ""
                    }
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        reviewFrequencyDays: event.target.value
                          ? Number(event.target.value)
                          : null,
                        confirmFrequency: Boolean(event.target.value),
                      })
                    }
                  />
                </label>
                <label className="space-y-1 text-sm font-medium">
                  Due next
                  <input
                    type="date"
                    className="block w-full rounded-md border bg-background px-3 py-2 text-sm font-normal"
                    value={selectedResolution.dueNext ?? ""}
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        dueNext: event.target.value || null,
                        confirmSchedule: Boolean(event.target.value),
                      })
                    }
                  />
                </label>
                <FilterSelect
                  label="Status override"
                  placeholder={false}
                  value={selectedResolution.status ?? ""}
                  options={STATUS_OPTIONS}
                  onChange={(event) =>
                    updateResolution(selected.sopUuid, {
                      status: event.target.value || null,
                    })
                  }
                />
                <label className="space-y-1 text-sm font-medium">
                  Resolution reason
                  <input
                    className="block w-full rounded-md border bg-background px-3 py-2 text-sm font-normal"
                    value={selectedResolution.reason ?? ""}
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        reason: event.target.value || null,
                      })
                    }
                  />
                </label>
              </div>
              <div className="flex flex-col gap-2 text-sm">
                <label className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedResolution.acknowledgeUnusualNumber)}
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        acknowledgeUnusualNumber: event.target.checked,
                      })
                    }
                  />
                  Acknowledge unusual document number
                </label>
                <label className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedResolution.acknowledgeNumberConflict)}
                    onChange={(event) =>
                      updateResolution(selected.sopUuid, {
                        acknowledgeNumberConflict: event.target.checked,
                      })
                    }
                  />
                  Acknowledge document-number conflict (manual exception)
                </label>
              </div>
              <Button
                type="button"
                disabled={previewMutation.isPending}
                onClick={() => runPreview(false)}
              >
                Revalidate this extract
              </Button>
            </section>
          ) : null}

          <section className={cn(panelClassName, "space-y-4 p-4")}>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <h2 className="text-sm font-semibold">Review changes</h2>
                <p className="text-sm text-muted-foreground">
                  New documents are selected by default when import-ready. Potential updates require
                  explicit selection. Approval does not import yet.
                </p>
              </div>
              <Button
                type="button"
                disabled={!approvedSourceIds.length || approveMutation.isPending}
                onClick={runApprovePlan}
              >
                Approve import plan
              </Button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Summary label="Approved creates" value={approvedCreates} />
              <Summary label="Approved updates" value={approvedUpdates} />
              <Summary label="Selected SOPs" value={approvedSourceIds.length} />
              <Summary label="Needs attention" value={preview.summary.attentionRecords} />
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left">
                    <th className="py-2 pr-3 font-medium">Include</th>
                    <th className="py-2 pr-3 font-medium">Disposition</th>
                    <th className="py-2 pr-3 font-medium">Document</th>
                    <th className="py-2 pr-3 font-medium">Title</th>
                    <th className="py-2 font-medium">Source UUID</th>
                  </tr>
                </thead>
                <tbody>
                  {readyRows.map((row) => (
                    <tr key={row.sourceId} className="border-b border-border/60">
                      <td className="py-2 pr-3">
                        <input
                          type="checkbox"
                          checked={approvedSourceIds.includes(row.sourceId)}
                          disabled={
                            row.disposition !== "new_document" &&
                            row.disposition !== "potential_update"
                          }
                          onChange={(event) =>
                            toggleApproved(row.sourceId, event.target.checked)
                          }
                        />
                      </td>
                      <td className="py-2 pr-3">{DISPOSITIONS[row.disposition]}</td>
                      <td className="py-2 pr-3">{row.documentNumber ?? "—"}</td>
                      <td className="py-2 pr-3">{row.title ?? "—"}</td>
                      <td className="py-2 font-mono text-xs">{row.sopUuid}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!readyRows.length ? (
                <p className="pt-3 text-sm text-muted-foreground">
                  No import-ready SOPs yet. Resolve exceptions and revalidate.
                </p>
              ) : null}
            </div>
          </section>

          {stage === "approval" && approval ? (
            <section className={cn(panelClassName, "space-y-4 p-4")}>
              <h2 className="text-sm font-semibold">Approval screen</h2>
              <p className="text-sm text-muted-foreground">
                No database writes until you confirm execution below. The server will re-extract and
                revalidate before importing.
              </p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <Summary label="Approved creates" value={approval.summary.approvedCreates} />
                <Summary label="Approved updates" value={approval.summary.approvedUpdates} />
                <Summary label="Requires attention" value={approval.summary.requiresAttention} />
              </div>
              <label className="block space-y-1 text-sm font-medium">
                Type destination database name to enable execution
                <input
                  className="block w-full max-w-md rounded-md border bg-background px-3 py-2 text-sm font-normal font-mono"
                  value={executeConfirmText}
                  placeholder={preview.destinationDatabase}
                  onChange={(event) => setExecuteConfirmText(event.target.value)}
                  autoComplete="off"
                />
              </label>
              <Button
                type="button"
                disabled={
                  executeMutation.isPending ||
                  executeConfirmText.trim() !== preview.destinationDatabase
                }
                onClick={runExecuteImport}
              >
                Import approved OperatorHub SOPs
              </Button>
            </section>
          ) : null}

          {stage === "results" && importResult ? (
            <section className={cn(panelClassName, "space-y-4 p-4")}>
              <h2 className="text-sm font-semibold">Import results</h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Summary label="Created" value={importResult.createdCount} />
                <Summary label="Updated" value={importResult.updatedCount} />
                <Summary label="Skipped" value={importResult.skippedCount} />
                <Summary label="Rejected" value={importResult.rejectedCount} />
              </div>
              <p className="text-sm text-muted-foreground">
                Result: {importResult.status}. Source UUIDs are stored on created/updated rows.
              </p>
              <Button
                type="button"
                variant="outline"
                onClick={() => setSelectedRunId(importResult.runId)}
              >
                Open this import in history
              </Button>
            </section>
          ) : null}
        </>
      ) : (
        <EmptyState
          icon={Database}
          title="No OperatorHub preview yet"
          description="Preview extracts SOP metadata with SELECT-only access. Nothing is imported until you approve and confirm."
        />
      )}

      <section className={cn(panelClassName, "space-y-4 p-4")}>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold">OperatorHub import history</h2>
            <p className="text-sm text-muted-foreground">
              Connector runs only. Workbook imports remain in the Excel history tab.
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            onClick={() => void historyQuery.refetch()}
            disabled={historyQuery.isFetching}
          >
            Refresh
          </Button>
        </div>
        {historyQuery.isError ? (
          <p className="text-sm text-destructive">{describeError(historyQuery.error)}</p>
        ) : null}
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left">
                <th className="py-2 pr-3 font-medium">Import date</th>
                <th className="py-2 pr-3 font-medium">Source</th>
                <th className="py-2 pr-3 font-medium">Analyzed</th>
                <th className="py-2 pr-3 font-medium">Created</th>
                <th className="py-2 pr-3 font-medium">Updated</th>
                <th className="py-2 font-medium">Result</th>
              </tr>
            </thead>
            <tbody>
              {(historyQuery.data?.items ?? []).map((run) => (
                <tr
                  key={run.runId}
                  className="cursor-pointer border-b border-border/60 hover:bg-muted/40"
                  onClick={() => setSelectedRunId(run.runId)}
                >
                  <td className="py-2 pr-3">{new Date(run.startedAt).toLocaleString()}</td>
                  <td className="py-2 pr-3">{run.sourceFileName}</td>
                  <td className="py-2 pr-3 tabular-nums">{run.analyzedCount}</td>
                  <td className="py-2 pr-3 tabular-nums">{run.createdCount}</td>
                  <td className="py-2 pr-3 tabular-nums">{run.updatedCount}</td>
                  <td className="py-2">{run.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!historyQuery.data?.items.length && !historyQuery.isLoading ? (
            <p className="pt-3 text-sm text-muted-foreground">No OperatorHub imports recorded yet.</p>
          ) : null}
        </div>
        {selectedRunId && runDetailQuery.data ? (
          <div className="space-y-2 border-t pt-4">
            <h3 className="text-sm font-semibold">
              Run detail — {runDetailQuery.data.sourceFileName}
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left">
                    <th className="py-2 pr-3 font-medium">Outcome</th>
                    <th className="py-2 pr-3 font-medium">Document</th>
                    <th className="py-2 pr-3 font-medium">Source UUID</th>
                    <th className="py-2 font-medium">Message</th>
                  </tr>
                </thead>
                <tbody>
                  {runDetailQuery.data.rows.map((row) => (
                    <tr key={`${row.excelRow}-${row.outcome}`} className="border-b border-border/60">
                      <td className="py-2 pr-3">{row.outcome}</td>
                      <td className="py-2 pr-3">{row.documentNumber ?? "—"}</td>
                      <td className="py-2 pr-3 font-mono text-xs">
                        {typeof row.lineage.sop_uuid === "string" ? row.lineage.sop_uuid : "—"}
                      </td>
                      <td className="py-2">{row.message ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </section>
    </div>
  );
}
