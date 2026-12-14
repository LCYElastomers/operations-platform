"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
import {
  FilterBar,
  FilterInput,
  FilterMultiSelect,
} from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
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
  fetchReviewEmployeeReference,
  fetchReviewGroupReference,
  fetchReviewTracker,
  type ReviewTrackerItem,
} from "./api";
import {
  DocumentListRow,
  DocumentListShell,
  DocumentListSkeleton,
  DocumentRowActions,
  DocumentWorkflowBadge,
} from "./document-list-shared";
import { ReviewerSelect } from "./reviewer-select";
import { DocumentsWorkspaceHeader } from "./workspace-header";
import {
  PRODUCTION_DEPARTMENT_CODE,
  workspacePaths,
  workspaceToDepartmentScope,
} from "./workspace";

/** Matches API EMPLOYEE_REVIEW_WINDOW_DAYS — document anniversary stays separate. */
const EMPLOYEE_REVIEW_WINDOW_DAYS = 14;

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

function defaultEmployeeDueIso(): string {
  const due = new Date();
  due.setDate(due.getDate() + EMPLOYEE_REVIEW_WINDOW_DAYS);
  const y = due.getFullYear();
  const m = String(due.getMonth() + 1).padStart(2, "0");
  const d = String(due.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

type CreateDraft = {
  documentId: string;
  assignedReviewerUserId: string;
  dueDate: string;
  groupIds: number[];
  employeeIds: number[];
};

const EMPTY_DRAFT: CreateDraft = {
  documentId: "",
  assignedReviewerUserId: "",
  dueDate: "",
  groupIds: [],
  employeeIds: [],
};

function AssigneeChecklist({
  items,
  selected,
  empty,
  onToggle,
}: {
  items: { id: number; title: string; detail: string }[];
  selected: number[];
  empty: string;
  onToggle: (id: number, checked: boolean) => void;
}) {
  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground">{empty}</p>;
  }
  return (
    <ul className="max-h-40 space-y-2 overflow-y-auto rounded-md border p-3">
      {items.map((item) => {
        const checked = selected.includes(item.id);
        return (
          <li key={item.id}>
            <label className="flex cursor-pointer items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={checked}
                onChange={() => onToggle(item.id, checked)}
              />
              <span>
                <span className="font-medium">{item.title}</span>
                <span className="block text-xs text-muted-foreground">{item.detail}</span>
              </span>
            </label>
          </li>
        );
      })}
    </ul>
  );
}

export function DocumentsReviewsPage({
  title,
  description,
  workspace = "all",
  mode = "tracker",
  enableGroupAssignment = true,
}: {
  title: string;
  description?: string;
  workspace?: "all" | "production" | "departments";
  /** planning = schedule focus; assignments = open reviews; tracker = full. */
  mode?: "tracker" | "planning" | "assignments";
  /** Production shift/group assignment on create (optional for department workspace). */
  enableGroupAssignment?: boolean;
}) {
  const { has } = usePermissions();
  const canManageReviews = has("documentControl.manageReviews");
  const queryClient = useQueryClient();
  const router = useRouter();
  const searchParams = useSearchParams();
  const departmentScope = workspaceToDepartmentScope(workspace);
  const paths = workspacePaths(workspace);

  const [draftQ, setDraftQ] = useState("");
  const [q, setQ] = useState("");
  const [multiDepartments, setMultiDepartments] = useState<string[]>([]);
  const [multiReviewStatuses, setMultiReviewStatuses] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [createForm, setCreateForm] = useState<CreateDraft>(EMPTY_DRAFT);
  const [formError, setFormError] = useState<unknown>(null);

  const departments = useQuery({
    queryKey: ["documents", "departments", "reference"],
    queryFn: fetchDepartmentReference,
  });

  const tracker = useQuery({
    queryKey: ["documents", "reviews", "tracker", departmentScope],
    queryFn: () => fetchReviewTracker({ departmentScope }),
  });

  const groups = useQuery({
    queryKey: ["documents", "review-groups", "reference"],
    queryFn: fetchReviewGroupReference,
    enabled: creating && canManageReviews && enableGroupAssignment,
  });

  const employees = useQuery({
    queryKey: ["documents", "review-employees", "reference"],
    queryFn: fetchReviewEmployeeReference,
    enabled: creating && canManageReviews && enableGroupAssignment,
  });

  const eligibleDocuments = useMemo(() => {
    return (tracker.data?.items ?? []).filter((item) => !item.openReviewId);
  }, [tracker.data?.items]);

  const openCreate = (item?: ReviewTrackerItem | null) => {
    setCreateForm({
      documentId: item ? String(item.documentId) : "",
      assignedReviewerUserId: "",
      dueDate: defaultEmployeeDueIso(),
      groupIds: [],
      employeeIds: [],
    });
    setFormError(null);
    setCreating(true);
  };

  // Deep-link: ?start=1 or ?documentId=123 on any workspace tracker/planning URL
  useEffect(() => {
    if (!canManageReviews || !tracker.data) return;
    const start = searchParams.get("start");
    const documentIdParam = searchParams.get("documentId");
    if (!start && !documentIdParam) return;
    const match = documentIdParam
      ? eligibleDocuments.find((item) => String(item.documentId) === documentIdParam)
      : null;
    openCreate(match ?? null);
    const basePath = mode === "planning" ? paths.planning : paths.assignments;
    router.replace(basePath, { scroll: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- open once when tracker loads
  }, [canManageReviews, tracker.data, searchParams]);

  const create = useMutation({
    mutationFn: (body: CreateDraft) =>
      createDocumentReview(Number(body.documentId), {
        assignedReviewerUserId: body.assignedReviewerUserId.trim(),
        dueDate: body.dueDate || null,
        groupIds: enableGroupAssignment ? body.groupIds : [],
        employeeIds: enableGroupAssignment ? body.employeeIds : [],
      }),
    onSuccess: (review) => {
      toast("success", "Review started");
      setCreating(false);
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ["documents", "reviews"] });
      // Preserve global review-detail bookmark URL.
      router.push(`/documents/reviews/${review.id}`);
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
    const allowedDepartments = new Set(multiDepartments.map(String));
    const allowedStatuses = new Set(multiReviewStatuses.map(String));
    return items.filter((item) => {
      if (mode === "assignments" && !item.openReviewId) return false;
      if (needle) {
        const hay = `${item.documentNumber} ${item.title}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      if (allowedDepartments.size > 0) {
        const id = departmentByCode.get(item.departmentCode);
        if (!allowedDepartments.has(String(id))) return false;
      }
      if (allowedStatuses.size > 0 && !allowedStatuses.has(String(item.reviewCompliance))) {
        return false;
      }
      return true;
    });
  }, [
    tracker.data?.items,
    q,
    multiDepartments,
    multiReviewStatuses,
    departmentByCode,
    mode,
  ]);

  const clearFilters = () => {
    setDraftQ("");
    setQ("");
    setMultiDepartments([]);
    setMultiReviewStatuses([]);
  };

  const filtersActive =
    Boolean(q) || multiDepartments.length > 0 || multiReviewStatuses.length > 0;

  const departmentOptions = (departments.data?.departments ?? [])
    .filter((d) => {
      if (workspace === "production") return d.code === PRODUCTION_DEPARTMENT_CODE;
      if (workspace === "departments") return d.code !== PRODUCTION_DEPARTMENT_CODE;
      return true;
    })
    .map((d) => ({
      value: String(d.id),
      label: d.name,
    }));

  function reviewRowSecondary(item: ReviewTrackerItem): string[] {
    const frequency =
      item.reviewFrequencyDays != null ? `Every ${item.reviewFrequencyDays} days` : null;
    const reviewer =
      item.assignedReviewerName ??
      (item.assignedReviewerUserId ? `Reviewer ${item.assignedReviewerUserId.slice(0, 8)}` : null);
    const assignmentDue = item.reviewDueDate ? `Assignment due ${item.reviewDueDate}` : null;
    const plantArea =
      workspace === "production" && item.departmentName
        ? `Plant area ${item.departmentName}`
        : null;
    return [item.documentType, plantArea, frequency, reviewer, assignmentDue].filter(
      Boolean,
    ) as string[];
  }

  function reviewRowDetail(item: ReviewTrackerItem): string | null {
    if (workspace !== "production") return null;
    // Tracker API does not yet expose group/completion counts; surface assignment window.
    if (item.openReviewId && item.reviewDueDate) {
      return `Employee review window due ${item.reviewDueDate} · completion tracked in Manage Review`;
    }
    if (!item.openReviewId) return "No open review cycle — ready for Monday planning";
    return null;
  }

  const selectedDocument = eligibleDocuments.find(
    (item) => String(item.documentId) === createForm.documentId,
  );

  const headerActions = canManageReviews ? (
    <Button className="pointer-coarse:h-11" onClick={() => openCreate()}>
      <Plus />
      Start New Review
    </Button>
  ) : undefined;

  return (
    <div className="space-y-5">
      {workspace === "all" ? (
        <PageHeader
          eyebrow="Document Control"
          title={title}
          description={description}
          actions={headerActions}
        />
      ) : (
        <DocumentsWorkspaceHeader
          workspace={workspace}
          page={title}
          description={description}
          actions={headerActions}
        />
      )}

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
        {departmentOptions.length > 0 ? (
          <FilterMultiSelect
            label="Department"
            values={multiDepartments}
            emptyLabel={
              workspace === "production"
                ? "Production"
                : workspace === "departments"
                  ? "All non-Production"
                  : "All departments"
            }
            options={departmentOptions}
            onChange={setMultiDepartments}
          />
        ) : null}
        <FilterMultiSelect
          label="Schedule status"
          values={multiReviewStatuses}
          emptyLabel="All statuses"
          options={[
            { value: "overdue", label: "Overdue" },
            { value: "due_soon", label: "Due Soon" },
            { value: "current", label: "Current" },
            { value: "unscheduled", label: "Unscheduled" },
          ]}
          onChange={setMultiReviewStatuses}
        />
      </FilterBar>

      {tracker.isError ? (
        <EmptyState
          icon={ClipboardCheck}
          title="Review tracker could not be loaded"
          description={describeError(tracker.error)}
        />
      ) : tracker.isPending ? (
        <DocumentListSkeleton />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={ClipboardCheck}
          title="No documents match"
          description={
            filtersActive
              ? "Try clearing filters or adjusting the search."
              : "Active controlled documents will appear here when they are due for review."
          }
        />
      ) : (
        <DocumentListShell
          countLabel={`${filtered.length} document${filtered.length === 1 ? "" : "s"}`}
          dueColumnLabel="Review due"
        >
          {filtered.map((item) => (
            <DocumentListRow
              key={item.documentId}
              documentNumber={item.documentNumber}
              title={item.title}
              departmentName={item.departmentName}
              dueNext={item.dueNext}
              dueLabel="Review due"
              scheduleCode={item.reviewCompliance}
              scheduleLabel={item.reviewComplianceLabel}
              secondary={reviewRowSecondary(item)}
              detailLine={reviewRowDetail(item)}
              badges={
                item.openReviewStatus ? (
                  <DocumentWorkflowBadge
                    status={item.openReviewStatus}
                    label={item.openReviewStatusLabel}
                  />
                ) : null
              }
              actions={
                <DocumentRowActions
                  sharepointUrl={item.sharepointUrl}
                  primary={
                    item.openReviewId ? (
                      <Link
                        href={`/documents/reviews/${item.openReviewId}`}
                        className={cn(
                          buttonVariants({ size: "sm", variant: "default" }),
                          "pointer-coarse:h-11",
                        )}
                      >
                        Manage Review
                      </Link>
                    ) : canManageReviews ? (
                      <Button
                        size="sm"
                        variant="outline"
                        className="pointer-coarse:h-11"
                        onClick={() => openCreate(item)}
                      >
                        Manage Review
                      </Button>
                    ) : null
                  }
                />
              }
            />
          ))}
        </DocumentListShell>
      )}

      <Dialog
        open={creating}
        onClose={() => {
          setCreating(false);
          setFormError(null);
        }}
        title="Start New Review"
        description="Create one open review cycle for a document. Assign shift groups and individuals for the employee review window (default 14 days). Document anniversary scheduling is unchanged."
      >
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (!createForm.documentId || !createForm.assignedReviewerUserId.trim()) return;
            create.mutate(createForm);
          }}
        >
          <label className="block space-y-1 text-sm">
            <span className="text-muted-foreground">Document</span>
            <select
              className="w-full rounded-md border border-border bg-background px-3 py-2"
              required
              value={createForm.documentId}
              onChange={(e) => setCreateForm({ ...createForm, documentId: e.target.value })}
            >
              <option value="">Select a document without an open review…</option>
              {eligibleDocuments.map((item) => (
                <option key={item.documentId} value={item.documentId}>
                  {item.documentNumber} — {item.title}
                </option>
              ))}
            </select>
            {selectedDocument ? (
              <span className="block text-xs text-muted-foreground">
                Schedule next due {selectedDocument.dueNext ?? "—"} ·{" "}
                {selectedDocument.reviewComplianceLabel}
              </span>
            ) : null}
            {fieldError(formError, "documentId") ? (
              <span className="block text-sm text-destructive">
                {fieldError(formError, "documentId")}
              </span>
            ) : null}
          </label>

          <ReviewerSelect
            id="start-review-signer"
            label="Final signer / assigned reviewer"
            value={createForm.assignedReviewerUserId}
            required
            hint="Only this person can start the guided workflow and complete final sign-off (unless reassigned)."
            error={fieldError(formError, "assignedReviewerUserId")}
            onChange={(assignedReviewerUserId) =>
              setCreateForm({ ...createForm, assignedReviewerUserId })
            }
          />

          <TextField
            label="Employee review due date"
            type="date"
            required
            value={createForm.dueDate}
            hint={`Defaults to ${EMPLOYEE_REVIEW_WINDOW_DAYS} days from today. Anniversary / next-due on the register is not changed.`}
            error={fieldError(formError, "dueDate")}
            onChange={(e) => setCreateForm({ ...createForm, dueDate: e.target.value })}
          />

          {enableGroupAssignment ? (
            <>
              <div className="space-y-2">
                <p className="text-sm font-medium">Shift groups</p>
                <p className="text-xs text-muted-foreground">
                  Example: A Reaction. Multiple groups are supported. Membership is snapshotted onto
                  the first review round.
                </p>
                {groups.isPending ? (
                  <p className="text-sm text-muted-foreground">Loading groups…</p>
                ) : (
                  <AssigneeChecklist
                    items={(groups.data?.groups ?? [])
                      .filter((group) => group.active)
                      .map((group) => ({
                        id: group.id,
                        title: group.name,
                        detail: `${group.code} · ${group.shiftLabel} · ${group.functionLabel}`,
                      }))}
                    selected={createForm.groupIds}
                    empty="No active review groups are available. Create groups under Assignment Groups first."
                    onToggle={(id, checked) =>
                      setCreateForm((current) => ({
                        ...current,
                        groupIds: checked
                          ? current.groupIds.filter((row) => row !== id)
                          : [...current.groupIds, id],
                      }))
                    }
                  />
                )}
                {fieldError(formError, "groupIds") ? (
                  <p className="text-sm text-destructive">{fieldError(formError, "groupIds")}</p>
                ) : null}
              </div>

              <div className="space-y-2">
                <p className="text-sm font-medium">Individual employees (optional)</p>
                {employees.isPending ? (
                  <p className="text-sm text-muted-foreground">Loading employees…</p>
                ) : (
                  <AssigneeChecklist
                    items={(employees.data?.employees ?? [])
                      .filter((employee) => employee.active)
                      .map((employee) => ({
                        id: employee.id,
                        title: employee.fullName,
                        detail: employee.employeeNumber ?? "No employee #",
                      }))}
                    selected={createForm.employeeIds}
                    empty="No active employees on the roster."
                    onToggle={(id, checked) =>
                      setCreateForm((current) => ({
                        ...current,
                        employeeIds: checked
                          ? current.employeeIds.filter((row) => row !== id)
                          : [...current.employeeIds, id],
                      }))
                    }
                  />
                )}
                {fieldError(formError, "employeeIds") ? (
                  <p className="text-sm text-destructive">{fieldError(formError, "employeeIds")}</p>
                ) : null}
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              Department document reviews use the standard assigned-reviewer workflow. Production
              shift/group assignments are not required here.
            </p>
          )}

          {formError != null &&
            !fieldError(formError, "assignedReviewerUserId") &&
            !fieldError(formError, "dueDate") &&
            !fieldError(formError, "documentId") &&
            !fieldError(formError, "groupIds") &&
            !fieldError(formError, "employeeIds") && (
              <p role="alert" className="text-sm text-destructive">
                {describeError(formError)}
              </p>
            )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setCreating(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                create.isPending ||
                !createForm.documentId ||
                !createForm.assignedReviewerUserId.trim() ||
                !createForm.dueDate
              }
            >
              {create.isPending ? "Starting…" : "Start Review"}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
