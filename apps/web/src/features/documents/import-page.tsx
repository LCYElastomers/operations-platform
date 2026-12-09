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
  fileToBase64,
  previewDocumentImport,
  type ImportColumnMapping,
  type ImportPreview,
  type ImportPreviewRow,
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

const MAPPING_STATUS: Record<ImportPreviewRow["mappingStatus"], string> = {
  mapped: "Mapped",
  override: "Override",
  unmapped: "Unmapped",
  conflict: "Conflict",
};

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
  return row.disposition !== "new_document" || row.warnings.length > 0;
}

function matchesFilter(row: ImportPreviewRow, filter: AttentionFilter): boolean {
  if (filter === "attention") return needsAttention(row);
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
  const [classificationChoices, setClassificationChoices] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState<AttentionFilter>("all");
  const [formError, setFormError] = useState<string | null>(null);

  const applyPreview = (result: ImportPreview) => {
    setPreview(result);
    setMapping(result.columnMapping);
    const departments: Record<string, string> = {};
    const classifications: Record<string, string> = {};
    for (const row of result.rows) {
      if (row.workbookDepartment && row.departmentCode) {
        departments[row.workbookDepartment] = row.departmentCode;
      }
      if (row.classificationId != null) {
        classifications[String(row.excelRow)] = String(row.classificationId);
      }
    }
    setDepartmentChoices(departments);
    setClassificationChoices(classifications);
  };

  const previewMutation = useMutation({
    mutationFn: previewDocumentImport,
    onSuccess: (result) => {
      setFormError(null);
      applyPreview(result);
    },
    onError: (error) => setFormError(describeError(error)),
  });

  const downloadMutation = useMutation({
    mutationFn: downloadImportExceptions,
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
    const classificationOverrides = Object.fromEntries(
      Object.entries(classificationChoices)
        .filter(([, id]) => id)
        .map(([row, id]) => [row, Number(id)]),
    );
    return {
      fileName: file.name,
      fileBase64: await fileToBase64(file),
      ...(mapping ? { columnMapping: mapping } : {}),
      departmentOverrides,
      classificationOverrides,
    };
  }

  async function runPreview() {
    try {
      setFormError(null);
      previewMutation.mutate(await buildUpload());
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

  const columns = useMemo<DataTableColumn<ImportPreviewRow>[]>(
    () => [
      { accessorKey: "excelRow", header: "Row" },
      {
        id: "disposition",
        header: "Result",
        cell: ({ row }) => DISPOSITIONS[row.original.disposition],
      },
      {
        accessorKey: "documentNumber",
        header: "Number",
        cell: ({ row }) =>
          row.original.nonstandardDocumentNumber
            ? `${row.original.documentNumber ?? "—"} (nonstandard)`
            : (row.original.documentNumber ?? "—"),
      },
      {
        id: "detectedPrefix",
        header: "Prefix",
        cell: ({ row }) => row.original.detectedPrefix ?? "—",
      },
      {
        id: "workbookDepartment",
        header: "Workbook department",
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
        cell: ({ row }) => (
          <select
            aria-label={`Classification for row ${row.original.excelRow}`}
            className="h-8 max-w-44 rounded-md border border-input bg-background px-2 text-sm"
            value={classificationChoices[String(row.original.excelRow)] ?? ""}
            onChange={(event) =>
              setClassificationChoices((current) => ({
                ...current,
                [String(row.original.excelRow)]: event.target.value,
              }))
            }
          >
            <option value="">Select</option>
            {(preview?.classifications ?? [])
              .filter((item) => item.active)
              .map((item) => (
                <option key={item.id} value={item.id}>
                  {item.code} — {item.name}
                </option>
              ))}
          </select>
        ),
      },
      {
        id: "mappingStatus",
        header: "Mapping",
        cell: ({ row }) => MAPPING_STATUS[row.original.mappingStatus],
      },
      {
        id: "warnings",
        header: "Warnings",
        cell: ({ row }) =>
          row.original.warnings.length
            ? row.original.warnings.map((warning) => warning.message).join(" ")
            : "—",
      },
    ],
    [classificationChoices, preview?.classifications],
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
          Preview only. The workbook is checked in memory and is not stored. No documents are
          created or updated.
        </p>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <label className="flex-1 space-y-1 text-sm font-medium">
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
                setClassificationChoices({});
                setFormError(null);
              }}
            />
          </label>
          <Button type="button" disabled={!file || previewMutation.isPending} onClick={() => void runPreview()}>
            {preview ? "Update preview" : "Preview workbook"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!preview || downloadMutation.isPending}
            onClick={() => void runDownload()}
          >
            Download exception report
          </Button>
        </div>
        {formError ? <p className="text-sm text-destructive">{formError}</p> : null}
      </section>

      {preview ? (
        <>
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Summary label="Rows analyzed" value={preview.summary.totalRows} />
            <Summary label="Valid records" value={preview.summary.validRecords} />
            <Summary label="Requiring attention" value={preview.summary.attentionRecords} />
            <Summary label="Potential duplicates" value={preview.summary.potentialDuplicates} />
            <Summary label="Missing required information" value={preview.summary.missingRequired} />
            <Summary label="Department exceptions" value={preview.summary.departmentExceptions} />
            <Summary label="Frequency exceptions" value={preview.summary.frequencyExceptions} />
            <Summary label="Mapping conflicts" value={preview.summary.mappingConflicts} />
            <Summary label="Unknown prefixes" value={preview.summary.unknownPrefixes} />
            <Summary label="Nonstandard numbers" value={preview.summary.nonstandardNumbers} />
          </section>

          {preview.notices.length ? (
            <section className={cn(panelClassName, "space-y-1 p-4 text-sm")}>
              {preview.notices.map((notice) => (
                <p key={notice.code}>{notice.message}</p>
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
            <h2 className="text-sm font-semibold">Department corrections</h2>
            <p className="text-sm text-muted-foreground">
              Ambiguous workbook labels stay unmapped until you select a department. Update the
              preview after changing a selection.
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
                      .map((item) => ({ value: item.code, label: `${item.name} (${item.code})` }))),
                  ]}
                  onChange={(event) =>
                    setDepartmentChoices((current) => ({ ...current, [label]: event.target.value }))
                  }
                />
              ))}
            </div>
          </section>

          <FilterSelect
            label="Show"
            placeholder={false}
            value={filter}
            options={[
              { value: "all", label: "All rows" },
              { value: "attention", label: "Requiring attention" },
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

          <DataTable
            columns={columns}
            data={visibleRows}
            enableSorting={false}
            caption="Document import preview"
            emptyState={
              <EmptyState icon={Upload} title="No rows in this view" description="Try another filter." />
            }
          />
        </>
      ) : (
        <EmptyState
          icon={Upload}
          title="No workbook previewed"
          description="Choose the master document list and preview it. Nothing is written to the register."
        />
      )}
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
