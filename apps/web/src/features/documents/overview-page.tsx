"use client";

import { useQuery } from "@tanstack/react-query";
import {
  AlarmClock,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  FileQuestion,
  Hourglass,
} from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useMemo, useState } from "react";

import { BarChart } from "@/components/common/bar-chart";
import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { DonutChart } from "@/components/common/donut-chart";
import { EmptyState } from "@/components/common/empty-state";
import {
  FilterBar,
  FilterInput,
  FilterMultiSelect,
  FilterSelect,
} from "@/components/common/filter-bar";
import { MetricCard } from "@/components/common/metric-card";
import { PageHeader } from "@/components/common/page-header";
import {
  interactiveSurfaceClassName,
  panelClassName,
  selectedSurfaceClassName,
} from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { usePermissions } from "@/features/auth/use-session";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  fetchClassificationReference,
  fetchComplianceDashboard,
  fetchDepartmentReference,
  fetchDocumentTypes,
  fetchEligibleReviewers,
  type ComplianceDashboard,
  type ComplianceDashboardQuery,
  type DashboardDocumentItem,
  type ReviewCompliance,
} from "./api";
import { DocumentsWorkspaceHeader } from "./workspace-header";
import {
  PRODUCTION_DEPARTMENT_CODE,
  workspacePaths,
  workspaceToDepartmentScope,
  type DocumentsWorkspace,
} from "./workspace";

const CHART_HEIGHT = 320;

const COMPLIANCE_COLORS: Record<string, string> = {
  current: "#059669",
  due_soon: "#d97706",
  overdue: "#dc2626",
  unscheduled: "#64748b",
};

const EMPTY_QUERY: ComplianceDashboardQuery = {
  q: "",
  departmentId: "",
  classificationId: "",
  documentType: "",
  reviewStatus: "all",
  awaitingApproval: false,
  assignedReviewerUserId: "",
  dueMonth: "",
  completedMonth: "",
};

const COMPLIANCE_ORDER: ReviewCompliance[] = [
  "current",
  "due_soon",
  "overdue",
  "unscheduled",
];

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
}

/** Apply multiselect filters. Empty array means no restriction on that dimension. */
export function applyDashboardMultiFilters(
  items: DashboardDocumentItem[],
  multi: {
    departments: string[];
    classifications: string[];
    types: string[];
    statuses: ReviewCompliance[];
  },
): DashboardDocumentItem[] {
  let rows = items;
  if (multi.departments.length > 0) {
    const allowed = new Set(multi.departments.map(String));
    rows = rows.filter((row) => allowed.has(String(row.departmentId)));
  }
  if (multi.classifications.length > 0) {
    const allowed = new Set(multi.classifications.map(String));
    rows = rows.filter((row) =>
      row.classificationId != null && allowed.has(String(row.classificationId)),
    );
  }
  if (multi.types.length > 0) {
    const allowed = new Set(multi.types.map(String));
    rows = rows.filter((row) => allowed.has(String(row.documentType)));
  }
  if (multi.statuses.length > 0) {
    const allowed = new Set(multi.statuses.map(String));
    rows = rows.filter((row) => allowed.has(String(row.reviewCompliance)));
  }
  return rows;
}

/** Rebuild KPI / donut / department / upcoming slices from a filtered item set. */
export function aggregateDashboardItems(
  items: DashboardDocumentItem[],
  base: Pick<ComplianceDashboard, "asOf" | "dueSoonDays" | "completionTrend">,
): ComplianceDashboard {
  const counts: Record<string, number> = {
    current: 0,
    due_soon: 0,
    overdue: 0,
    unscheduled: 0,
  };
  let awaitingApproval = 0;
  let awaitingAssignment = 0;
  const deptBuckets = new Map<
    number,
    {
      departmentId: number;
      code: string;
      name: string;
      current: number;
      dueSoon: number;
      overdue: number;
      unscheduled: number;
    }
  >();
  const upcoming = new Map<string, { year: number; month: number; label: string; count: number }>();

  for (const item of items) {
    const code = String(item.reviewCompliance);
    if (code in counts) counts[code] += 1;
    if (item.openReviewStatus === "pending_approval") awaitingApproval += 1;
    if (!item.openReviewId) awaitingAssignment += 1;

    const bucket = deptBuckets.get(item.departmentId) ?? {
      departmentId: item.departmentId,
      code: item.departmentCode,
      name: item.departmentName,
      current: 0,
      dueSoon: 0,
      overdue: 0,
      unscheduled: 0,
    };
    if (code === "current") bucket.current += 1;
    else if (code === "due_soon") bucket.dueSoon += 1;
    else if (code === "overdue") bucket.overdue += 1;
    else if (code === "unscheduled") bucket.unscheduled += 1;
    deptBuckets.set(item.departmentId, bucket);

    if (item.dueNext) {
      const [yearText, monthText] = item.dueNext.split("-");
      const year = Number(yearText);
      const month = Number(monthText);
      if (year && month) {
        const key = `${year}-${month}`;
        const label = new Date(year, month - 1, 1).toLocaleString("en-US", {
          month: "short",
          year: "numeric",
        });
        const row = upcoming.get(key) ?? { year, month, label, count: 0 };
        row.count += 1;
        upcoming.set(key, row);
      }
    }
  }

  const totalActive = items.length;
  const compliance = COMPLIANCE_ORDER.map((code) => ({
    code,
    label:
      code === "due_soon"
        ? "Due Soon"
        : code === "unscheduled"
          ? "Unscheduled"
          : code === "overdue"
            ? "Overdue"
            : "Current",
    count: counts[code] ?? 0,
    percent: totalActive > 0 ? Math.round(((counts[code] ?? 0) * 1000) / totalActive) / 10 : 0,
  }));

  return {
    asOf: base.asOf,
    dueSoonDays: base.dueSoonDays,
    kpis: {
      totalActive,
      current: counts.current,
      dueSoon: counts.due_soon,
      overdue: counts.overdue,
      unscheduled: counts.unscheduled,
      awaitingApproval,
      awaitingAssignment,
    },
    compliance,
    upcomingByMonth: [...upcoming.values()].sort(
      (a, b) => a.year - b.year || a.month - b.month,
    ),
    byDepartment: [...deptBuckets.values()]
      .map((row) => ({
        ...row,
        total: row.current + row.dueSoon + row.overdue + row.unscheduled,
      }))
      .sort((a, b) => a.code.localeCompare(b.code)),
    completionTrend: base.completionTrend,
    items,
  };
}

