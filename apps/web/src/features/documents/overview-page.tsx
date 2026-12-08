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
import { FilterBar, FilterInput, FilterSelect } from "@/components/common/filter-bar";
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
  fetchComplianceDashboard,
  fetchDepartmentReference,
  fetchDocumentTypes,
  type ComplianceDashboard,
  type ComplianceDashboardQuery,
  type DashboardDocumentItem,
  type ReviewCompliance,
} from "./api";

const CHART_HEIGHT = 280;

const COMPLIANCE_COLORS: Record<string, string> = {
  current: "#059669",
  due_soon: "#d97706",
  overdue: "#dc2626",
  unscheduled: "#64748b",
};

const EMPTY_QUERY: ComplianceDashboardQuery = {
  q: "",
  departmentId: "",
  documentType: "",
  reviewStatus: "all",
  awaitingApproval: false,
  dueMonth: "",
  completedMonth: "",
};

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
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

function queryActive(query: ComplianceDashboardQuery): boolean {
  return (
    Boolean(query.q?.trim()) ||
    Boolean(query.departmentId) ||
    Boolean(query.documentType) ||
    (query.reviewStatus != null && query.reviewStatus !== "all") ||
    Boolean(query.awaitingApproval) ||
    Boolean(query.dueMonth) ||
    Boolean(query.completedMonth)
  );
}

