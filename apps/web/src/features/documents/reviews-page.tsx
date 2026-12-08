"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { FilterBar, FilterInput, FilterSelect } from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
import { StatusBadge } from "@/components/common/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { TextField } from "@/features/admin/admin-shared";
import { usePermissions } from "@/features/auth/use-session";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  createDocumentReview,
  fetchDepartmentReference,
  fetchReviewTracker,
  type ReviewCompliance,
  type ReviewTrackerItem,
} from "./api";
import { ReviewerSelect } from "./reviewer-select";

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
}

function fieldError(error: unknown, field: string): string | null {
  return error instanceof ApiError && error.detail?.field === field
    ? ((error.detail.message as string | undefined) ?? null)
    : null;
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

type CreateDraft = {
  assignedReviewerUserId: string;
  dueDate: string;
};

export function DocumentsReviewsPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const { has } = usePermissions();
  const canManageReviews = has("documentControl.manageReviews");
  const queryClient = useQueryClient();

  const [draftQ, setDraftQ] = useState("");
  const [q, setQ] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [reviewCompliance, setReviewCompliance] = useState<ReviewCompliance | "all">("all");
  const [scheduling, setScheduling] = useState<ReviewTrackerItem | null>(null);
  const [createForm, setCreateForm] = useState<CreateDraft>({
    assignedReviewerUserId: "",
    dueDate: "",
  });
  const [formError, setFormError] = useState<unknown>(null);

  const departments = useQuery({
    queryKey: ["documents", "departments", "reference"],
    queryFn: fetchDepartmentReference,
  });

  const tracker = useQuery({
    queryKey: ["documents", "reviews", "tracker"],
    queryFn: fetchReviewTracker,
  });

  const create = useMutation({
    mutationFn: ({ documentId, body }: { documentId: number; body: CreateDraft }) =>
      createDocumentReview(documentId, {
        assignedReviewerUserId: body.assignedReviewerUserId.trim(),
        dueDate: body.dueDate || null,
      }),
    onSuccess: (review) => {
      toast("success", "Review scheduled");
      setScheduling(null);
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ["documents", "reviews"] });
      window.location.assign(`/documents/reviews/${review.id}`);
    },
    onError: (error) => setFormError(error),
  });

  const departmentByCode = useMemo(() => {
    const map = new Map<string, number>();
    for (const d of departments.data?.departments ?? []) {
      map.set(d.code, d.id);
    }
    return map;
  }, [departments.data?.departments]);

  const filtered = useMemo(() => {
    const items = tracker.data?.items ?? [];
    const needle = q.trim().toLowerCase();
    return items.filter((item) => {
      if (needle) {
        const hay = `${item.documentNumber} ${item.title}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      if (departmentId) {
        const id = departmentByCode.get(item.departmentCode);
        if (String(id) !== departmentId) return false;
      }
      if (reviewCompliance !== "all" && item.reviewCompliance !== reviewCompliance) return false;
      return true;
    });
  }, [tracker.data?.items, q, departmentId, reviewCompliance, departmentByCode]);

  const columns = useMemo<DataTableColumn<ReviewTrackerItem>[]>(
    () => [
      {
        accessorKey: "documentNumber",
        header: "Document Number",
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
        id: "nextDue",
        header: "Next due",
        cell: ({ row }) => row.original.dueNext ?? "—",
      },
      {
        id: "scheduleStatus",
        header: "Schedule status",
        cell: ({ row }) => (
          <StatusBadge tone={complianceTone(row.original.reviewCompliance)}>
            {row.original.reviewComplianceLabel}
          </StatusBadge>
        ),
      },
      {
        id: "assignedReviewer",
        header: "Assigned reviewer",
        cell: ({ row }) =>
          row.original.assignedReviewerName ?? row.original.assignedReviewerUserId ?? "—",
      },
      {
        id: "workflowStatus",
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
          return (
            <span className="flex flex-wrap gap-1">
              {item.sharepointUrl ? (
                <a
                  href={item.sharepointUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}
                >
                  <ExternalLink className="size-3.5" />
                  Open Document
                </a>
              ) : null}
              {item.openReviewId ? (
                <Link
                  href={`/documents/reviews/${item.openReviewId}`}
                  className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}
                >
                  Manage Review
                </Link>
              ) : canManageReviews ? (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setScheduling(item);
                    setCreateForm({
                      assignedReviewerUserId: "",
                      dueDate: item.dueNext ?? "",
                    });
                    setFormError(null);
                  }}
                >
                  Manage Review
                </Button>
              ) : null}
            </span>
          );
        },
      },
    ],
    [canManageReviews],
  );

  const clearFilters = () => {
    setDraftQ("");
    setQ("");
    setDepartmentId("");
    setReviewCompliance("all");
  };

  const filtersActive = Boolean(q) || Boolean(departmentId) || reviewCompliance !== "all";

  const departmentOptions = [
    { value: "", label: "All departments" },
    ...(departments.data?.departments.map((d) => ({
      value: String(d.id),
      label: d.name,
    })) ?? []),
  ];

  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Document Control" title={title} description={description} />

      <FilterBar
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => setQ(draftQ.trim())}>
              Search
            </Button>
            {filtersActive && (
              <Button variant="ghost" size="sm" onClick={clearFilters}>
                Clear Filters
              </Button>
            )}
          </>
        }
      >
        <FilterInput
          label="Search"
          value={draftQ}
          placeholder="Number or title"
          onChange={(e) => setDraftQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") setQ(draftQ.trim());
          }}
        />
        <FilterSelect
          label="Department"
          value={departmentId}
          options={departmentOptions}
          placeholder={false}
          onChange={(e) => setDepartmentId(e.target.value)}
        />
        <FilterSelect
          label="Schedule status"
          value={reviewCompliance}
          options={[
            { value: "all", label: "All" },
            { value: "overdue", label: "Overdue" },
            { value: "due_soon", label: "Due Soon" },
            { value: "current", label: "Current" },
            { value: "unscheduled", label: "Unscheduled" },
          ]}
          placeholder={false}
          onChange={(e) => setReviewCompliance(e.target.value as ReviewCompliance | "all")}
        />
      </FilterBar>

      {tracker.isError ? (
        <EmptyState
          icon={ClipboardCheck}
          title="Review tracker could not be loaded"
          description={describeError(tracker.error)}
        />
      ) : (
        <DataTable
          columns={columns}
          data={filtered}
          loading={tracker.isPending}
          enableSorting={false}
          caption="Document review tracker"
          emptyState={
            <EmptyState
              variant="plain"
              icon={ClipboardCheck}
              title="No documents match"
              description={
                filtersActive
                  ? "Try clearing filters or adjusting the search."
                  : "Active controlled documents will appear here when they are due for review."
              }
            />
          }
        />
      )}

      <Dialog
        open={scheduling !== null}
        onClose={() => {
          setScheduling(null);
          setFormError(null);
        }}
        title="Schedule review"
        description="Create an open review cycle for this document. Only active users with Document Control review permission can be assigned."
      >
        {scheduling && (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate({ documentId: scheduling.documentId, body: createForm });
            }}
          >
            <p className="text-sm text-muted-foreground">
              <span className="font-medium text-foreground">{scheduling.documentNumber}</span>
              {" — "}
              {scheduling.title}
            </p>
            <ReviewerSelect
              id="schedule-reviewer"
              value={createForm.assignedReviewerUserId}
              required
              hint="Search active users who can perform Document Control reviews."
              error={fieldError(formError, "assignedReviewerUserId")}
              onChange={(assignedReviewerUserId) =>
                setCreateForm({ ...createForm, assignedReviewerUserId })
              }
            />
            <TextField
              label="Review due date"
              type="date"
              value={createForm.dueDate}
              error={fieldError(formError, "dueDate")}
              onChange={(e) => setCreateForm({ ...createForm, dueDate: e.target.value })}
            />
            {formError != null &&
              !fieldError(formError, "assignedReviewerUserId") &&
              !fieldError(formError, "dueDate") && (
                <p role="alert" className="text-sm text-destructive">
                  {describeError(formError)}
                </p>
              )}
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" onClick={() => setScheduling(null)}>
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={create.isPending || !createForm.assignedReviewerUserId.trim()}
              >
                Schedule Review
              </Button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}