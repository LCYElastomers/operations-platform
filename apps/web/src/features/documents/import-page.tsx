"use client";

import { useMutation } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { FilterSelect } from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
import { panelClassName } from "@/components/common/panel";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  downloadImportExceptions,
  downloadImportReviewExport,
  fileToBase64,
  previewDocumentImport,
  type ImportColumnMapping,
  type ImportPreview,
  type ImportPreviewRow,
  type ImportRowResolution,
  type ImportUploadInput,
} from "./api";

const MAX_BYTES = 5 * 1024 * 1024;

const MAPPING_FIELDS: { key: keyof ImportColumnMapping; label: string }[] = [
  { key: "department", label: "Department" },
  { key: "documentNumber", label: "Document number" },
  { key: "revision", label: "Revision" },
  { key: "documentType", label: "Document type" },
  { key: "title", label: "Document name" },
  { key: "owner", label: "Owner" },
  { key: "effectiveDate", label: "Effective date" },
  { key: "frequency", label: "Review frequency" },
  { key: "nextReviewDate", label: "Next review date" },
  { key: "documentStatus", label: "Document status" },
  { key: "classification", label: "Classification" },
  { key: "notes", label: "Notes" },
];

const DISPOSITIONS: Record<ImportPreviewRow["disposition"], string> = {
  new_document: "New document",
  potential_update: "Potential update",
  duplicate_in_workbook: "Duplicate within workbook",
  manual_review: "Requires manual review",
};

const RESOLUTION_LABELS: Record<ImportPreviewRow["resolutionStatus"], string> = {
  clear: "Clear",
  unresolved: "Unresolved",
  resolved: "Resolved",
};

const STATUS_OPTIONS = [
  { value: "draft", label: "Draft" },
  { value: "active", label: "Active" },
  { value: "inactive", label: "Inactive" },
  { value: "archived", label: "Archived" },
];

const FREQUENCY_UNITS = [
  { value: "days", label: "Days" },
  { value: "months", label: "Months" },
  { value: "years", label: "Years" },
];

const MISSING_CODES = new Set([
  "missing_document_number",
  "missing_title",
  "missing_owner",
  "missing_revision",
  "missing_department",
  "missing_document_type",
]);
const DEPARTMENT_CODES = new Set(["unmapped_department", "department_ambiguous"]);
const FREQUENCY_CODES = new Set([
  "frequency_confirmation_required",
  "unrecognized_frequency",
  "schedule_inconsistent",
  "missing_frequency",
]);

type AttentionFilter =
  | "all"
  | "attention"
  | "unresolved"
  | "resolved"
  | "import_ready"
  | "duplicates"
  | "missing"
  | "department"
  | "frequency"
  | "conflicts"
  | "unknown_prefix"
  | "nonstandard";

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? "The workbook could not be previewed.";
  }
  return error instanceof Error ? error.message : "The workbook could not be previewed.";
}

function hasCode(row: ImportPreviewRow, codes: Set<string>): boolean {
  return row.warnings.some((warning) => codes.has(warning.code));
}

function needsAttention(row: ImportPreviewRow): boolean {
  return row.disposition !== "new_document" || row.warnings.length > 0 || row.exceptionTypes.length > 0;
}

function matchesFilter(row: ImportPreviewRow, filter: AttentionFilter): boolean {
  if (filter === "attention") return needsAttention(row);
  if (filter === "unresolved") return row.resolutionStatus === "unresolved";
  if (filter === "resolved") return row.resolutionStatus === "resolved";
  if (filter === "import_ready") return row.importReady;
  if (filter === "duplicates") return row.duplicateInWorkbook || row.matchesRegister;
  if (filter === "missing") return hasCode(row, MISSING_CODES);
  if (filter === "department") return hasCode(row, DEPARTMENT_CODES);
  if (filter === "frequency") return hasCode(row, FREQUENCY_CODES);
  if (filter === "conflicts") return hasCode(row, new Set(["mapping_conflict"]));
  if (filter === "unknown_prefix") {
    return hasCode(row, new Set(["unknown_prefix", "unexpected_maintenance_prefix"]));
  }
  if (filter === "nonstandard") return row.nonstandardDocumentNumber;
  return true;
}

