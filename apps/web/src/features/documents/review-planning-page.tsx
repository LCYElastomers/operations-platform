"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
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
  activateReviewPlan,
  cancelReviewPlan,
  createReviewPlan,
  downloadReviewPlanPdf,
  fetchControlledDocument,
  fetchReviewEmployeeReference,
  fetchReviewGroupReference,
  fetchReviewPlan,
  fetchReviewPlanBoard,
  previewReviewAssignmentSelection,
  previewReviewPlanPdf,
  updateReviewPlan,
  type ReviewPlan,
  type ReviewPlanBoardFilter,
  type ReviewPlanBoardRow,
} from "./api";
import {
  AssignmentSummaryPanel,
  EMPTY_REVIEWER_SELECTION,
  ReviewerAssignmentPicker,
  selectionHasAssignees,
  type ReviewerAssignmentSelection,
} from "./reviewer-assignment-picker";
import { ReviewerSelect } from "./reviewer-select";
import { EMPLOYEE_REVIEW_WINDOW_DAYS } from "./production-review-start-dialog";
import { isValidHttpsSharepointUrl } from "./sharepoint-link";

const FILTERS: { id: ReviewPlanBoardFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "due_14", label: "Due 14 days" },
  { id: "due_30", label: "Due 30 days" },
  { id: "overdue", label: "Overdue" },
  { id: "unplanned", label: "Unplanned" },
  { id: "draft", label: "Draft Plans" },
  { id: "ready", label: "Ready to Start" },
  { id: "active_reviews", label: "Active Reviews" },
];

function todayIso(): string {
  const now = new Date();
  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("-");
}

function plusDaysIso(days: number): string {
  const now = new Date();
  now.setDate(now.getDate() + days);
  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("-");
}

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
}

type EditorState = {
  mode: "create" | "edit";
  documentId: number;
  planId?: number;
  documentNumber?: string;
  documentTitle?: string;
  dueNext?: string | null;
  sharepointUrl?: string | null;
  openReviewWarning?: boolean;
};

type Draft = {
  coordinatorUserId: string;
  tentativeAssignmentDate: string;
  tentativeDueDate: string;
  planningRemarks: string;
  status: "draft" | "ready";
  selection: ReviewerAssignmentSelection;
};

const EMPTY_DRAFT: Draft = {
  coordinatorUserId: "",
  tentativeAssignmentDate: todayIso(),
  tentativeDueDate: plusDaysIso(EMPLOYEE_REVIEW_WINDOW_DAYS),
  planningRemarks: "",
  status: "draft",
  selection: EMPTY_REVIEWER_SELECTION,
};

