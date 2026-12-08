"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { ExportMenu } from "@/components/common/export-menu";
import { FilterSelect } from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
import { panelClassName } from "@/components/common/panel";
import { cn } from "@/lib/utils";

import {
  fetchClassificationReference,
  fetchDepartmentReference,
  fetchDocumentTypes,
} from "./api";

type ReportFilters = {
  departmentId: string;
  documentType: string;
  classificationId: string;
  reviewStatus: string;
  status: string;
  from: string;
  to: string;
};

const EMPTY_FILTERS: ReportFilters = {
  departmentId: "",
  documentType: "",
  classificationId: "",
  reviewStatus: "all",
  status: "active",
  from: "",
  to: "",
};

const dateFieldClassName =
  "h-9 w-full rounded-md border border-input bg-background px-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/55";

const REPORTS = [
  {
    key: "document-register",
    title: "Master Document Register",
    description:
      "Complete controlled-document inventory with ownership, revision, schedule dates, and compliance status.",
  },
  {
    key: "document-overdue-reviews",
    title: "Overdue Reviews",
    description: "Active documents whose next review due date is already past.",
  },
  {
    key: "document-upcoming-reviews",
    title: "Upcoming Reviews",
    description: "Active documents due for review within the next 30 days.",
  },
  {
    key: "document-department-compliance",
    title: "Department Compliance",
    description:
      "Current, due soon, overdue, and unscheduled counts for every department. Totals reconcile to active documents.",
  },
  {
    key: "document-completed-reviews",
    title: "Completed Review History",
    description:
      "Historical completed review cycles with sign-off identity and revision recorded at completion.",
  },
] as const;

function exportFilters(filters: ReportFilters) {
  return {
    ...(filters.departmentId ? { departmentId: Number(filters.departmentId) } : {}),
    ...(filters.documentType ? { documentType: filters.documentType } : {}),
    ...(filters.classificationId
      ? { classificationId: Number(filters.classificationId) }
      : {}),
    ...(filters.reviewStatus && filters.reviewStatus !== "all"
      ? { reviewStatus: filters.reviewStatus }
      : {}),
    status: filters.status || "active",
    ...(filters.from ? { from: filters.from } : {}),
    ...(filters.to ? { to: filters.to } : {}),
  };
}

export function DocumentsReportsPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const [filters, setFilters] = useState<ReportFilters>(EMPTY_FILTERS);
  const departments = useQuery({
    queryKey: ["documents", "departments", "reference"],
    queryFn: fetchDepartmentReference,
  });
  const documentTypes = useQuery({
    queryKey: ["documents", "document-types"],
    queryFn: fetchDocumentTypes,
  });
  const classifications = useQuery({
    queryKey: ["documents", "classifications", "reference"],
    queryFn: fetchClassificationReference,
  });

  const departmentOptions = useMemo(
    () => [
      { value: "", label: "All departments" },
      ...(departments.data?.departments ?? []).map((department) => ({
        value: String(department.id),
        label: department.name,
      })),
    ],
    [departments.data?.departments],
  );

  const typeOptions = useMemo(
    () => [
      { value: "", label: "All types" },
      ...(documentTypes.data?.documentTypes ?? []).map((type) => ({
        value: type.code,
        label: type.name,
      })),
    ],
    [documentTypes.data?.documentTypes],
  );

  const classificationOptions = useMemo(
    () => [
      { value: "", label: "All classifications" },
      ...(classifications.data?.classifications ?? []).map((row) => ({
        value: String(row.id),
        label: row.name,
      })),
    ],
    [classifications.data?.classifications],
  );

  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Document Control" title={title} description={description} />

      <section
        aria-label="Report filters"
        className={cn(panelClassName, "grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3")}
      >
        <FilterSelect
          label="Department"
          value={filters.departmentId}
          placeholder={false}
          options={departmentOptions}
          onChange={(event) => setFilters({ ...filters, departmentId: event.target.value })}
        />
        <FilterSelect
          label="Document type"
          value={filters.documentType}
          placeholder={false}
          options={typeOptions}
          onChange={(event) => setFilters({ ...filters, documentType: event.target.value })}
        />
        <FilterSelect
          label="Classification"
          value={filters.classificationId}
          placeholder={false}
          options={classificationOptions}
          onChange={(event) =>
            setFilters({ ...filters, classificationId: event.target.value })
          }
        />
        <FilterSelect
          label="Review status"
          value={filters.reviewStatus}
          placeholder={false}
          options={[
            { value: "all", label: "All statuses" },
            { value: "overdue", label: "Overdue" },
            { value: "due_soon", label: "Due soon" },
            { value: "current", label: "Current" },
            { value: "unscheduled", label: "Unscheduled" },
          ]}
          onChange={(event) => setFilters({ ...filters, reviewStatus: event.target.value })}
        />
        <FilterSelect
          label="Document status"
          value={filters.status}
          placeholder={false}
          options={[
            { value: "active", label: "Active" },
            { value: "archived", label: "Archived" },
            { value: "all", label: "Active + archived" },
          ]}
          onChange={(event) => setFilters({ ...filters, status: event.target.value })}
        />
        <label className="grid gap-1 text-sm">
          <span className="text-muted-foreground">Completed from</span>
          <input
            type="date"
            className={dateFieldClassName}
            value={filters.from}
            max={filters.to || undefined}
            onChange={(event) => setFilters({ ...filters, from: event.target.value })}
          />
        </label>
        <label className="grid gap-1 text-sm">
          <span className="text-muted-foreground">Completed to</span>
          <input
            type="date"
            className={dateFieldClassName}
            value={filters.to}
            min={filters.from || undefined}
            onChange={(event) => setFilters({ ...filters, to: event.target.value })}
          />
        </label>
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {REPORTS.map((report) => (
          <section
            key={report.key}
            className="flex flex-col justify-between gap-4 rounded-lg border bg-card p-4 sm:p-5"
          >
            <div className="space-y-1">
              <h2 className="text-base font-semibold">{report.title}</h2>
              <p className="text-sm text-muted-foreground">{report.description}</p>
            </div>
            <ExportMenu
              reportKey={report.key}
              title={report.title}
              formats={["pdf", "xlsx"]}
              requires={["documentControl.view", "documentControl.export"]}
              context={() => ({
                period: { mode: "all" },
                filters: exportFilters(filters),
              })}
            />
          </section>
        ))}
      </div>
    </div>
  );
}