function emptyResolution(): ImportRowResolution {
  return {};
}

export function DocumentsImportPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [mapping, setMapping] = useState<ImportColumnMapping | null>(null);
  const [departmentChoices, setDepartmentChoices] = useState<Record<string, string>>({});
  const [rowResolutions, setRowResolutions] = useState<Record<string, ImportRowResolution>>({});
  const [filter, setFilter] = useState<AttentionFilter>("attention");
  const [selectedRow, setSelectedRow] = useState<number | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const applyPreview = (result: ImportPreview, resetResolutions = false) => {
    setPreview(result);
    setMapping(result.columnMapping);
    const departments: Record<string, string> = {};
    for (const row of result.rows) {
      if (row.workbookDepartment && row.departmentCode) {
        departments[row.workbookDepartment] = row.departmentCode;
      }
    }
    setDepartmentChoices(departments);
    if (resetResolutions) {
      setRowResolutions({});
      setSelectedRow(null);
    }
  };

  const previewMutation = useMutation({
    mutationFn: previewDocumentImport,
    onSuccess: (result) => {
      setFormError(null);
      applyPreview(result, false);
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const downloadMutation = useMutation({
    mutationFn: downloadImportExceptions,
    onError: (error) => setFormError(describeError(error)),
  });

  const reviewExportMutation = useMutation({
    mutationFn: downloadImportReviewExport,
    onError: (error) => setFormError(describeError(error)),
  });

  async function buildUpload(): Promise<ImportUploadInput> {
    if (!file) throw new Error("Choose an .xlsx workbook.");
    if (!file.name.toLowerCase().endsWith(".xlsx")) {
      throw new Error("Upload an .xlsx workbook.");
    }
    if (file.size > MAX_BYTES) throw new Error("Workbooks are limited to 5 MB.");
    const departmentOverrides = Object.fromEntries(
      Object.entries(departmentChoices).filter(([, code]) => code),
    );
    const cleanedResolutions = Object.fromEntries(
      Object.entries(rowResolutions).filter(([, value]) => Object.keys(value).length > 0),
    );
    return {
      fileName: file.name,
      fileBase64: await fileToBase64(file),
      ...(mapping ? { columnMapping: mapping } : {}),
      departmentOverrides,
      rowResolutions: cleanedResolutions,
    };
  }

  async function runPreview(resetResolutions = false) {
    try {
      setFormError(null);
      const body = await buildUpload();
      if (resetResolutions) {
        body.rowResolutions = {};
        setRowResolutions({});
      }
      previewMutation.mutate(body);
    } catch (error) {
      setFormError(describeError(error));
    }
  }

  async function runDownload() {
    try {
      setFormError(null);
      downloadMutation.mutate(await buildUpload());
    } catch (error) {
      setFormError(describeError(error));
    }
  }

  async function runReviewExport() {
    try {
      setFormError(null);
      reviewExportMutation.mutate(await buildUpload());
    } catch (error) {
      setFormError(describeError(error));
    }
  }

  function updateResolution(excelRow: number, patch: Partial<ImportRowResolution>) {
    const key = String(excelRow);
    setRowResolutions((current) => {
      const next = { ...current[key], ...patch };
      return { ...current, [key]: next };
    });
  }

  const departmentGroups = useMemo(() => {
    const labels: string[] = [];
    for (const row of preview?.rows ?? []) {
      if (row.workbookDepartment && !labels.includes(row.workbookDepartment)) {
        labels.push(row.workbookDepartment);
      }
    }
    return labels;
  }, [preview]);

  const visibleRows = useMemo(
    () => (preview?.rows ?? []).filter((row) => matchesFilter(row, filter)),
    [preview, filter],
  );

  const selected = useMemo(
    () => preview?.rows.find((row) => row.excelRow === selectedRow) ?? null,
    [preview, selectedRow],
  );

  const selectedResolution = selected
    ? (rowResolutions[String(selected.excelRow)] ?? emptyResolution())
    : emptyResolution();

  const columns = useMemo<DataTableColumn<ImportPreviewRow>[]>(
    () => [
      { accessorKey: "excelRow", header: "Row" },
      {
        id: "documentNumber",
        header: "Document number",
        cell: ({ row }) =>
          row.original.nonstandardDocumentNumber
            ? `${row.original.documentNumber ?? "—"} (nonstandard)`
            : (row.original.documentNumber ?? "—"),
      },
      {
        id: "title",
        header: "Document title",
        cell: ({ row }) => row.original.title ?? "—",
      },
      {
        id: "workbookDepartment",
        header: "Original workbook department",
        cell: ({ row }) => row.original.workbookDepartment ?? "—",
      },
      {
        id: "department",
        header: "Proposed department",
        cell: ({ row }) =>
          row.original.departmentName
            ? `${row.original.departmentName} (${row.original.departmentCode})`
            : "Unmapped",
      },
      {
        id: "classification",
        header: "Proposed classification",
        cell: ({ row }) =>
          row.original.classificationName
            ? `${row.original.classificationCode} — ${row.original.classificationName}`
            : "—",
      },
      {
        id: "documentType",
        header: "Document type",
        cell: ({ row }) => row.original.documentTypeLabel ?? row.original.documentType ?? "—",
      },
      {
        id: "frequency",
        header: "Review frequency",
        cell: ({ row }) => row.original.frequencyLabel ?? "—",
      },
      {
        id: "dueNext",
        header: "Next review date",
        cell: ({ row }) => row.original.dueNext ?? "—",
      },
      {
        id: "exceptionTypes",
        header: "Exception type",
        cell: ({ row }) =>
          row.original.exceptionTypes.length ? row.original.exceptionTypes.join("; ") : "—",
      },
      {
        id: "resolutionStatus",
        header: "Resolution status",
        cell: ({ row }) => RESOLUTION_LABELS[row.original.resolutionStatus],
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
            variant={selectedRow === row.original.excelRow ? "default" : "outline"}
            onClick={() => setSelectedRow(row.original.excelRow)}
          >
            Resolve
          </Button>
        ),
      },
    ],
    [selectedRow],
  );

  const headerOptions = [
    { value: "", label: "Not mapped" },
    ...(preview?.headers ?? []).filter(Boolean).map((header) => ({ value: header, label: header })),
  ];

  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Document Control" title={title} description={description} />

      <section className={cn(panelClassName, "space-y-4 p-4")}>
        <p className="text-sm text-muted-foreground">
          Preview and exception review only. Corrections stay in this browser session. The workbook
          is not stored, and no documents are created or updated.
        </p>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:flex-wrap">
          <label className="flex-1 space-y-1 text-sm font-medium min-w-56">
            Workbook (.xlsx, 5 MB maximum)
            <input
              type="file"
              accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="block w-full text-sm font-normal"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setPreview(null);
                setMapping(null);
                setDepartmentChoices({});
                setRowResolutions({});
                setSelectedRow(null);
                setFormError(null);
              }}
            />
          </label>
          <Button
            type="button"
            disabled={!file || previewMutation.isPending}
            onClick={() => void runPreview(true)}
          >
            {preview ? "Re-upload preview" : "Preview workbook"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!preview || previewMutation.isPending}
            onClick={() => void runPreview(false)}
          >
            Revalidate with corrections
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!preview || downloadMutation.isPending}
            onClick={() => void runDownload()}
          >
            Download exception report
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!preview || reviewExportMutation.isPending}
            onClick={() => void runReviewExport()}
          >
            Export review decisions
          </Button>
        </div>
        {formError ? <p className="text-sm text-destructive">{formError}</p> : null}
      </section>

      {preview ? (
        <>
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Summary label="Rows analyzed" value={preview.summary.totalRows} />
            <Summary label="Import ready" value={preview.summary.importReadyRecords} />
            <Summary label="Unresolved exceptions" value={preview.summary.unresolvedExceptions} />
            <Summary label="Resolved exceptions" value={preview.summary.resolvedExceptions} />
            <Summary label="Requiring attention" value={preview.summary.attentionRecords} />
            <Summary label="Department exceptions" value={preview.summary.departmentExceptions} />
            <Summary label="Frequency exceptions" value={preview.summary.frequencyExceptions} />
            <Summary label="Mapping conflicts" value={preview.summary.mappingConflicts} />
            <Summary label="Unknown prefixes" value={preview.summary.unknownPrefixes} />
            <Summary label="Nonstandard numbers" value={preview.summary.nonstandardNumbers} />
          </section>

          {preview.notices.length ? (
            <section className={cn(panelClassName, "space-y-1 p-4 text-sm")}>
              {preview.notices.map((notice) => (
                <p key={`${notice.code}-${notice.message}`}>{notice.message}</p>
              ))}
            </section>
          ) : null}

          <section className={cn(panelClassName, "space-y-3 p-4")}>
            <h2 className="text-sm font-semibold">Column mapping</h2>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {MAPPING_FIELDS.map((field) => (
                <FilterSelect
                  key={field.key}
                  label={field.label}
                  placeholder={false}
                  value={mapping?.[field.key] ?? ""}
                  options={headerOptions}
                  onChange={(event) =>
                    setMapping((current) =>
                      current
                        ? { ...current, [field.key]: event.target.value || null }
                        : current,
                    )
                  }
                />
              ))}
            </div>
          </section>

          <section className={cn(panelClassName, "space-y-3 p-4")}>
            <h2 className="text-sm font-semibold">Department corrections (workbook label)</h2>
            <p className="text-sm text-muted-foreground">
              Apply a department to every row that shares a workbook department label. Row-level
              resolutions in Exception Review override these. Revalidate after changing a selection.
            </p>
            <div className="grid gap-3 md:grid-cols-2">
              {departmentGroups.map((label) => (
                <FilterSelect
                  key={label}
                  label={label}
                  placeholder={false}
                  value={departmentChoices[label] ?? ""}
                  options={[
                    { value: "", label: "Select a department" },
                    ...(preview.departments
                      .filter((item) => item.active)
                      .map((item) => ({
                        value: item.code,
                        label: `${item.name} (${item.code})`,
                      }))),
                  ]}
                  onChange={(event) =>
                    setDepartmentChoices((current) => ({
                      ...current,
                      [label]: event.target.value,
                    }))
                  }
                />
              ))}
            </div>
          </section>

          <section className={cn(panelClassName, "space-y-3 p-4")}>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <h2 className="text-sm font-semibold">Import Exception Review</h2>
                <p className="text-sm text-muted-foreground">
                  Correct mappings, confirm nonstandard numbers, resolve conflicts, and revalidate.
                  Unrelated unresolved warnings are preserved.
                </p>
              </div>
              <FilterSelect
                label="Show"
                placeholder={false}
                value={filter}
                options={[
                  { value: "attention", label: "Requiring attention" },
                  { value: "unresolved", label: "Unresolved" },
                  { value: "resolved", label: "Resolved" },
                  { value: "import_ready", label: "Import ready" },
                  { value: "all", label: "All rows" },
                  { value: "duplicates", label: "Potential duplicates" },
                  { value: "missing", label: "Missing required information" },
                  { value: "department", label: "Department mapping exceptions" },
                  { value: "frequency", label: "Frequency exceptions" },
                  { value: "conflicts", label: "Mapping conflicts" },
                  { value: "unknown_prefix", label: "Unknown prefixes" },
                  { value: "nonstandard", label: "Nonstandard numbers" },
                ]}
                onChange={(event) => setFilter(event.target.value as AttentionFilter)}
              />
            </div>

            <DataTable
              columns={columns}
              data={visibleRows}
              enableSorting={false}
              caption="Import exception review"
              emptyState={
                <EmptyState
                  icon={Upload}
                  title="No rows in this view"
                  description="Try another filter."
                />
              }
            />
          </section>

          {selected ? (
            <ResolutionPanel
              row={selected}
              resolution={selectedResolution}
              departments={preview.departments}
              classifications={preview.classifications}
              onChange={(patch) => updateResolution(selected.excelRow, patch)}
              onClose={() => setSelectedRow(null)}
              onRevalidate={() => void runPreview(false)}
              pending={previewMutation.isPending}
            />
          ) : null}
        </>
      ) : (
        <EmptyState
          icon={Upload}
          title="No workbook previewed"
          description="Choose the master document list and preview it. Exception review stays in this session until you export decisions."
        />
      )}
    </div>
  );
}