export function DocumentsOverviewPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const { has } = usePermissions();
  const canManageReviews = has("documentControl.manageReviews");
  const canReview = has("documentControl.review");
  const canApprove = has("documentControl.approve");
  const showManage = canManageReviews || canReview || canApprove;

  const [draftQ, setDraftQ] = useState("");
  const [filters, setFilters] = useState<ComplianceDashboardQuery>(EMPTY_QUERY);
  const deferredQ = useDeferredValue(filters.q ?? "");

  const departments = useQuery({
    queryKey: ["documents", "departments", "reference"],
    queryFn: fetchDepartmentReference,
  });
  const documentTypes = useQuery({
    queryKey: ["documents", "document-types"],
    queryFn: fetchDocumentTypes,
  });

  const dashboardQuery = useMemo(
    () => ({ ...filters, q: deferredQ }),
    [filters, deferredQ],
  );

  const dashboard = useQuery({
    queryKey: ["documents", "dashboard", dashboardQuery],
    queryFn: ({ signal }) => fetchComplianceDashboard(dashboardQuery, signal),
  });

  const data = dashboard.data;
  const loading = dashboard.isPending && !dashboard.isError;
  const filtered = queryActive(filters);

  const setFilter = (patch: Partial<ComplianceDashboardQuery>) =>
    setFilters((current) => ({ ...current, ...patch }));

  const clearFilters = () => {
    setDraftQ("");
    setFilters(EMPTY_QUERY);
  };

  const toggleCompliance = (code: ReviewCompliance | "all") => {
    setFilter({
      reviewStatus: filters.reviewStatus === code ? "all" : code,
      awaitingApproval: false,
      dueMonth: "",
      completedMonth: "",
    });
  };

  const columns = useMemo<DataTableColumn<DashboardDocumentItem>[]>(
    () => [
      {
        accessorKey: "documentNumber",
        header: "Document #",
        cell: ({ row }) => (
          <span className="font-mono text-xs font-medium">{row.original.documentNumber}</span>
        ),
      },
      {
        accessorKey: "title",
        header: "Title",
        cell: ({ row }) => <span className="font-medium">{row.original.title}</span>,
      },
      {
        id: "department",
        header: "Department",
        cell: ({ row }) => row.original.departmentName,
      },
      {
        id: "dueNext",
        header: "Next review",
        cell: ({ row }) => row.original.dueNext ?? "—",
      },
      {
        id: "days",
        header: "Days",
        cell: ({ row }) => (
          <span className="tabular-nums text-sm">{daysLabel(row.original)}</span>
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
        cell: ({ row }) =>
          row.original.assignedReviewerName ?? row.original.assignedReviewerUserId ?? "—",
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
                className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}
              >
                Manage Review
              </Link>
            );
          }
          if (canManageReviews) {
            return (
              <Link
                href="/documents/reviews"
                className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}
              >
                Schedule Review
              </Link>
            );
          }
          return <span className="text-muted-foreground">—</span>;
        },
      },
    ],
    [canManageReviews, showManage],
  );

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Document Control"
        title={title}
        description={description}
        actions={
          <span className="flex flex-wrap gap-2">
            <Link
              href="/documents/register"
              className={cn(buttonVariants({ variant: "outline" }), "pointer-coarse:h-11")}
            >
              <ClipboardList />
              Register
            </Link>
            <Link
              href="/documents/reviews"
              className={cn(buttonVariants({ variant: "outline" }), "pointer-coarse:h-11")}
            >
              <ClipboardCheck />
              Reviews
            </Link>
          </span>
        }
      />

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
            {filtered ? (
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
        <FilterSelect
          label="Department"
          value={filters.departmentId ?? ""}
          placeholder={false}
          onChange={(event) =>
            setFilter({
              departmentId: event.target.value,
              completedMonth: "",
            })
          }
          options={[
            { value: "", label: "All departments" },
            ...(departments.data?.departments ?? []).map((department) => ({
              value: String(department.id),
              label: department.name,
            })),
          ]}
        />
        <FilterSelect
          label="Document type"
          value={filters.documentType ?? ""}
          placeholder={false}
          onChange={(event) => setFilter({ documentType: event.target.value })}
          options={[
            { value: "", label: "All types" },
            ...(documentTypes.data?.documentTypes ?? []).map((type) => ({
              value: type.code,
              label: type.name,
            })),
          ]}
        />
        <FilterSelect
          label="Review status"
          value={filters.reviewStatus ?? "all"}
          placeholder={false}
          onChange={(event) =>
            setFilter({
              reviewStatus: event.target.value as ReviewCompliance | "all",
              awaitingApproval: false,
            })
          }
          options={[
            { value: "all", label: "All statuses" },
            { value: "overdue", label: "Overdue" },
            { value: "due_soon", label: "Due soon" },
            { value: "current", label: "Current" },
            { value: "unscheduled", label: "Unscheduled" },
          ]}
        />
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
            onSelectTotal={() =>
              setFilter({
                reviewStatus: "all",
                awaitingApproval: false,
                dueMonth: "",
                completedMonth: "",
              })
            }
            onSelectCompliance={toggleCompliance}
            onSelectAwaiting={() =>
              setFilter({
                awaitingApproval: !filters.awaitingApproval,
                reviewStatus: "all",
                dueMonth: "",
                completedMonth: "",
              })
            }
          />

          {!loading && data && data.kpis.totalActive === 0 ? (
            <EmptyState
              icon={ClipboardList}
              title={filtered ? "No documents match these filters" : "No active controlled documents"}
              description={
                filtered
                  ? "Clear filters or broaden the search to see compliance metrics."
                  : "Add documents on the register to populate compliance KPIs and charts."
              }
              action={
                filtered ? (
                  <Button variant="outline" size="sm" onClick={clearFilters}>
                    Clear Filters
                  </Button>
                ) : (
                  <Link href="/documents/register" className={buttonVariants({ variant: "outline" })}>
                    Open register
                  </Link>
                )
              }
            />
          ) : (
            <Charts
              data={data}
              loading={loading}
              filters={filters}
              onCompliance={toggleCompliance}
              onDepartment={(departmentId) =>
                setFilter({
                  departmentId:
                    filters.departmentId === String(departmentId) ? "" : String(departmentId),
                })
              }
              onDueMonth={(key) =>
                setFilter({
                  dueMonth: filters.dueMonth === key ? "" : key,
                  awaitingApproval: false,
                  completedMonth: "",
                })
              }
              onCompletedMonth={(key) =>
                setFilter({
                  completedMonth: filters.completedMonth === key ? "" : key,
                  awaitingApproval: false,
                  dueMonth: "",
                })
              }
            />
          )}

          <section aria-labelledby="documents-actionable-heading" className="space-y-3">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 id="documents-actionable-heading" className="text-sm font-semibold">
                  Actionable review list
                </h2>
                <p className="text-xs text-muted-foreground">
                  Active documents only. Schedule status and workflow status are shown separately.
                  Sorted overdue first, then due soon, current, and unscheduled.
                </p>
              </div>
              {dashboard.isFetching && !dashboard.isPending ? (
                <StatusBadge tone="pending" pulse>
                  Updating
                </StatusBadge>
              ) : null}
            </div>
            {loading ? (
              <p className="py-6 text-sm text-muted-foreground">Loading actionable reviews…</p>
            ) : !data || data.items.length === 0 ? (
              <div className={cn(panelClassName, "p-6")}>
                <EmptyState
                  variant="plain"
                  icon={ClipboardCheck}
                  title="No documents in this view"
                  description={
                    filtered
                      ? "Adjust or clear filters to see matching documents."
                      : "Active controlled documents will appear here."
                  }
                />
              </div>
            ) : (
              <DataTable
                columns={columns}
                data={data.items}
                enableSorting={false}
                emptyState="No documents in this view."
              />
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
  onSelectTotal,
  onSelectCompliance,
  onSelectAwaiting,
}: {
  data: ComplianceDashboard | undefined;
  loading: boolean;
  filters: ComplianceDashboardQuery;
  onSelectTotal: () => void;
  onSelectCompliance: (code: ReviewCompliance | "all") => void;
  onSelectAwaiting: () => void;
}) {
  const k = data?.kpis;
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
      label: "Total Active Documents",
      value: k?.totalActive ?? null,
      caption: data ? `As of ${data.asOf}` : "Active register rows",
      icon: ClipboardList,
      selected:
        !filters.awaitingApproval &&
        (filters.reviewStatus === "all" || !filters.reviewStatus) &&
        !filters.dueMonth &&
        !filters.completedMonth,
      onClick: onSelectTotal,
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
      key: "due_soon",
      label: "Due Within 30 Days",
      value: k?.dueSoon ?? null,
      caption: data ? `Due within ${data.dueSoonDays} days` : "Due soon window",
      icon: Hourglass,
      selected: filters.reviewStatus === "due_soon",
      onClick: () => onSelectCompliance("due_soon"),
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
      key: "unscheduled",
      label: "Unscheduled",
      value: k?.unscheduled ?? null,
      caption: "No next review date",
      icon: FileQuestion,
      selected: filters.reviewStatus === "unscheduled",
      onClick: () => onSelectCompliance("unscheduled"),
    },
    {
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
    <section aria-label="Compliance KPIs" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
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
  filters,
  onCompliance,
  onDepartment,
  onDueMonth,
  onCompletedMonth,
}: {
  data: ComplianceDashboard | undefined;
  loading: boolean;
  filters: ComplianceDashboardQuery;
  onCompliance: (code: ReviewCompliance) => void;
  onDepartment: (departmentId: number) => void;
  onDueMonth: (key: string) => void;
  onCompletedMonth: (key: string) => void;
}) {
  const donut = (data?.compliance ?? []).map((slice) => ({
    code: String(slice.code),
    name: slice.label,
    value: slice.count,
    percent: slice.percent,
    color: COMPLIANCE_COLORS[slice.code] ?? undefined,
  }));

  const departments = data?.byDepartment ?? [];
  const deptCategories = departments.map((row) => row.code);
  const deptSeries = [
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
  ];

  const upcoming = data?.upcomingByMonth ?? [];
  const completion = data?.completionTrend ?? [];

  return (
    <section
      aria-label="Compliance charts"
      className="grid grid-cols-1 gap-4 min-[1440px]:grid-cols-2"
    >
      <DonutChart
        title="Compliance Donut"
        description="Share of active documents by schedule status."
        slices={donut}
        height={CHART_HEIGHT}
        loading={loading}
        onSliceClick={(slice) => onCompliance(slice.code as ReviewCompliance)}
      />
      <BarChart
        title="Upcoming Reviews"
        description="Active documents with a next review date in the next 12 months."
        categories={upcoming.map((row) => row.label)}
        series={[
          {
            name: "Reviews due",
            color: "#2563eb",
            values: upcoming.map((row) => row.count),
          },
        ]}
        height={CHART_HEIGHT}
        loading={loading}
        labelRotate={40}
        onCategoryClick={(_label, index) => {
          const row = upcoming[index];
          if (row) onDueMonth(monthKey(row.year, row.month));
        }}
      />
      <BarChart
        title="Compliance by Department"
        description="Stacked schedule status across all departments. Totals reconcile to active documents."
        categories={deptCategories}
        series={deptSeries}
        height={CHART_HEIGHT}
        loading={loading}
        onCategoryClick={(_label, index) => {
          const row = departments[index];
          if (row) onDepartment(row.departmentId);
        }}
      />
      <BarChart
        title="Review Completion Trend"
        description="Completed review cycles by month from review records (not legacy completion dates)."
        categories={completion.map((row) => row.label)}
        series={[
          {
            name: "Completed reviews",
            color: "#0d9488",
            values: completion.map((row) => row.count),
          },
        ]}
        height={CHART_HEIGHT}
        loading={loading}
        labelRotate={40}
        onCategoryClick={(_label, index) => {
          const row = completion[index];
          if (row) onCompletedMonth(monthKey(row.year, row.month));
        }}
      />
      {(filters.dueMonth || filters.completedMonth || filters.departmentId) && (
        <p className="text-xs text-muted-foreground min-[1440px]:col-span-2">
          Chart filters applied
          {filters.departmentId ? " · department" : ""}
          {filters.dueMonth ? ` · due ${filters.dueMonth}` : ""}
          {filters.completedMonth ? ` · completed ${filters.completedMonth}` : ""}
          . Click the same segment again to clear.
        </p>
      )}
    </section>
  );
}