function complianceTone(code: string): "danger" | "warning" | "success" | "neutral" {
  if (code === "overdue") return "danger";
  if (code === "due_soon") return "warning";
  if (code === "current") return "success";
  return "neutral";
}

function workflowTone(status: string | null): "info" | "warning" | "success" | "neutral" {
  if (!status) return "neutral";
  if (status === "completed") return "success";
  if (status === "changes_required" || status === "pending_approval") return "warning";
  if (status === "ready_for_signoff") return "info";
  return "info";
}

function monthKey(year: number, month: number): string {
  return `${year}-${String(month).padStart(2, "0")}`;
}

function daysLabel(item: DashboardDocumentItem): string {
  if (item.reviewCompliance === "unscheduled") return "—";
  if (item.daysOverdue && item.daysOverdue > 0) return `${item.daysOverdue}d overdue`;
  if (item.daysUntilDue === 0) return "Due today";
  if (item.daysUntilDue != null && item.daysUntilDue > 0) {
    return `${item.daysUntilDue}d remaining`;
  }
  return "—";
}

function truncateText(value: string, max = 56): string {
  if (value.length <= max) return value;
  return `${value.slice(0, max - 1)}…`;
}

function queryActive(query: ComplianceDashboardQuery): boolean {
  return (
    Boolean(query.q?.trim()) ||
    Boolean(query.departmentId) ||
    Boolean(query.classificationId) ||
    Boolean(query.documentType) ||
    (query.reviewStatus != null && query.reviewStatus !== "all") ||
    Boolean(query.awaitingApproval) ||
    Boolean(query.awaitingAssignment) ||
    Boolean(query.assignedReviewerUserId) ||
    Boolean(query.dueMonth) ||
    Boolean(query.completedMonth)
  );
}

/** Overdue, due soon, or any open review that still needs action. */
function isActionableItem(item: DashboardDocumentItem): boolean {
  if (item.reviewCompliance === "overdue" || item.reviewCompliance === "due_soon") {
    return true;
  }
  return Boolean(item.openReviewId && item.openReviewStatus && item.openReviewStatus !== "completed");
}

function listAlreadyScoped(query: ComplianceDashboardQuery): boolean {
  return (
    (query.reviewStatus != null && query.reviewStatus !== "all") ||
    Boolean(query.awaitingApproval) ||
    Boolean(query.awaitingAssignment) ||
    Boolean(query.assignedReviewerUserId) ||
    Boolean(query.dueMonth) ||
    Boolean(query.completedMonth)
  );
}