function ResolutionPanel({
  row,
  resolution,
  departments,
  classifications,
  onChange,
  onClose,
  onRevalidate,
  pending,
}: {
  row: ImportPreviewRow;
  resolution: ImportRowResolution;
  departments: ImportPreview["departments"];
  classifications: ImportPreview["classifications"];
  onChange: (patch: Partial<ImportRowResolution>) => void;
  onClose: () => void;
  onRevalidate: () => void;
  pending: boolean;
}) {
  const codes = new Set(row.warnings.map((item) => item.code));
  const needsDepartment =
    codes.has("unmapped_department") ||
    codes.has("department_ambiguous") ||
    codes.has("missing_department") ||
    codes.has("unknown_prefix") ||
    codes.has("unexpected_maintenance_prefix") ||
    Boolean(resolution.departmentCode);
  const needsConflict = codes.has("mapping_conflict") || Boolean(resolution.acceptProposedMapping);
  const needsClassification =
    codes.has("classification_unmapped") ||
    codes.has("classification_ambiguous") ||
    codes.has("mapping_approval_required") ||
    row.nonstandardDocumentNumber ||
    Boolean(resolution.classificationId);
  const needsFrequency =
    codes.has("frequency_confirmation_required") ||
    codes.has("unrecognized_frequency") ||
    codes.has("missing_frequency") ||
    Boolean(resolution.reviewFrequencyDays) ||
    Boolean(resolution.confirmFrequency);
  const needsSchedule =
    codes.has("schedule_inconsistent") ||
    codes.has("invalid_next_review_date") ||
    Boolean(resolution.dueNext) ||
    Boolean(resolution.confirmSchedule);
  const needsStatus =
    codes.has("missing_status") ||
    codes.has("unsupported_status") ||
    Boolean(resolution.status);

  return (
    <section className={cn(panelClassName, "space-y-4 p-4")}>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-sm font-semibold">
            Resolve row {row.excelRow}: {row.documentNumber ?? "Untitled"}
          </h2>
          <p className="text-sm text-muted-foreground">
            {DISPOSITIONS[row.disposition]} · {RESOLUTION_LABELS[row.resolutionStatus]} · Import
            ready: {row.importReady ? "Yes" : "No"}
          </p>
        </div>
        <Button type="button" variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>

      <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
        <Detail label="Document title" value={row.title} />
        <Detail label="Original workbook department" value={row.workbookDepartment} />
        <Detail
          label="Proposed department"
          value={
            row.departmentName
              ? `${row.departmentName} (${row.departmentCode})`
              : null
          }
        />
        <Detail
          label="Proposed classification"
          value={
            row.classificationName
              ? `${row.classificationCode} — ${row.classificationName}`
              : null
          }
        />
        <Detail label="Document type" value={row.documentTypeLabel ?? row.documentType} />
        <Detail label="Review frequency" value={row.frequencyLabel} />
        <Detail label="Next review date" value={row.dueNext} />
        <Detail label="Document status" value={row.status} />
        <Detail
          label="Exception types"
          value={row.exceptionTypes.length ? row.exceptionTypes.join("; ") : null}
        />
      </dl>

      {row.warnings.length ? (
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          {row.warnings.map((warning) => (
            <li key={`${warning.code}-${warning.message}`}>{warning.message}</li>
          ))}
        </ul>
      ) : null}

      <div className="grid gap-3 md:grid-cols-2">
        {needsDepartment ? (
          <FilterSelect
            label="Correct department"
            placeholder={false}
            value={resolution.departmentCode ?? ""}
            options={[
              { value: "", label: "Keep proposed / select" },
              ...departments
                .filter((item) => item.active)
                .map((item) => ({
                  value: item.code,
                  label: `${item.name} (${item.code})`,
                })),
            ]}
            onChange={(event) =>
              onChange({ departmentCode: event.target.value || null })
            }
          />
        ) : null}

        {needsConflict ? (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={Boolean(resolution.acceptProposedMapping)}
              onChange={(event) =>
                onChange({ acceptProposedMapping: event.target.checked })
              }
            />
            Accept proposed prefix mapping (resolve department/prefix conflict)
          </label>
        ) : null}

        {needsClassification ? (
          <FilterSelect
            label="Select classification (includes GEN)"
            placeholder={false}
            value={
              resolution.classificationId != null
                ? String(resolution.classificationId)
                : row.classificationId != null
                  ? String(row.classificationId)
                  : ""
            }
            options={[
              { value: "", label: "Select a classification" },
              ...classifications
                .filter((item) => item.active)
                .map((item) => ({
                  value: String(item.id),
                  label: `${item.code} — ${item.name}`,
                })),
            ]}
            onChange={(event) =>
              onChange({
                classificationId: event.target.value ? Number(event.target.value) : null,
              })
            }
          />
        ) : null}

        {row.nonstandardDocumentNumber ? (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={Boolean(resolution.acknowledgeNonstandard)}
              onChange={(event) =>
                onChange({ acknowledgeNonstandard: event.target.checked })
              }
            />
            Confirm nonstandard document number (N/A and similar)
          </label>
        ) : null}

        {needsFrequency ? (
          <>
            <label className="space-y-1 text-sm font-medium">
              Review frequency interval
              <input
                type="number"
                min={1}
                className="block h-9 w-full rounded-md border border-input bg-background px-3 text-sm font-normal"
                value={resolution.reviewFrequencyDays ?? ""}
                onChange={(event) =>
                  onChange({
                    reviewFrequencyDays: event.target.value
                      ? Number(event.target.value)
                      : null,
                  })
                }
              />
            </label>
            <FilterSelect
              label="Frequency unit"
              placeholder={false}
              value={resolution.reviewFrequencyUnit ?? ""}
              options={[{ value: "", label: "Select unit" }, ...FREQUENCY_UNITS]}
              onChange={(event) =>
                onChange({
                  reviewFrequencyUnit: (event.target.value || null) as
                    | ImportRowResolution["reviewFrequencyUnit"],
                })
              }
            />
            <label className="flex items-center gap-2 text-sm md:col-span-2">
              <input
                type="checkbox"
                checked={Boolean(resolution.confirmFrequency)}
                onChange={(event) =>
                  onChange({ confirmFrequency: event.target.checked })
                }
              />
              Confirm review frequency
            </label>
          </>
        ) : null}

        {needsSchedule ? (
          <>
            <label className="space-y-1 text-sm font-medium">
              Correct next review date
              <input
                type="date"
                className="block h-9 w-full rounded-md border border-input bg-background px-3 text-sm font-normal"
                value={resolution.dueNext ?? ""}
                onChange={(event) =>
                  onChange({ dueNext: event.target.value || null })
                }
              />
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={Boolean(resolution.confirmSchedule)}
                onChange={(event) =>
                  onChange({ confirmSchedule: event.target.checked })
                }
              />
              Confirm schedule / keep proposed next review date
            </label>
          </>
        ) : null}

        {needsStatus ? (
          <FilterSelect
            label="Confirm document status"
            placeholder={false}
            value={resolution.status ?? ""}
            options={[{ value: "", label: "Select status" }, ...STATUS_OPTIONS]}
            onChange={(event) => onChange({ status: event.target.value || null })}
          />
        ) : null}

        <label className="space-y-1 text-sm font-medium md:col-span-2">
          Resolution reason
          <textarea
            className="block min-h-20 w-full rounded-md border border-input bg-background px-3 py-2 text-sm font-normal"
            value={resolution.reason ?? ""}
            onChange={(event) => onChange({ reason: event.target.value || null })}
            maxLength={1000}
          />
        </label>
      </div>

      <div className="flex flex-wrap gap-2">
        <Button type="button" disabled={pending} onClick={onRevalidate}>
          Apply and revalidate
        </Button>
        <Button type="button" variant="outline" onClick={onClose}>
          Done
        </Button>
      </div>
    </section>
  );
}

function Detail({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value || "—"}</dd>
    </div>
  );
}

function Summary({ label, value }: { label: string; value: number }) {
  return (
    <div className={cn(panelClassName, "p-4")}>
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
    </div>
  );
}