export function ReviewPlanningPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const { has } = usePermissions();
  const canManage = has("documentControl.manageReviews");
  const canExport = has("documentControl.export");
  const queryClient = useQueryClient();
  const router = useRouter();
  const searchParams = useSearchParams();

  const [filter, setFilter] = useState<ReviewPlanBoardFilter>("all");
  const [editor, setEditor] = useState<EditorState | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [formError, setFormError] = useState<unknown>(null);
  const [startPlan, setStartPlan] = useState<ReviewPlan | null>(null);
  const [startConfirmed, setStartConfirmed] = useState(false);
  const [menuPlanId, setMenuPlanId] = useState<number | null>(null);

  const board = useQuery({
    queryKey: ["documents", "review-plans", "board", filter],
    queryFn: () => fetchReviewPlanBoard(filter),
  });

  const employees = useQuery({
    queryKey: ["documents", "review-employees", "reference"],
    queryFn: fetchReviewEmployeeReference,
    enabled: editor != null,
  });
  const groups = useQuery({
    queryKey: ["documents", "review-groups", "reference"],
    queryFn: fetchReviewGroupReference,
    enabled: editor != null,
  });
  const preview = useQuery({
    queryKey: ["documents", "assignment-preview", draft.selection],
    queryFn: () => previewReviewAssignmentSelection(draft.selection),
    enabled: editor != null && selectionHasAssignees(draft.selection),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["documents", "review-plans"] });
    void queryClient.invalidateQueries({ queryKey: ["documents", "reviews", "tracker"] });
  };

  const openCreate = async (row: ReviewPlanBoardRow) => {
    let sharepointUrl = row.sharepointUrl;
    try {
      const doc = await fetchControlledDocument(row.documentId);
      sharepointUrl = doc.sharepointUrl;
    } catch {
      /* tracker link is enough */
    }
    setDraft({
      ...EMPTY_DRAFT,
      tentativeAssignmentDate: todayIso(),
      tentativeDueDate: plusDaysIso(EMPLOYEE_REVIEW_WINDOW_DAYS),
    });
    setFormError(null);
    setEditor({
      mode: "create",
      documentId: row.documentId,
      documentNumber: row.documentNumber,
      documentTitle: row.documentTitle,
      dueNext: row.dueNext,
      sharepointUrl,
      openReviewWarning: row.openReviewId != null,
    });
  };

  const openEdit = async (planId: number) => {
    const plan = await fetchReviewPlan(planId);
    setDraft({
      coordinatorUserId: plan.coordinatorUserId,
      tentativeAssignmentDate: plan.tentativeAssignmentDate,
      tentativeDueDate: plan.tentativeDueDate,
      planningRemarks: plan.planningRemarks ?? "",
      status: plan.status === "ready" ? "ready" : "draft",
      selection: {
        groupIds: plan.selection.groupIds ?? [],
        shifts: plan.selection.shifts ?? [],
        functions: plan.selection.functions ?? [],
        shiftFunctionPairs: plan.selection.shiftFunctionPairs ?? [],
        employeeIds: plan.selection.employeeIds ?? [],
      },
    });
    setFormError(null);
    setEditor({
      mode: "edit",
      documentId: plan.documentId,
      planId: plan.id,
      documentNumber: plan.documentNumber,
      documentTitle: plan.documentTitle,
      dueNext: plan.dueNext,
      sharepointUrl: plan.sharepointUrl,
      openReviewWarning: plan.openReviewWarning,
    });
  };

  useEffect(() => {
    if (!canManage || !board.data) return;
    const start = searchParams.get("start");
    const documentIdParam = searchParams.get("documentId");
    if (!start && !documentIdParam) return;
    const match = documentIdParam
      ? board.data.rows.find((row) => String(row.documentId) === documentIdParam)
      : board.data.rows.find((row) => row.kind === "unplanned");
    if (match?.kind === "unplanned") {
      void openCreate(match);
    } else if (match?.planId) {
      void openEdit(match.planId);
    }
    router.replace("/documents/production/planning", { scroll: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canManage, board.data, searchParams]);

  const save = useMutation({
    mutationFn: async () => {
      if (!editor) throw new Error("No editor");
      const payload = {
        coordinatorUserId: draft.coordinatorUserId,
        tentativeAssignmentDate: draft.tentativeAssignmentDate,
        tentativeDueDate: draft.tentativeDueDate,
        planningRemarks: draft.planningRemarks.trim() || null,
        status: draft.status,
        groupIds: draft.selection.groupIds,
        shifts: draft.selection.shifts,
        functions: draft.selection.functions,
        shiftFunctionPairs: draft.selection.shiftFunctionPairs,
        employeeIds: draft.selection.employeeIds,
      };
      if (editor.mode === "create") {
        return createReviewPlan({ documentId: editor.documentId, ...payload });
      }
      return updateReviewPlan(editor.planId!, payload);
    },
    onSuccess: () => {
      toast("success", editor?.mode === "create" ? "Plan saved" : "Plan updated");
      setEditor(null);
      invalidate();
    },
    onError: (error) => {
      setFormError(error);
      toast("error", describeError(error));
    },
  });

  const cancel = useMutation({
    mutationFn: (planId: number) => cancelReviewPlan(planId),
    onSuccess: () => {
      toast("success", "Plan canceled");
      setMenuPlanId(null);
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const activate = useMutation({
    mutationFn: () =>
      activateReviewPlan(startPlan!.id, { confirmed: true, notify: true }),
    onSuccess: (review) => {
      toast("success", "Review started", "Official forms are ready on the detail page.");
      setStartPlan(null);
      setStartConfirmed(false);
      invalidate();
      router.push(`/documents/reviews/${review.id}?packet=1`);
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const counts = board.data?.counts ?? {};
  const rows = board.data?.rows ?? [];

  return (
    <div className="space-y-6 p-6">
      <PageHeader title={title} description={description} />

      <div className="flex flex-wrap gap-2">
        {FILTERS.map((item) => {
          const count =
            item.id === "all"
              ? undefined
              : counts[item.id] ?? counts[item.id.replace("-", "_")];
          return (
            <button
              key={item.id}
              type="button"
              className={cn(
                "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
                filter === item.id
                  ? "border-foreground bg-foreground text-background"
                  : "border-border bg-background text-muted-foreground hover:text-foreground",
              )}
              onClick={() => setFilter(item.id)}
            >
              {item.label}
              {count != null ? ` · ${count}` : ""}
            </button>
          );
        })}
      </div>

      {board.isLoading ? (
        <p className="text-sm text-muted-foreground">Loading planning queue…</p>
      ) : board.isError ? (
        <EmptyState title="Could not load planning" description={describeError(board.error)} />
      ) : rows.length === 0 ? (
        <EmptyState
          title="Nothing in this view"
          description="Try another filter or plan a Production SOP that is due for review."
        />
      ) : (
        <ul className="space-y-3">
          {rows.map((row) => (
            <li
              key={row.key}
              className="rounded-lg border border-border/80 bg-background p-4 shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="font-mono text-xs text-muted-foreground">{row.documentNumber}</div>
                  <h3 className="truncate text-base font-semibold" title={row.documentTitle}>
                    {row.documentTitle}
                  </h3>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <StatusBadge
                      tone={
                        row.planStatus === "ready"
                          ? "success"
                          : row.kind === "active_review"
                            ? "info"
                            : "neutral"
                      }
                    >
                      {row.planStatusLabel ??
                        (row.kind === "active_review" ? "Active review" : "Unplanned")}
                    </StatusBadge>
                    <StatusBadge tone={row.kind === "active_review" ? "success" : "neutral"}>
                      {row.packetStatusLabel}
                    </StatusBadge>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {canManage && row.primaryAction === "create_plan" ? (
                    <Button size="sm" onClick={() => void openCreate(row)}>
                      Plan Review
                    </Button>
                  ) : null}
                  {canManage && row.primaryAction === "edit_plan" && row.planId ? (
                    <Button size="sm" variant="outline" onClick={() => void openEdit(row.planId!)}>
                      Edit Plan
                    </Button>
                  ) : null}
                  {canManage && row.primaryAction === "start_review" && row.planId ? (
                    <Button
                      size="sm"
                      onClick={() => {
                        void fetchReviewPlan(row.planId!).then((plan) => {
                          setStartConfirmed(false);
                          setStartPlan(plan);
                        });
                      }}
                    >
                      Start Review
                    </Button>
                  ) : null}
                  {row.primaryAction === "open_review" && row.openReviewId ? (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => router.push(`/documents/reviews/${row.openReviewId}`)}
                    >
                      Open Review
                    </Button>
                  ) : null}
                  {canExport && row.planId && row.kind === "plan" ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        void previewReviewPlanPdf(row.planId!)
                          .then(() => toast("success", "Planning preview opened"))
                          .catch((error) => toast("error", describeError(error)))
                      }
                    >
                      Preview Packet
                    </Button>
                  ) : null}
                  {canManage && row.planId && row.kind === "plan" ? (
                    <div className="relative">
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label="More actions"
                        onClick={() =>
                          setMenuPlanId((current) => (current === row.planId ? null : row.planId))
                        }
                      >
                        <MoreHorizontal className="size-3.5" />
                      </Button>
                      {menuPlanId === row.planId ? (
                        <div className="absolute right-0 z-10 mt-1 min-w-[140px] rounded-md border bg-background p-1 shadow-md">
                          <button
                            type="button"
                            className="block w-full rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                            onClick={() => cancel.mutate(row.planId!)}
                          >
                            Cancel Plan
                          </button>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
              <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <dt className="text-xs text-muted-foreground">Register due</dt>
                  <dd>
                    {row.dueNext ?? "—"}
                    <span className="ml-1 text-xs text-muted-foreground">
                      {row.reviewComplianceLabel}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Assignment</dt>
                  <dd>{row.tentativeAssignmentDate ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Employee due</dt>
                  <dd>{row.tentativeDueDate ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Coordinator</dt>
                  <dd className="truncate">{row.coordinatorName ?? "—"}</dd>
                </div>
                <div className="sm:col-span-2 lg:col-span-4">
                  <dt className="text-xs text-muted-foreground">Proposed reviewers</dt>
                  <dd>
                    {row.proposedReviewerCount != null
                      ? `${row.proposedReviewerCount} reviewers`
                      : "—"}
                    {row.selectionLabels.length ? (
                      <span className="text-muted-foreground">
                        {" "}
                        · {row.selectionLabels.join(" · ")}
                      </span>
                    ) : null}
                  </dd>
                </div>
              </dl>
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={editor != null}
        onClose={() => {
          if (save.isPending) return;
          setEditor(null);
        }}
        title={
          editor?.mode === "edit"
            ? `Edit plan · ${editor.documentNumber ?? ""}`
            : `Plan review · ${editor?.documentNumber ?? ""}`
        }
        description={
          editor
            ? `${editor.documentTitle ?? ""} · Register due ${editor.dueNext ?? "—"}. Planning does not start a formal review or send email.`
            : undefined
        }
      >
        {editor ? (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            {editor.openReviewWarning ? (
              <p className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm text-amber-900 dark:text-amber-200">
                This document already has an open review. You can still draft a plan, but Start
                Review will be blocked until the open cycle is complete.
              </p>
            ) : null}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <ReviewerSelect
                  label="Review coordinator"
                  value={draft.coordinatorUserId}
                  onChange={(value) => setDraft((d) => ({ ...d, coordinatorUserId: value }))}
                  required
                />
              </div>
              <TextField
                label="Tentative assignment date"
                type="date"
                value={draft.tentativeAssignmentDate}
                onChange={(e) =>
                  setDraft((d) => ({ ...d, tentativeAssignmentDate: e.target.value }))
                }
                required
              />
              <TextField
                label="Employee due date"
                type="date"
                value={draft.tentativeDueDate}
                onChange={(e) => setDraft((d) => ({ ...d, tentativeDueDate: e.target.value }))}
                required
              />
            </div>
            <TextField
              label="Planning remarks (optional)"
              value={draft.planningRemarks}
              onChange={(e) => setDraft((d) => ({ ...d, planningRemarks: e.target.value }))}
            />
            <ReviewerAssignmentPicker
              employees={employees.data?.employees ?? []}
              groups={groups.data?.groups ?? []}
              value={draft.selection}
              onChange={(selection) => setDraft((d) => ({ ...d, selection }))}
              preview={preview.data}
              previewLoading={preview.isFetching && !preview.data}
            />
            {selectionHasAssignees(draft.selection) ? (
              <AssignmentSummaryPanel
                selection={draft.selection}
                labels={preview.data?.selectionLabels ?? []}
                uniqueCount={preview.data?.uniqueEmployeeCount ?? 0}
                withEmailCount={preview.data?.withEmailCount ?? 0}
                withoutEmailCount={preview.data?.withoutEmailCount ?? 0}
                unverifiedGeneratedCount={preview.data?.unverifiedGeneratedCount ?? 0}
                assignmentDate={draft.tentativeAssignmentDate}
                dueDate={draft.tentativeDueDate}
                loading={preview.isFetching && !preview.data}
              />
            ) : null}
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={draft.status === "ready"}
                onChange={(e) =>
                  setDraft((d) => ({ ...d, status: e.target.checked ? "ready" : "draft" }))
                }
              />
              Mark ready to start
            </label>
            {isValidHttpsSharepointUrl(editor.sharepointUrl) && editor.sharepointUrl ? (
              <a
                href={editor.sharepointUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={cn(buttonVariants({ size: "sm", variant: "outline" }), "inline-flex")}
              >
                Open SOP in SharePoint
              </a>
            ) : (
              <p className="text-xs font-medium text-amber-800 dark:text-amber-300">
                SharePoint Link Missing
              </p>
            )}
            {formError ? (
              <p role="alert" className="text-sm text-destructive">
                {describeError(formError)}
              </p>
            ) : null}
            <div className="flex flex-wrap justify-end gap-2">
              {canExport && editor.planId ? (
                <>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() =>
                      void previewReviewPlanPdf(editor.planId!)
                        .then(() => toast("success", "Planning preview opened"))
                        .catch((error) => toast("error", describeError(error)))
                    }
                  >
                    Preview Packet
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() =>
                      void downloadReviewPlanPdf(editor.planId!)
                        .then((name) => toast("success", "Download ready", name))
                        .catch((error) => toast("error", describeError(error)))
                    }
                  >
                    Download Packet
                  </Button>
                </>
              ) : null}
              <Button type="button" variant="ghost" onClick={() => setEditor(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={save.isPending || !draft.coordinatorUserId}>
                {save.isPending ? "Saving…" : "Save Plan"}
              </Button>
            </div>
          </form>
        ) : null}
      </Dialog>

      <Dialog
        open={startPlan != null}
        onClose={() => {
          if (activate.isPending) return;
          setStartPlan(null);
          setStartConfirmed(false);
        }}
        title="Start Review"
        description="Creates the formal review and Round 1 snapshots, then queues assignment notifications. This cannot be undone from planning."
      >
        {startPlan ? (
          <div className="space-y-3 text-sm">
            <dl className="grid gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">SOP</dt>
                <dd className="font-medium">
                  {startPlan.documentNumber} · {startPlan.documentTitle}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Register due</dt>
                <dd>{startPlan.dueNext ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Coordinator</dt>
                <dd>{startPlan.coordinatorName}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Assignment / employee due</dt>
                <dd>
                  {startPlan.tentativeAssignmentDate} → {startPlan.tentativeDueDate}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Proposed reviewers</dt>
                <dd>
                  {startPlan.proposedReviewerCount} unique · {startPlan.emailReadyCount} email ready ·{" "}
                  {startPlan.missingEmailCount} missing email
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Groups / filters</dt>
                <dd>{startPlan.selectionLabels.join(" · ") || "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">SharePoint</dt>
                <dd>
                  {isValidHttpsSharepointUrl(startPlan.sharepointUrl)
                    ? "HTTPS link ready"
                    : "SharePoint Link Missing"}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Official forms</dt>
                <dd>Ready after activation (on-demand PDF, no planning watermark)</dd>
              </div>
            </dl>
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-1"
                checked={startConfirmed}
                onChange={(e) => setStartConfirmed(e.target.checked)}
              />
              <span>
                I confirm these reviewers and dates. Start the formal Production review now.
              </span>
            </label>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setStartPlan(null)}>
                Cancel
              </Button>
              <Button
                type="button"
                disabled={!startConfirmed || activate.isPending}
                onClick={() => activate.mutate()}
              >
                {activate.isPending ? "Starting…" : "Start Review"}
              </Button>
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