export function DocumentsOverviewPage({
  title,
  description,
  workspace = "all",
}: {
  title: string;
  description?: string;
  workspace?: DocumentsWorkspace;
}) {
  const { has } = usePermissions();
  const canManageReviews = has("documentControl.manageReviews");
  const canReview = has("documentControl.review");
  const canApprove = has("documentControl.approve");
  const showManage = canManageReviews || canReview || canApprove;
  const departmentScope = workspaceToDepartmentScope(workspace);
  const paths = workspacePaths(workspace);
  const isProduction = workspace === "production";
  const isQms = workspace === "departments";

  const [draftQ, setDraftQ] = useState("");
  const [filters, setFilters] = useState<ComplianceDashboardQuery>(EMPTY_QUERY);
  const [viewAll, setViewAll] = useState(false);
  const [multiDepartments, setMultiDepartments] = useState<string[]>([]);
  const [multiClassifications, setMultiClassifications] = useState<string[]>([]);
  const [multiTypes, setMultiTypes] = useState<string[]>([]);
  const [multiStatuses, setMultiStatuses] = useState<ReviewCompliance[]>([]);
  const deferredQ = useDeferredValue(filters.q ?? "");

  const departments = useQuery({
    queryKey: ["documents", "departments", "reference"],
    queryFn: fetchDepartmentReference,
  });
  const classifications = useQuery({
    queryKey: ["documents", "classifications", "reference"],
    queryFn: fetchClassificationReference,
  });
  const documentTypes = useQuery({
    queryKey: ["documents", "document-types"],
    queryFn: fetchDocumentTypes,
  });
  const reviewers = useQuery({
    queryKey: ["documents", "reviewers", "dashboard"],
    queryFn: ({ signal }) => fetchEligibleReviewers("", signal),
    staleTime: 60_000,
  });

  const scopedDepartmentOptions = useMemo(() => {
    const rows = departments.data?.departments ?? [];
    if (isProduction) return rows.filter((d) => d.code === PRODUCTION_DEPARTMENT_CODE);
    if (isQms) return rows.filter((d) => d.code !== PRODUCTION_DEPARTMENT_CODE);
    return rows;
  }, [departments.data?.departments, isProduction, isQms]);

  const dashboardQuery = useMemo((): ComplianceDashboardQuery => {
    const reviewStatus: ReviewCompliance | "all" =
      multiStatuses.length === 1 ? multiStatuses[0] : "all";
    return {
      ...filters,
      q: deferredQ,
      departmentScope,
      // Exactly one selected value → server param. Zero or many → omit (client aggregate).
      departmentId: multiDepartments.length === 1 ? multiDepartments[0] : "",
      classificationId: multiClassifications.length === 1 ? multiClassifications[0] : "",
      documentType: multiTypes.length === 1 ? multiTypes[0] : "",
      reviewStatus,
    };
  },
    [
      filters,
      deferredQ,
      departmentScope,
      multiDepartments,
      multiClassifications,
      multiTypes,
      multiStatuses,
    ],
  );

  const dashboard = useQuery({
    queryKey: ["documents", "dashboard", workspace, dashboardQuery],
    queryFn: ({ signal }) => fetchComplianceDashboard(dashboardQuery, signal),
  });

  const multiActive =
    multiDepartments.length > 0 ||
    multiClassifications.length > 0 ||
    multiTypes.length > 0 ||
    multiStatuses.length > 0;

  const multiNeedsClientAggregate =
    multiDepartments.length > 1 ||
    multiClassifications.length > 1 ||
    multiTypes.length > 1 ||
    multiStatuses.length > 1;

  const data = useMemo(() => {
    if (!dashboard.data) return undefined;
    if (!multiNeedsClientAggregate) return dashboard.data;
    const filteredItems = applyDashboardMultiFilters(dashboard.data.items, {
      departments: multiDepartments,
      classifications: multiClassifications,
      types: multiTypes,
      statuses: multiStatuses,
    });
    return aggregateDashboardItems(filteredItems, dashboard.data);
  }, [
    dashboard.data,
    multiNeedsClientAggregate,
    multiDepartments,
    multiClassifications,
    multiTypes,
    multiStatuses,
  ]);

  const loading = dashboard.isPending && !dashboard.isError;
  const filtered = queryActive(filters) || multiActive;

  const setFilter = (patch: Partial<ComplianceDashboardQuery>) =>
    setFilters((current) => ({ ...current, ...patch }));

  const clearFilters = () => {
    setDraftQ("");
    setFilters(EMPTY_QUERY);
    setMultiDepartments([]);
    setMultiClassifications([]);
    setMultiTypes([]);
    setMultiStatuses([]);
    setViewAll(false);
  };

  const toggleCompliance = (code: ReviewCompliance | "all") => {
    setViewAll(false);
    setMultiStatuses((current) =>
      code === "all" ? [] : current.includes(code) ? current.filter((c) => c !== code) : [code],
    );
    setFilter({
      reviewStatus: filters.reviewStatus === code ? "all" : code,
      awaitingApproval: false,
      awaitingAssignment: false,
      dueMonth: "",
      completedMonth: "",
    });
  };

  const listItems = useMemo(() => {
    const rows = data?.items ?? [];
    if (viewAll || listAlreadyScoped(filters) || multiNeedsClientAggregate) return rows;
    // Single multi selections are already applied server-side; still honor actionable default.
    return rows.filter(isActionableItem);
  }, [data?.items, filters, viewAll, multiNeedsClientAggregate]);

  const mondayPlanning = useMemo(() => {
    if (!isProduction || !data) return null;
    const rows = data.items;
    return {
      overdue: rows.filter((row) => row.reviewCompliance === "overdue"),
      upcoming: rows.filter(
        (row) => row.reviewCompliance === "due_soon" || row.reviewCompliance === "current",
      ),
      unassigned: rows.filter((row) => !row.openReviewId),
    };
  }, [isProduction, data]);

  const columns = useMemo<DataTableColumn<DashboardDocumentItem>[]>(
    () => [
      {
        accessorKey: "documentNumber",
        header: "Document #",
        cell: ({ row }) => (
          <span
            className="block max-w-[9rem] truncate font-mono text-xs font-medium"
            title={row.original.documentNumber}
          >
            {row.original.documentNumber}
          </span>
        ),
      },
      {
        accessorKey: "title",
        header: "Title",
        cell: ({ row }) => (
          <span className="block max-w-[16rem] truncate font-medium" title={row.original.title}>
            {truncateText(row.original.title)}
          </span>
        ),
      },
      {
        id: "department",
        header: "Department",
        cell: ({ row }) => (
          <span className="block max-w-[9rem] truncate" title={row.original.departmentName}>
            {row.original.departmentName}
          </span>
        ),
      },
      {
        id: "dueNext",
        header: "Next review",
        cell: ({ row }) => (
          <span className="whitespace-nowrap tabular-nums">{row.original.dueNext ?? "—"}</span>
        ),
      },
      {
        id: "days",
        header: "Days",
        cell: ({ row }) => (
          <span
            className={cn(
              "whitespace-nowrap tabular-nums text-sm",
              row.original.reviewCompliance === "overdue" && "font-medium text-destructive",
              row.original.reviewCompliance === "due_soon" && "font-medium text-amber-700",
            )}
          >
            {daysLabel(row.original)}
          </span>
        ),
      },
      {
        id: "schedule",
        header: "Review status",
        cell: ({ row }) => (
          <StatusBadge tone={complianceTone(row.original.reviewCompliance)}>
            {row.original.reviewComplianceLabel}
          </StatusBadge>
        ),
      },
      {
        id: "reviewer",
        header: "Assigned reviewer",
        cell: ({ row }) => (
          <span
            className="block max-w-[9rem] truncate"
            title={
              row.original.assignedReviewerName ??
              row.original.assignedReviewerUserId ??
              undefined
            }
          >
            {row.original.assignedReviewerName ??
              row.original.assignedReviewerUserId ??
              "—"}
          </span>
        ),
      },
      {
        id: "workflow",
        header: "Workflow status",
        cell: ({ row }) =>
          row.original.openReviewStatus ? (
            <StatusBadge tone={workflowTone(row.original.openReviewStatus)}>
              {row.original.openReviewStatusLabel}
            </StatusBadge>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
      {
        id: "actions",
        header: "Actions",
        enableSorting: false,
        cell: ({ row }) => {
          const item = row.original;
          if (!showManage) return <span className="text-muted-foreground">—</span>;
          if (item.openReviewId) {
            return (
              <Link
                href={`/documents/reviews/${item.openReviewId}`}
                className={cn(
                  buttonVariants({ size: "sm", variant: "default" }),
                  "whitespace-nowrap",
                )}
              >
                Manage Review
              </Link>
            );
          }
          if (canManageReviews) {
            return (
              <Link
                href={
                  item.departmentCode === "PROD"
                    ? "/documents/production/planning?start=1"
                    : "/documents/departments/reviews?start=1"
                }
                className={cn(
                  buttonVariants({ size: "sm", variant: "outline" }),
                  "whitespace-nowrap",
                )}
              >
                Start New Review
              </Link>
            );
          }
          return <span className="text-muted-foreground">—</span>;
        },
      },
    ],
    [canManageReviews, showManage],
  );

  const showingActionableDefault = !viewAll && !listAlreadyScoped(filters);

  const workspaceActions = (
    <span className="flex flex-wrap gap-2">
      {workspace === "all" ? (
        <>
          <Link
            href={workspacePaths("production").overview}
            className={cn(buttonVariants({ variant: "outline" }), "pointer-coarse:h-11")}
          >
            <ClipboardList />
            Production SOP Management
          </Link>
          <Link
            href={workspacePaths("departments").overview}
            className={cn(buttonVariants({ variant: "outline" }), "pointer-coarse:h-11")}
          >
            <ClipboardCheck />
            Quality Management System
          </Link>
        </>
      ) : (
        <>
          <Link
            href={paths.register}
            className={cn(buttonVariants({ variant: "outline" }), "pointer-coarse:h-11")}
          >
            <ClipboardList />
            {isProduction ? "SOP Register" : "Document Register"}
          </Link>
          <Link
            href={paths.assignments}
            className={cn(buttonVariants({ variant: "outline" }), "pointer-coarse:h-11")}
          >
            <ClipboardCheck />
            {isProduction ? "Review Assignments" : "Document Reviews"}
          </Link>
        </>
      )}
    </span>
  );

  return (
    <div className="space-y-5">
      {workspace === "all" ? (
        <PageHeader
          eyebrow="Document Control"
          title={title}
          description={description}
          actions={workspaceActions}
        />
      ) : (
        <DocumentsWorkspaceHeader
          workspace={workspace}
          page={title}
          description={description}
          actions={workspaceActions}
        />
      )}

      <FilterBar
        actions={
          <>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setFilter({ q: draftQ.trim() })}
            >
              Search
            </Button>
            {filtered || viewAll || multiActive ? (
              <Button type="button" variant="ghost" size="sm" onClick={clearFilters}>
                Clear Filters
              </Button>
            ) : null}
          </>
        }
      >
        <FilterInput
          label="Search"
          value={draftQ}
          placeholder="Document number or title"
          onChange={(event) => setDraftQ(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") setFilter({ q: draftQ.trim() });
          }}
        />
        {!isProduction ? (
          <FilterMultiSelect
            label="Department"
            values={multiDepartments}
            emptyLabel="All departments"
            onChange={(values) => {
              setMultiDepartments(values);
              setFilter({
                departmentId: values.length === 1 ? values[0] : "",
                completedMonth: "",
              });
            }}
            options={scopedDepartmentOptions.map((department) => ({
              value: String(department.id),
              label: department.name,
            }))}
          />
        ) : null}
        <FilterMultiSelect
          label="Classification"
          values={multiClassifications}
          emptyLabel="All classifications"
          onChange={(values) => {
            setMultiClassifications(values);
            setFilter({
              classificationId: values.length === 1 ? values[0] : "",
              completedMonth: "",
            });
          }}
          options={(classifications.data?.classifications ?? [])
            .filter((row) => row.active)
            .map((row) => ({
              value: String(row.id),
              label: `${row.code} — ${row.name}`,
            }))}
        />
        <FilterMultiSelect
          label="Document type"
          values={multiTypes}
          emptyLabel="All types"
          onChange={(values) => {
            setMultiTypes(values);
            setFilter({ documentType: values.length === 1 ? values[0] : "" });
          }}
          options={(documentTypes.data?.documentTypes ?? []).map((type) => ({
            value: type.code,
            label: type.name,
          }))}
        />
        <FilterMultiSelect
          label="Review status"
          values={multiStatuses}
          emptyLabel="All statuses"
          onChange={(values) => {
            setViewAll(false);
            setMultiStatuses(values as ReviewCompliance[]);
            setFilter({
              reviewStatus: values.length === 1 ? (values[0] as ReviewCompliance) : "all",
              awaitingApproval: false,
              awaitingAssignment: false,
            });
          }}
          options={[
            { value: "overdue", label: "Overdue" },
            { value: "due_soon", label: "Due soon" },
            { value: "current", label: "Current" },
            { value: "unscheduled", label: "Unscheduled" },
          ]}
        />
        {!isProduction ? (
          <FilterSelect
            label="Assigned reviewer"
            value={filters.assignedReviewerUserId ?? ""}
            placeholder={false}
            onChange={(event) => {
              setViewAll(false);
              setFilter({ assignedReviewerUserId: event.target.value });
            }}
            options={[
              { value: "", label: "All reviewers" },
              ...(reviewers.data?.reviewers ?? []).map((reviewer) => ({
                value: reviewer.id,
                label: reviewer.name,
              })),
            ]}
          />
        ) : null}
      </FilterBar>

      {dashboard.isError ? (
        <EmptyState
          icon={ClipboardList}
          title="Compliance dashboard could not be loaded"
          description={describeError(dashboard.error)}
          action={
            <Button variant="outline" size="sm" onClick={() => void dashboard.refetch()}>
              Retry
            </Button>
          }
        />
      ) : (
        <>
          <KpiRow
            data={data}
            loading={loading}
            filters={filters}
            workspace={workspace}
            onSelectTotal={() => {
              setViewAll(true);
              setMultiStatuses([]);
              setFilter({
                reviewStatus: "all",
                awaitingApproval: false,
                awaitingAssignment: false,
                dueMonth: "",
                completedMonth: "",
              });
            }}
            onSelectCompliance={toggleCompliance}
            onSelectAwaiting={() => {
              setViewAll(false);
              if (isProduction) {
                setFilter({
                  awaitingAssignment: !filters.awaitingAssignment,
                  awaitingApproval: false,
                  reviewStatus: "all",
                  dueMonth: "",
                  completedMonth: "",
                });
              } else {
                setFilter({
                  awaitingApproval: !filters.awaitingApproval,
                  awaitingAssignment: false,
                  reviewStatus: "all",
                  dueMonth: "",
                  completedMonth: "",
                });
              }
            }}
          />

          {mondayPlanning ? (
            <MondayPlanningSection
              overdue={mondayPlanning.overdue}
              upcoming={mondayPlanning.upcoming}
              unassigned={mondayPlanning.unassigned}
              planningHref={paths.planning}
              assignmentsHref={paths.assignments}
            />
          ) : null}

          <Charts
            data={data}
            loading={loading}
            filtered={filtered}
            onClearFilters={clearFilters}
            filters={filters}
            workspace={workspace}
            registerHref={paths.register}
            onCompliance={toggleCompliance}
            onDepartment={(departmentId) => {
              const id = String(departmentId);
              setMultiDepartments((current) =>
                current.length === 1 && current[0] === id ? [] : [id],
              );
              setFilter({
                departmentId: filters.departmentId === id ? "" : id,
              });
            }}
            onDueMonth={(key) => {
              setViewAll(false);
              setFilter({
                dueMonth: filters.dueMonth === key ? "" : key,
                awaitingApproval: false,
                awaitingAssignment: false,
                completedMonth: "",
              });
            }}
            onCompletedMonth={(key) => {
              setViewAll(false);
              setFilter({
                completedMonth: filters.completedMonth === key ? "" : key,
                awaitingApproval: false,
                awaitingAssignment: false,
                dueMonth: "",
              });
            }}
          />

          <section aria-labelledby="documents-actionable-heading" className="space-y-3">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 id="documents-actionable-heading" className="text-sm font-semibold">
                  {showingActionableDefault
                    ? "Reviews requiring attention"
                    : "Actionable review list"}
                </h2>
                <p className="text-xs text-muted-foreground">
                  {showingActionableDefault
                    ? "Default view: overdue, due soon, and open reviews that still need action. Schedule status and workflow status stay separate."
                    : "Active documents for the current filters. Sorted overdue first, then due soon, current, and unscheduled."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {data ? (
                  <span className="text-xs text-muted-foreground">
                    Showing {listItems.length} of {data.items.length} in this query
                    {data.kpis.totalActive !== data.items.length
                      ? ` · ${data.kpis.totalActive} active total`
                      : ""}
                  </span>
                ) : null}
                {dashboard.isFetching && !dashboard.isPending ? (
                  <StatusBadge tone="pending" pulse>
                    Updating
                  </StatusBadge>
                ) : null}
                {!viewAll ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setViewAll(true);
                      setFilter({
                        reviewStatus: "all",
                        awaitingApproval: false,
                        assignedReviewerUserId: "",
                        dueMonth: "",
                        completedMonth: "",
                      });
                    }}
                  >
                    View All
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setViewAll(false)}
                  >
                    Show requiring attention
                  </Button>
                )}
                <Link
                  href={paths.register}
                  className={cn(buttonVariants({ variant: "ghost", size: "sm" }))}
                >
                  {isProduction ? "SOP Register" : isQms ? "Document Register" : "Registers"}
                </Link>
                <Link
                  href={paths.assignments}
                  className={cn(buttonVariants({ variant: "ghost", size: "sm" }))}
                >
                  {isProduction ? "Assignments" : isQms ? "Reviews" : "Reviews"}
                </Link>
              </div>
            </div>
            {loading ? (
              <p className="py-6 text-sm text-muted-foreground">Loading actionable reviews…</p>
            ) : !data || listItems.length === 0 ? (
              <div className={cn(panelClassName, "p-6")}>
                <EmptyState
                  variant="plain"
                  icon={ClipboardCheck}
                  title="No documents in this view"
                  description={
                    filtered || showingActionableDefault
                      ? "Adjust filters, clear them, or use View All to see the full active set."
                      : "Active controlled documents will appear here."
                  }
                  action={
                    showingActionableDefault ? (
                      <Button type="button" variant="outline" size="sm" onClick={() => setViewAll(true)}>
                        View All
                      </Button>
                    ) : filtered ? (
                      <Button type="button" variant="outline" size="sm" onClick={clearFilters}>
                        Clear Filters
                      </Button>
                    ) : undefined
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <DataTable
                  columns={columns}
                  data={listItems}
                  enableSorting={false}
                  emptyState="No documents in this view."
                />
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function KpiRow({
  data,
  loading,
  filters,
  workspace,
  onSelectTotal,
  onSelectCompliance,
  onSelectAwaiting,
}: {
  data: ComplianceDashboard | undefined;
  loading: boolean;
  filters: ComplianceDashboardQuery;
  workspace: DocumentsWorkspace;
  onSelectTotal: () => void;
  onSelectCompliance: (code: ReviewCompliance | "all") => void;
  onSelectAwaiting: () => void;
}) {
  const k = data?.kpis;
  const isProduction = workspace === "production";
  const cards: {
    key: string;
    label: string;
    value: number | null;
    caption: string;
    icon: typeof ClipboardList;
    selected: boolean;
    onClick: () => void;
  }[] = [
    {
      key: "total",
      label: isProduction ? "Total Production SOPs" : "Total Active Documents",
      value: k?.totalActive ?? null,
      caption: data ? `As of ${data.asOf}` : "Active register rows",
      icon: ClipboardList,
      selected:
        !filters.awaitingApproval &&
        !filters.awaitingAssignment &&
        (filters.reviewStatus === "all" || !filters.reviewStatus) &&
        !filters.dueMonth &&
        !filters.completedMonth,
      onClick: onSelectTotal,
    },
    {
      key: "overdue",
      label: "Overdue",
      value: k?.overdue ?? null,
      caption: "Past due date, including in-progress reviews",
      icon: AlarmClock,
      selected: filters.reviewStatus === "overdue",
      onClick: () => onSelectCompliance("overdue"),
    },
    {
      key: "due_soon",
      label: "Due Within 30 Days",
      value: k?.dueSoon ?? null,
      caption: data ? `Due within ${data.dueSoonDays} days` : "Due soon window",
      icon: Hourglass,
      selected: filters.reviewStatus === "due_soon",
      onClick: () => onSelectCompliance("due_soon"),
    },
    {
      key: "current",
      label: "Current",
      value: k?.current ?? null,
      caption: "More than 30 days until due",
      icon: CheckCircle2,
      selected: filters.reviewStatus === "current",
      onClick: () => onSelectCompliance("current"),
    },
    {
      key: "unscheduled",
      label: "Unscheduled",
      value: k?.unscheduled ?? null,
      caption: "No next review date",
      icon: FileQuestion,
      selected: filters.reviewStatus === "unscheduled",
      onClick: () => onSelectCompliance("unscheduled"),
    },
    isProduction
      ? {
          key: "awaiting",
          label: "Awaiting Assignment",
          value: k?.awaitingAssignment ?? null,
          caption: "Active SOPs with no open review cycle",
          icon: CalendarClock,
          selected: Boolean(filters.awaitingAssignment),
          onClick: onSelectAwaiting,
        }
      : {
          key: "awaiting",
          label: "Awaiting Approval",
          value: k?.awaitingApproval ?? null,
          caption: "Open reviews pending secondary approval",
          icon: CalendarClock,
          selected: Boolean(filters.awaitingApproval),
          onClick: onSelectAwaiting,
        },
  ];

  return (
    <section
      aria-label="Compliance KPIs"
      className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6"
    >
      {cards.map((card) => (
        <button
          key={card.key}
          type="button"
          onClick={card.onClick}
          aria-pressed={card.selected}
          className={cn(
            "rounded-lg text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
            interactiveSurfaceClassName,
            card.selected && selectedSurfaceClassName,
          )}
        >
          <MetricCard
            label={card.label}
            value={card.value}
            caption={card.caption}
            icon={card.icon}
            emphasis
            loading={loading}
            className="h-full border-0 shadow-none"
            accent={false}
          />
        </button>
      ))}
    </section>
  );
}

function Charts({
  data,
  loading,
  filtered,
  onClearFilters,
  filters,
  workspace,
  registerHref,
  onCompliance,
  onDepartment,
  onDueMonth,
  onCompletedMonth,
}: {
  data: ComplianceDashboard | undefined;
  loading: boolean;
  filtered: boolean;
  onClearFilters: () => void;
  filters: ComplianceDashboardQuery;
  workspace: DocumentsWorkspace;
  registerHref: string;
  onCompliance: (code: ReviewCompliance) => void;
  onDepartment: (departmentId: number) => void;
  onDueMonth: (key: string) => void;
  onCompletedMonth: (key: string) => void;
}) {
  const isProduction = workspace === "production";
  const showByDepartment = !isProduction;
  const totalActive = data?.kpis.totalActive ?? 0;
  const emptyRegister = !loading && Boolean(data) && totalActive === 0;

  const donut = (data?.compliance ?? []).map((slice) => ({
    code: String(slice.code),
    name: slice.label,
    value: slice.count,
    // API already guards divide-by-zero; keep a finite percent for tooltips.
    percent: Number.isFinite(slice.percent) ? slice.percent : 0,
    color: COMPLIANCE_COLORS[slice.code] ?? undefined,
  }));
  const hasCompliance = donut.some((slice) => slice.value > 0);

  const departments = data?.byDepartment ?? [];
  const hasDepartmentData = departments.some((row) => row.total > 0);
  const deptCategories = hasDepartmentData ? departments.map((row) => row.code) : [];
  const deptSeries = hasDepartmentData
    ? [
        {
          name: "Current",
          stack: "compliance",
          color: COMPLIANCE_COLORS.current,
          values: departments.map((row) => row.current),
        },
        {
          name: "Due Soon",
          stack: "compliance",
          color: COMPLIANCE_COLORS.due_soon,
          values: departments.map((row) => row.dueSoon),
        },
        {
          name: "Overdue",
          stack: "compliance",
          color: COMPLIANCE_COLORS.overdue,
          values: departments.map((row) => row.overdue),
        },
        {
          name: "Unscheduled",
          stack: "compliance",
          color: COMPLIANCE_COLORS.unscheduled,
          values: departments.map((row) => row.unscheduled),
        },
      ]
    : [];

  const upcoming = data?.upcomingByMonth ?? [];
  const hasUpcoming = upcoming.some((row) => row.count > 0);
  const completion = data?.completionTrend ?? [];
  const hasCompletion = completion.some((row) => row.count > 0);

  const emptyAction = filtered ? (
    <Button type="button" variant="outline" size="sm" onClick={onClearFilters}>
      Clear Filters
    </Button>
  ) : (
    <Link href={registerHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
      Open register
    </Link>
  );

  const items = data?.items ?? [];
  const assignmentProgress = [
    {
      name: "Unassigned",
      count: items.filter((row) => !row.openReviewId).length,
      color: COMPLIANCE_COLORS.unscheduled,
    },
    {
      name: "In review",
      count: items.filter(
        (row) =>
          Boolean(row.openReviewId) &&
          row.openReviewStatus !== "pending_approval" &&
          row.openReviewStatus !== "ready_for_signoff",
      ).length,
      color: COMPLIANCE_COLORS.due_soon,
    },
    {
      name: "Ready / approval",
      count: items.filter(
        (row) =>
          row.openReviewStatus === "pending_approval" ||
          row.openReviewStatus === "ready_for_signoff",
      ).length,
      color: COMPLIANCE_COLORS.current,
    },
  ];
  const hasAssignmentProgress = isProduction && assignmentProgress.some((row) => row.count > 0);

  const noDocumentsTitle = filtered
    ? "No documents match these filters"
    : "No active controlled documents";
  const noDocumentsDescription = filtered
    ? "Clear filters or broaden the search to see compliance metrics."
    : "Add documents on the register to populate this chart.";

  return (
    <section aria-label="Compliance charts" className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <DonutChart
        title="Compliance Donut"
        description="Share of active documents by schedule status. Click a slice to filter the list."
        slices={hasCompliance ? donut : []}
        height={CHART_HEIGHT}
        loading={loading}
        emptyState={
          <EmptyState
            variant="plain"
            icon={ClipboardList}
            title={noDocumentsTitle}
            description={noDocumentsDescription}
            action={emptyAction}
            className="py-8"
          />
        }
        onSliceClick={(slice) => onCompliance(slice.code as ReviewCompliance)}
      />
      <BarChart
        title="Upcoming Reviews"
        description="Active documents with a next review date in the next 12 months. Click a month to filter."
        categories={hasUpcoming ? upcoming.map((row) => row.label) : []}
        series={
          hasUpcoming
            ? [
                {
                  name: "Reviews due",
                  color: filters.dueMonth ? "#1d4ed8" : "#2563eb",
                  values: upcoming.map((row) => row.count),
                },
              ]
            : []
        }
        height={CHART_HEIGHT}
        loading={loading}
        labelRotate={40}
        emptyState={
          <EmptyState
            variant="plain"
            icon={CalendarClock}
            title={
              emptyRegister
                ? noDocumentsTitle
                : "No upcoming reviews in the next 12 months"
            }
            description={
              emptyRegister
                ? noDocumentsDescription
                : "Scheduled next-review dates in the coming year will appear here."
            }
            action={emptyRegister ? emptyAction : undefined}
            className="py-8"
          />
        }
        onCategoryClick={(_label, index) => {
          const row = upcoming[index];
          if (row) onDueMonth(monthKey(row.year, row.month));
        }}
      />
      {showByDepartment ? (
        <BarChart
          title="Compliance by Department"
          description="Stacked schedule status by department. Click a department to filter. Totals reconcile to active documents."
          categories={deptCategories}
          series={deptSeries}
          height={CHART_HEIGHT}
          loading={loading}
          emptyState={
            <EmptyState
              variant="plain"
              icon={ClipboardList}
              title={noDocumentsTitle}
              description={
                filtered
                  ? "Clear filters to compare departments again."
                  : "Department compliance stacks appear once active documents are on the register."
              }
              action={emptyAction}
              className="py-8"
            />
          }
          onCategoryClick={(_label, index) => {
            const row = departments[index];
            if (row) onDepartment(row.departmentId);
          }}
        />
      ) : (
        <BarChart
          title="Review Assignment Progress"
          description="Production SOP review cycles: unassigned, in review, and ready for sign-off or approval."
          categories={hasAssignmentProgress ? assignmentProgress.map((row) => row.name) : []}
          series={
            hasAssignmentProgress
              ? [
                  {
                    name: "Documents",
                    color: "#1d4ed8",
                    values: assignmentProgress.map((row) => row.count),
                  },
                ]
              : []
          }
          height={CHART_HEIGHT}
          loading={loading}
          emptyState={
            <EmptyState
              variant="plain"
              icon={ClipboardCheck}
              title={noDocumentsTitle}
              description={
                emptyRegister
                  ? noDocumentsDescription
                  : "Assignment progress appears once Production SOPs are on the register."
              }
              action={emptyAction}
              className="py-8"
            />
          }
        />
      )}
      <BarChart
        title="Review Completion Trend"
        description="Completed review cycles by month from review records (not legacy completion dates)."
        categories={hasCompletion ? completion.map((row) => row.label) : []}
        series={
          hasCompletion
            ? [
                {
                  name: "Completed reviews",
                  color: "#0d9488",
                  values: completion.map((row) => row.count),
                },
              ]
            : []
        }
        height={CHART_HEIGHT}
        loading={loading}
        labelRotate={40}
        emptyState={
          <EmptyState
            variant="plain"
            icon={CheckCircle2}
            title={
              emptyRegister && filtered
                ? noDocumentsTitle
                : "No completed digital review cycles yet"
            }
            description={
              emptyRegister && filtered
                ? noDocumentsDescription
                : "Monthly completion trends populate as reviews are signed off and completed."
            }
            action={emptyRegister && filtered ? emptyAction : undefined}
            className="py-8"
          />
        }
        onCategoryClick={(_label, index) => {
          const row = completion[index];
          if (row) onCompletedMonth(monthKey(row.year, row.month));
        }}
      />
      {(filters.dueMonth ||
        filters.completedMonth ||
        filters.departmentId ||
        filters.classificationId) && (
        <p className="text-xs text-muted-foreground lg:col-span-2">
          Chart filters applied
          {filters.departmentId ? " · department" : ""}
          {filters.classificationId ? " · classification" : ""}
          {filters.dueMonth ? ` · due ${filters.dueMonth}` : ""}
          {filters.completedMonth ? ` · completed ${filters.completedMonth}` : ""}
          . Click the same segment again to clear, or use Clear Filters.
        </p>
      )}
    </section>
  );
}

function MondayPlanningSection({
  overdue,
  upcoming,
  unassigned,
  planningHref,
  assignmentsHref,
}: {
  overdue: DashboardDocumentItem[];
  upcoming: DashboardDocumentItem[];
  unassigned: DashboardDocumentItem[];
  planningHref: string;
  assignmentsHref: string;
}) {
  const groups: {
    key: string;
    title: string;
    description: string;
    items: DashboardDocumentItem[];
    href: string;
  }[] = [
    {
      key: "overdue",
      title: "Overdue",
      description: "Past due — prioritize this week.",
      items: overdue.slice(0, 8),
      href: planningHref,
    },
    {
      key: "upcoming",
      title: "Upcoming",
      description: "Due soon or still current for planning.",
      items: upcoming.slice(0, 8),
      href: planningHref,
    },
    {
      key: "unassigned",
      title: "Unassigned",
      description: "No open review cycle yet.",
      items: unassigned.slice(0, 8),
      href: assignmentsHref,
    },
  ];

  return (
    <section aria-label="Monday planning" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Monday planning</h2>
          <p className="text-xs text-muted-foreground">
            Overdue, upcoming, and unassigned Production SOP reviews for the planning cadence.
          </p>
        </div>
        <Link href={planningHref} className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
          Open review planning
        </Link>
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {groups.map((group) => (
          <div key={group.key} className={cn(panelClassName, "space-y-3 p-4")}>
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="text-sm font-semibold">{group.title}</h3>
              <span className="text-xs text-muted-foreground">{group.items.length}</span>
            </div>
            <p className="text-xs text-muted-foreground">{group.description}</p>
            {group.items.length === 0 ? (
              <p className="text-sm text-muted-foreground">None in this bucket.</p>
            ) : (
              <ul className="space-y-2">
                {group.items.map((item) => (
                  <li key={item.documentId} className="text-sm">
                    <span className="font-mono text-xs font-medium">{item.documentNumber}</span>
                    <span className="mt-0.5 block truncate text-muted-foreground" title={item.title}>
                      {truncateText(item.title)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <Link href={group.href} className={cn(buttonVariants({ variant: "ghost", size: "sm" }))}>
              View in workspace
            </Link>
          </div>
        ))}
      </div>
    </section>
  );
}
