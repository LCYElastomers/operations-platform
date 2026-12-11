"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Download, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { PageHeader } from "@/components/common/page-header";
import { Panel, panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { TextField } from "@/features/admin/admin-shared";
import { usePermissions } from "@/features/auth/use-session";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  addReviewAction,
  approveReview,
  assignReviewGroups,
  downloadReviewPdf,
  fetchDocumentReviews,
  fetchReview,
  fetchReviewGroupReference,
  prepareSignOff,
  reassignReview,
  removeReviewGroupAssignment,
  resolveReviewAction,
  signOffReview,
  startReview,
  updateReviewEmployeeAssignment,
  updateReviewFeedback,
  type DocumentReview,
  type DocumentReviewAction,
  type ReviewAssignmentStatus,
  type ReviewStatus,
} from "./api";
import { ReviewerSelect } from "./reviewer-select";

const STATUS_ORDER: ReviewStatus[] = [
  "scheduled",
  "in_review",
  "changes_required",
  "ready_for_signoff",
  "pending_approval",
  "completed",
];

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

function statusIndex(status: string): number {
  const idx = STATUS_ORDER.indexOf(status as ReviewStatus);
  return idx >= 0 ? idx : 0;
}

function buildProgressSteps(review: DocumentReview) {
  const steps: { id: ReviewStatus; label: string }[] = [
    { id: "scheduled", label: "Scheduled" },
    { id: "in_review", label: "In Review" },
    { id: "changes_required", label: "Changes Required" },
    { id: "ready_for_signoff", label: "Ready for Sign-Off" },
  ];
  const showPending =
    review.requiresSecondaryApproval ||
    review.status === "pending_approval" ||
    Boolean(review.secondaryApprovedAt);
  if (showPending) {
    steps.push({ id: "pending_approval", label: "Pending Approval" });
  }
  steps.push({ id: "completed", label: "Completed" });
  return steps;
}

function ReviewProgress({ review }: { review: DocumentReview }) {
  const steps = buildProgressSteps(review);
  const current = statusIndex(review.status);

  return (
    <ol className="flex flex-wrap gap-2" aria-label="Review progress">
      {steps.map((step) => {
        const stepIdx = statusIndex(step.id);
        const done = review.status === "completed" || current > stepIdx;
        const active = review.status !== "completed" && review.status === step.id;
        return (
          <li
            key={step.id}
            className={cn(
              "rounded-full border px-3 py-1 text-xs font-medium",
              done && "border-primary/30 bg-primary/10 text-primary",
              active && "border-primary bg-primary text-primary-foreground",
              !done && !active && "text-muted-foreground",
            )}
          >
            {step.label}
          </li>
        );
      })}
    </ol>
  );
}

type FeedbackDraft = {
  generalFindings: string;
  operatorFeedbackSummary: string;
  additionalNotes: string;
};

function feedbackFromReview(review: DocumentReview): FeedbackDraft {
  return {
    generalFindings: review.generalFindings ?? "",
    operatorFeedbackSummary: review.operatorFeedbackSummary ?? "",
    additionalNotes: review.additionalNotes ?? "",
  };
}

export function DocumentsReviewDetailPage({ reviewId }: { reviewId: number }) {
  const { has, session } = usePermissions();
  const canReview = has("documentControl.review") || has("documentControl.manageReviews");
  const canApprove = has("documentControl.approve");
  const canManageReviews = has("documentControl.manageReviews");
  const canExport = has("documentControl.view") && has("documentControl.export");
  const queryClient = useQueryClient();
  const [pdfBusy, setPdfBusy] = useState<string | null>(null);

  const changesRef = useRef<HTMLElement>(null);
  const signoffRef = useRef<HTMLElement>(null);
  const approvalRef = useRef<HTMLElement>(null);

  const [feedback, setFeedback] = useState<FeedbackDraft>({
    generalFindings: "",
    operatorFeedbackSummary: "",
    additionalNotes: "",
  });
  const [feedbackError, setFeedbackError] = useState<unknown>(null);
  const [addingAction, setAddingAction] = useState(false);
  const [actionForm, setActionForm] = useState({
    description: "",
    existingWording: "",
    proposedChange: "",
    reasonForChange: "",
  });
  const [actionError, setActionError] = useState<unknown>(null);
  const [resolving, setResolving] = useState<DocumentReviewAction | null>(null);
  const [resolutionNotes, setResolutionNotes] = useState("");
  const [resolveError, setResolveError] = useState<unknown>(null);
  const [signOffRevision, setSignOffRevision] = useState("");
  const [revisionAcknowledged, setRevisionAcknowledged] = useState(false);
  const [signOffError, setSignOffError] = useState<unknown>(null);
  const [reassignOpen, setReassignOpen] = useState(false);
  const [reassignUserId, setReassignUserId] = useState("");
  const [reassignError, setReassignError] = useState<unknown>(null);
  const [assignGroupsOpen, setAssignGroupsOpen] = useState(false);
  const [selectedGroupIds, setSelectedGroupIds] = useState<number[]>([]);
  const [assignGroupsError, setAssignGroupsError] = useState<unknown>(null);
  const [excuseTarget, setExcuseTarget] = useState<number | null>(null);
  const [excuseReason, setExcuseReason] = useState("");
  const [excuseError, setExcuseError] = useState<unknown>(null);

  const reviewQuery = useQuery({
    queryKey: ["documents", "reviews", reviewId],
    queryFn: () => fetchReview(reviewId),
  });

  const groupChoices = useQuery({
    queryKey: ["documents", "review-groups", "reference"],
    queryFn: () => fetchReviewGroupReference(),
    enabled: assignGroupsOpen,
  });

  const historyQuery = useQuery({
    queryKey: ["documents", "reviews", "by-document", reviewQuery.data?.documentId],
    queryFn: () => fetchDocumentReviews(reviewQuery.data!.documentId),
    enabled: Boolean(reviewQuery.data?.documentId),
  });

  const review = reviewQuery.data;
  const isCompleted = review?.status === "completed";
  const showWorkflow = review && !isCompleted;
  const canUpdateAssignments =
    Boolean(review) &&
    !isCompleted &&
    (canManageReviews ||
      (has("documentControl.review") &&
        session?.user.id === review?.assignedReviewerUserId));
  const activeGroupAssignments =
    review?.groupAssignments.filter((row) => row.active) ?? [];
  const availableGroups = (groupChoices.data?.groups ?? []).filter(
    (group) => !activeGroupAssignments.some((assigned) => assigned.groupId === group.id),
  );

  useEffect(() => {
    if (review) {
      setFeedback(feedbackFromReview(review));
      setSignOffRevision(review.revisionAtSignOff ?? review.documentRevision ?? "");
    }
  }, [review]);

  const invalidateReview = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["documents", "reviews", reviewId] });
    void queryClient.invalidateQueries({ queryKey: ["documents", "reviews", "tracker"] });
    if (review?.documentId) {
      void queryClient.invalidateQueries({
        queryKey: ["documents", "reviews", "by-document", review.documentId],
      });
    }
  }, [queryClient, reviewId, review]);

  const onMutationSuccess = (message: string) => {
    toast("success", message);
    invalidateReview();
  };

  const start = useMutation({
    mutationFn: () => startReview(reviewId, { version: review!.version }),
    onSuccess: () => onMutationSuccess("Review started"),
    onError: (error) => toast("error", describeError(error)),
  });

  const prepare = useMutation({
    mutationFn: () => prepareSignOff(reviewId, { version: review!.version }),
    onSuccess: () => onMutationSuccess("Ready for sign-off"),
    onError: (error) => toast("error", describeError(error)),
  });

  const saveFeedback = useMutation({
    mutationFn: () =>
      updateReviewFeedback(reviewId, {
        version: review!.version,
        generalFindings: feedback.generalFindings || null,
        operatorFeedbackSummary: feedback.operatorFeedbackSummary || null,
        additionalNotes: feedback.additionalNotes || null,
      }),
    onSuccess: () => {
      toast("success", "Feedback saved");
      setFeedbackError(null);
      invalidateReview();
    },
    onError: (error) => setFeedbackError(error),
  });

  const addAction = useMutation({
    mutationFn: () =>
      addReviewAction(reviewId, {
        version: review!.version,
        description: actionForm.description,
        existingWording: actionForm.existingWording || null,
        proposedChange: actionForm.proposedChange || null,
        reasonForChange: actionForm.reasonForChange || null,
      }),
    onSuccess: () => {
      toast("success", "Required change recorded");
      setAddingAction(false);
      setActionForm({
        description: "",
        existingWording: "",
        proposedChange: "",
        reasonForChange: "",
      });
      setActionError(null);
      invalidateReview();
    },
    onError: (error) => setActionError(error),
  });

  const resolveAction = useMutation({
    mutationFn: () =>
      resolveReviewAction(reviewId, resolving!.id, {
        version: review!.version,
        resolutionNotes: resolutionNotes.trim(),
      }),
    onSuccess: () => {
      toast("success", "Change resolved");
      setResolving(null);
      setResolutionNotes("");
      setResolveError(null);
      invalidateReview();
    },
    onError: (error) => setResolveError(error),
  });

  const signOff = useMutation({
    mutationFn: () =>
      signOffReview(reviewId, {
        version: review!.version,
        revision: signOffRevision.trim(),
        revisionAcknowledged,
      }),
    onSuccess: () => {
      toast("success", "Review signed off");
      setSignOffError(null);
      invalidateReview();
    },
    onError: (error) => setSignOffError(error),
  });

  const approve = useMutation({
    mutationFn: () => approveReview(reviewId, { version: review!.version }),
    onSuccess: () => onMutationSuccess("Secondary approval recorded"),
    onError: (error) => toast("error", describeError(error)),
  });

  const reassign = useMutation({
    mutationFn: () =>
      reassignReview(reviewId, {
        version: review!.version,
        assignedReviewerUserId: reassignUserId.trim(),
      }),
    onSuccess: () => {
      toast("success", "Reviewer reassigned");
      setReassignOpen(false);
      setReassignUserId("");
      setReassignError(null);
      invalidateReview();
    },
    onError: (error) => setReassignError(error),
  });

  const assignGroups = useMutation({
    mutationFn: () =>
      assignReviewGroups(reviewId, {
        version: review!.version,
        groupIds: selectedGroupIds,
      }),
    onSuccess: () => {
      toast("success", "Assignment groups updated");
      setAssignGroupsOpen(false);
      setSelectedGroupIds([]);
      setAssignGroupsError(null);
      invalidateReview();
    },
    onError: (error) => setAssignGroupsError(error),
  });

  const removeGroup = useMutation({
    mutationFn: (groupAssignmentId: number) =>
      removeReviewGroupAssignment(reviewId, groupAssignmentId, review!.version),
    onSuccess: () => onMutationSuccess("Group removed from review"),
    onError: (error) => toast("error", describeError(error)),
  });

  const setAssignmentStatus = useMutation({
    mutationFn: ({
      assignmentId,
      status,
      excusedReason,
    }: {
      assignmentId: number;
      status: ReviewAssignmentStatus;
      excusedReason?: string | null;
    }) =>
      updateReviewEmployeeAssignment(reviewId, assignmentId, {
        version: review!.version,
        status,
        excusedReason,
      }),
    onSuccess: (_data, variables) => {
      toast(
        "success",
        variables.status === "completed"
          ? "Assignment marked completed"
          : variables.status === "excused"
            ? "Assignment marked excused"
            : "Assignment set to pending",
      );
      setExcuseTarget(null);
      setExcuseReason("");
      setExcuseError(null);
      invalidateReview();
    },
    onError: (error) => {
      if (excuseTarget != null) setExcuseError(error);
      else toast("error", describeError(error));
    },
  });

  const runPrimaryAction = useCallback(() => {
    if (!review?.nextStep.primaryAction || review.nextStep.primaryAction.disabled) return;
    const code = review.nextStep.primaryAction.code;
    if (code === "start_review" && canReview) {
      start.mutate();
      return;
    }
    if (code === "prepare_signoff" && canReview) {
      prepare.mutate();
      return;
    }
    if (code === "focus_changes") {
      changesRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (code === "focus_signoff") {
      signoffRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (code === "focus_approval") {
      approvalRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [review, canReview, start, prepare]);

  const primaryPending = start.isPending || prepare.isPending;

  const historyColumns = useMemo<DataTableColumn<DocumentReview>[]>(
    () => [
      {
        accessorKey: "dueDate",
        header: "Due date",
      },
      {
        accessorKey: "statusLabel",
        header: "Status",
        cell: ({ row }) => <StatusBadge tone="neutral">{row.original.statusLabel}</StatusBadge>,
      },
      {
        id: "reviewer",
        header: "Reviewer",
        cell: ({ row }) => row.original.assignedReviewerName,
      },
      {
        accessorKey: "completedAt",
        header: "Completed",
        cell: ({ row }) =>
          row.original.completedAt ? row.original.completedAt.slice(0, 10) : "—",
      },
      {
        id: "outcome",
        header: "Outcome",
        cell: ({ row }) => row.original.outcomeLabel ?? "—",
      },
      {
        id: "exports",
        header: "Exports",
        enableSorting: false,
        cell: ({ row }) => {
          if (!canExport || row.original.status !== "completed") {
            return <span className="text-xs text-muted-foreground">—</span>;
          }
          return (
            <Button
              size="sm"
              variant="ghost"
              disabled={pdfBusy !== null}
              onClick={() => {
                const id = row.original.id;
                setPdfBusy(`history-${id}`);
                void downloadReviewPdf(id, "packet")
                  .then((name) => toast("success", "Complete Packet ready", name))
                  .catch((error) => toast("error", describeError(error)))
                  .finally(() => setPdfBusy(null));
              }}
            >
              <Download className="size-3.5" />
              {pdfBusy === `history-${row.original.id}` ? "Preparing…" : "Packet"}
            </Button>
          );
        },
      },
      {
        id: "link",
        header: "",
        enableSorting: false,
        cell: ({ row }) =>
          row.original.id === reviewId ? (
            <span className="text-xs text-muted-foreground">Current</span>
          ) : (
            <Link
              href={`/documents/reviews/${row.original.id}`}
              className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}
            >
              View
            </Link>
          ),
      },
    ],
    [canExport, pdfBusy, reviewId],
  );

  if (reviewQuery.isPending) {
    return <p className="py-8 text-sm text-muted-foreground">Loading review…</p>;
  }

  if (reviewQuery.isError || !review) {
    return (
      <EmptyState
        icon={ClipboardCheck}
        title="Review could not be loaded"
        description={describeError(reviewQuery.error)}
      />
    );
  }

  const openActions = review.actions.filter((a) => a.status === "open");
  const canEditFeedback =
    canReview && !isCompleted && review.status !== "scheduled" && review.status !== "pending_approval";
  const canAddChanges =
    canReview &&
    !isCompleted &&
    (review.status === "in_review" ||
      review.status === "changes_required" ||
      review.status === "ready_for_signoff");
  const canResolveChanges = canReview && !isCompleted && review.status === "changes_required";
  const showSignOff =
    !isCompleted &&
    (review.status === "ready_for_signoff" || review.status === "pending_approval");
  const showApproval = review.status === "pending_approval";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Document Control"
        title={review.documentNumber}
        description={review.documentTitle}
        status={<StatusBadge tone="info">{review.statusLabel}</StatusBadge>}
        actions={
          <span className="flex flex-wrap gap-2">
            <Link href="/documents/reviews" className={cn(buttonVariants({ variant: "outline" }))}>
              Back to tracker
            </Link>
            {canExport ? (
              <>
                {(
                  [
                    ["review-sheet", "Review Sheet"],
                    ["change-form", "Change Form"],
                    ["packet", "Complete Packet"],
                  ] as const
                ).map(([type, label]) => (
                  <Button
                    key={type}
                    variant="outline"
                    disabled={pdfBusy !== null}
                    onClick={() => {
                      setPdfBusy(type);
                      void downloadReviewPdf(reviewId, type)
                        .then((name) => toast("success", `${label} ready`, name))
                        .catch((error) => toast("error", describeError(error)))
                        .finally(() => setPdfBusy(null));
                    }}
                  >
                    <Download className="size-3.5" />
                    {pdfBusy === type ? "Preparing…" : label}
                  </Button>
                ))}
              </>
            ) : null}
            {canManageReviews && !isCompleted ? (
              <Button variant="outline" onClick={() => setReassignOpen(true)}>
                Reassign reviewer
              </Button>
            ) : null}
          </span>
        }
      />

      <ReviewProgress review={review} />

      {review.nextStep && (
        <Panel className="space-y-3 p-4">
          <SectionHeading title={review.nextStep.title} />
          <p className="text-sm text-muted-foreground">{review.nextStep.description}</p>
          {review.nextStep.blockedReason ? (
            <p className="text-sm text-amber-700 dark:text-amber-400" role="status">
              {review.nextStep.blockedReason}
            </p>
          ) : null}
          {review.nextStep.primaryAction && showWorkflow ? (
            <Button
              disabled={
                review.nextStep.primaryAction.disabled ||
                primaryPending ||
                ((review.nextStep.primaryAction.code === "start_review" ||
                  review.nextStep.primaryAction.code === "prepare_signoff") &&
                  !canReview)
              }
              onClick={runPrimaryAction}
            >
              {review.nextStep.primaryAction.label}
            </Button>
          ) : null}
        </Panel>
      )}

      <Panel className="space-y-2 p-4">
        <h2 className="text-sm font-semibold">Document</h2>
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-muted-foreground">Department</dt>
            <dd>
              {review.departmentName} ({review.departmentCode})
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Revision</dt>
            <dd className="font-mono text-xs">{review.documentRevisionLabel}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Review due</dt>
            <dd>{review.dueDate}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Assigned reviewer</dt>
            <dd>{review.assignedReviewerName}</dd>
          </div>
          {review.requiresSecondaryApproval ? (
            <div className="sm:col-span-2">
              <dt className="text-muted-foreground">Secondary approval</dt>
              <dd>Required for this document type on the register.</dd>
            </div>
          ) : null}
        </dl>
        {review.sharepointUrl ? (
          <a
            href={review.sharepointUrl}
            target="_blank"
            rel="noopener noreferrer"
            className={cn(buttonVariants({ size: "sm", variant: "outline" }), "mt-2 inline-flex")}
          >
            <ExternalLink className="size-3.5" />
            Open Document
          </a>
        ) : null}
      </Panel>

      <Panel className="space-y-4 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">SOP assignment groups</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Expand roster groups into individual Pending / Completed / Excused
              assignments. Membership snapshots stay with this review.
            </p>
          </div>
          {canManageReviews && !isCompleted ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setAssignGroupsOpen(true);
                setSelectedGroupIds([]);
                setAssignGroupsError(null);
              }}
            >
              Assign groups
            </Button>
          ) : null}
        </div>
        <dl className="grid gap-2 text-sm sm:grid-cols-4">
          <div>
            <dt className="text-muted-foreground">Pending</dt>
            <dd className="font-medium">{review.assignmentSummary?.pending ?? 0}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Completed</dt>
            <dd className="font-medium">{review.assignmentSummary?.completed ?? 0}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Excused</dt>
            <dd className="font-medium">{review.assignmentSummary?.excused ?? 0}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Total</dt>
            <dd className="font-medium">{review.assignmentSummary?.total ?? 0}</dd>
          </div>
        </dl>
        {activeGroupAssignments.length === 0 ? (
          <p className="text-sm text-muted-foreground">No assignment groups on this review yet.</p>
        ) : (
          <ul className="divide-y rounded-md border">
            {activeGroupAssignments.map((group) => (
              <li
                key={group.id}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
              >
                <div>
                  <div className="font-medium">{group.groupName}</div>
                  <div className="text-xs text-muted-foreground">
                    {group.groupCode} · {group.shiftLabel} · {group.functionLabel} ·{" "}
                    {group.expandedMemberCount} assigned
                  </div>
                </div>
                {canManageReviews && !isCompleted ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={removeGroup.isPending}
                    onClick={() => removeGroup.mutate(group.id)}
                  >
                    Remove
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {(review.employeeAssignments?.length ?? 0) === 0 ? (
          <p className="text-sm text-muted-foreground">
            No employee assignments yet. Assign a group with active members to expand.
          </p>
        ) : (
          <ul className="divide-y rounded-md border">
            {review.employeeAssignments.map((assignment) => (
              <li
                key={assignment.id}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
              >
                <div>
                  <div className="font-medium">{assignment.fullName}</div>
                  <div className="text-xs text-muted-foreground">
                    {assignment.employeeNumber ?? "No employee #"}
                    {assignment.groupName ? ` · ${assignment.groupName}` : ""}
                    {assignment.excusedReason ? ` · ${assignment.excusedReason}` : ""}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    tone={
                      assignment.status === "completed"
                        ? "success"
                        : assignment.status === "excused"
                          ? "neutral"
                          : "info"
                    }
                  >
                    {assignment.statusLabel}
                  </StatusBadge>
                  {canUpdateAssignments ? (
                    <>
                      {assignment.status !== "completed" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={setAssignmentStatus.isPending}
                          onClick={() =>
                            setAssignmentStatus.mutate({
                              assignmentId: assignment.id,
                              status: "completed",
                            })
                          }
                        >
                          Complete
                        </Button>
                      ) : null}
                      {assignment.status !== "excused" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={setAssignmentStatus.isPending}
                          onClick={() => {
                            setExcuseTarget(assignment.id);
                            setExcuseReason("");
                            setExcuseError(null);
                          }}
                        >
                          Excuse
                        </Button>
                      ) : null}
                      {assignment.status !== "pending" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={setAssignmentStatus.isPending}
                          onClick={() =>
                            setAssignmentStatus.mutate({
                              assignmentId: assignment.id,
                              status: "pending",
                            })
                          }
                        >
                          Reset
                        </Button>
                      ) : null}
                    </>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      {isCompleted ? (
        <Panel className="space-y-3 p-4">
          <h2 className="text-sm font-semibold">Completed review</h2>
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">Outcome</dt>
              <dd>{review.outcomeLabel ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Revision at sign-off</dt>
              <dd className="font-mono text-xs">{review.revisionAtSignOff ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Signed off</dt>
              <dd>
                {review.signedOffByName ?? review.signedOffBy ?? "—"}
                {review.signedOffAt ? ` on ${review.signedOffAt.slice(0, 10)}` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Completed</dt>
              <dd>{review.completedAt ? review.completedAt.slice(0, 10) : "—"}</dd>
            </div>
            {review.secondaryApprovedAt ? (
              <div className="sm:col-span-2">
                <dt className="text-muted-foreground">Secondary approval</dt>
                <dd>
                  {review.secondaryApproverName ?? review.secondaryApprover} on{" "}
                  {review.secondaryApprovedAt.slice(0, 10)}
                </dd>
              </div>
            ) : null}
          </dl>
          {(review.generalFindings || review.operatorFeedbackSummary || review.additionalNotes) && (
            <div className="space-y-2 border-t pt-3 text-sm">
              {review.generalFindings ? (
                <p>
                  <span className="font-medium">General findings: </span>
                  {review.generalFindings}
                </p>
              ) : null}
              {review.operatorFeedbackSummary ? (
                <p>
                  <span className="font-medium">Operator feedback: </span>
                  {review.operatorFeedbackSummary}
                </p>
              ) : null}
              {review.additionalNotes ? (
                <p>
                  <span className="font-medium">Additional notes: </span>
                  {review.additionalNotes}
                </p>
              ) : null}
            </div>
          )}
        </Panel>
      ) : (
        <>
          {review.status !== "scheduled" ? (
            <Panel className="space-y-3 p-4">
              <h2 className="text-sm font-semibold">Consolidated feedback</h2>
              <TextField
                label="General findings"
                value={feedback.generalFindings}
                disabled={!canEditFeedback}
                maxLength={5000}
                onChange={(e) => setFeedback({ ...feedback, generalFindings: e.target.value })}
              />
              <TextField
                label="Operator feedback summary"
                value={feedback.operatorFeedbackSummary}
                disabled={!canEditFeedback}
                maxLength={5000}
                onChange={(e) =>
                  setFeedback({ ...feedback, operatorFeedbackSummary: e.target.value })
                }
              />
              <TextField
                label="Additional notes"
                value={feedback.additionalNotes}
                disabled={!canEditFeedback}
                maxLength={5000}
                onChange={(e) => setFeedback({ ...feedback, additionalNotes: e.target.value })}
              />
              {canEditFeedback ? (
                <>
                  {feedbackError != null && (
                    <p role="alert" className="text-sm text-destructive">
                      {describeError(feedbackError)}
                    </p>
                  )}
                  <div className="flex justify-end">
                    <Button
                      variant="outline"
                      disabled={saveFeedback.isPending}
                      onClick={() => saveFeedback.mutate()}
                    >
                      Save feedback
                    </Button>
                  </div>
                </>
              ) : null}
            </Panel>
          ) : null}

          <section ref={changesRef} className={cn(panelClassName, "space-y-3 p-4")}>
            <SectionHeading
              title="Required changes"
              action={
                canAddChanges ? (
                  <Button size="sm" variant="outline" onClick={() => setAddingAction(true)}>
                    Add required change
                  </Button>
                ) : undefined
              }
            />
            {review.actions.length === 0 ? (
              <p className="text-sm text-muted-foreground">No required changes recorded yet.</p>
            ) : (
              <ul className="divide-y text-sm">
                {review.actions.map((action) => (
                  <li key={action.id} className="space-y-2 py-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <StatusBadge tone={action.status === "open" ? "warning" : "success"}>
                        {action.statusLabel}
                      </StatusBadge>
                      {canResolveChanges && action.status === "open" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => {
                            setResolving(action);
                            setResolutionNotes("");
                            setResolveError(null);
                          }}
                        >
                          Resolve
                        </Button>
                      ) : null}
                    </div>
                    <p className="font-medium">{action.description}</p>
                    {action.existingWording ? (
                      <p className="text-muted-foreground">
                        <span className="text-foreground">Existing: </span>
                        {action.existingWording}
                      </p>
                    ) : null}
                    {action.proposedChange ? (
                      <p className="text-muted-foreground">
                        <span className="text-foreground">Proposed: </span>
                        {action.proposedChange}
                      </p>
                    ) : null}
                    {action.resolutionNotes ? (
                      <p className="text-muted-foreground">
                        <span className="text-foreground">Resolution: </span>
                        {action.resolutionNotes}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
            {openActions.length > 0 && review.status === "changes_required" ? (
              <p className="text-sm text-muted-foreground">
                {openActions.length} open {openActions.length === 1 ? "change" : "changes"} must be
                resolved before sign-off.
              </p>
            ) : null}
          </section>

          {showSignOff ? (
            <section ref={signoffRef} className={cn(panelClassName, "space-y-3 p-4")}>
              <h2 className="text-sm font-semibold">Revision verification and sign-off</h2>
              <TextField
                label="Document revision (verified)"
                value={signOffRevision}
                required
                maxLength={50}
                disabled={!canReview || review.status !== "ready_for_signoff"}
                error={fieldError(signOffError, "revision")}
                onChange={(e) => setSignOffRevision(e.target.value)}
              />
              <label className="flex cursor-pointer items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={revisionAcknowledged}
                  disabled={!canReview || review.status !== "ready_for_signoff"}
                  onChange={(e) => setRevisionAcknowledged(e.target.checked)}
                />
                <span>
                  I verify the revision above matches the controlled document and acknowledge sign-off.
                </span>
              </label>
              {fieldError(signOffError, "revisionAcknowledged") ? (
                <p className="text-sm text-destructive">
                  {fieldError(signOffError, "revisionAcknowledged")}
                </p>
              ) : null}
              {signOffError != null &&
                !fieldError(signOffError, "revision") &&
                !fieldError(signOffError, "revisionAcknowledged") && (
                  <p role="alert" className="text-sm text-destructive">
                    {describeError(signOffError)}
                  </p>
                )}
              {canReview && review.status === "ready_for_signoff" ? (
                <div className="flex justify-end">
                  <Button
                    disabled={
                      signOff.isPending || !signOffRevision.trim() || !revisionAcknowledged
                    }
                    onClick={() => signOff.mutate()}
                  >
                    Complete sign-off
                  </Button>
                </div>
              ) : null}
            </section>
          ) : null}

          {showApproval ? (
            <section ref={approvalRef} className={cn(panelClassName, "space-y-3 p-4")}>
              <h2 className="text-sm font-semibold">Secondary approval</h2>
              <p className="text-sm text-muted-foreground">
                Signed off by {review.signedOffByName ?? review.signedOffBy}
                {review.signedOffAt ? ` on ${review.signedOffAt.slice(0, 10)}` : ""}. A different
                authorized approver must record secondary approval to complete this cycle.
              </p>
              {canApprove ? (
                <Button disabled={approve.isPending} onClick={() => approve.mutate()}>
                  Approve review
                </Button>
              ) : (
                <p className="text-sm text-muted-foreground">
                  You do not have permission to approve this review.
                </p>
              )}
            </section>
          ) : null}
        </>
      )}

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-muted-foreground">Historical reviews</h2>
        <DataTable
          columns={historyColumns}
          data={historyQuery.data?.reviews ?? []}
          loading={historyQuery.isPending}
          enableSorting={false}
          caption="Prior review cycles for this document"
          emptyState={
            <EmptyState
              variant="plain"
              icon={ClipboardCheck}
              title="No prior reviews"
              description="Earlier review cycles will appear here once recorded."
            />
          }
        />
      </section>

      <Dialog
        open={addingAction}
        onClose={() => {
          setAddingAction(false);
          setActionError(null);
        }}
        title="Add required change"
      >
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            addAction.mutate();
          }}
        >
          <TextField
            label="Description"
            value={actionForm.description}
            required
            maxLength={4000}
            error={fieldError(actionError, "description")}
            onChange={(e) => setActionForm({ ...actionForm, description: e.target.value })}
          />
          <TextField
            label="Existing wording"
            value={actionForm.existingWording}
            maxLength={4000}
            onChange={(e) => setActionForm({ ...actionForm, existingWording: e.target.value })}
          />
          <TextField
            label="Proposed change"
            value={actionForm.proposedChange}
            maxLength={4000}
            onChange={(e) => setActionForm({ ...actionForm, proposedChange: e.target.value })}
          />
          <TextField
            label="Reason for change"
            value={actionForm.reasonForChange}
            maxLength={4000}
            onChange={(e) => setActionForm({ ...actionForm, reasonForChange: e.target.value })}
          />
          {actionError != null && !fieldError(actionError, "description") && (
            <p role="alert" className="text-sm text-destructive">
              {describeError(actionError)}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setAddingAction(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={addAction.isPending || !actionForm.description.trim()}>
              Add change
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={resolving !== null}
        onClose={() => setResolving(null)}
        title="Resolve required change"
      >
        {resolving && (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              resolveAction.mutate();
            }}
          >
            <p className="text-sm text-muted-foreground">{resolving.description}</p>
            <TextField
              label="Resolution notes"
              value={resolutionNotes}
              required
              maxLength={4000}
              error={fieldError(resolveError, "resolutionNotes")}
              onChange={(e) => setResolutionNotes(e.target.value)}
            />
            {resolveError != null && !fieldError(resolveError, "resolutionNotes") && (
              <p role="alert" className="text-sm text-destructive">
                {describeError(resolveError)}
              </p>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" onClick={() => setResolving(null)}>
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={resolveAction.isPending || !resolutionNotes.trim()}
              >
                Resolve change
              </Button>
            </div>
          </form>
        )}
      </Dialog>

      <Dialog
        open={reassignOpen}
        onClose={() => {
          setReassignOpen(false);
          setReassignError(null);
        }}
        title="Reassign reviewer"
      >
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            reassign.mutate();
          }}
        >
          <ReviewerSelect
            id="reassign-reviewer"
            label="New reviewer"
            value={reassignUserId}
            selectedLabel={review.assignedReviewerName}
            required
            hint="Search active users who can perform Document Control reviews."
            error={fieldError(reassignError, "assignedReviewerUserId")}
            onChange={setReassignUserId}
          />
          {reassignError != null && !fieldError(reassignError, "assignedReviewerUserId") && (
            <p role="alert" className="text-sm text-destructive">
              {describeError(reassignError)}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setReassignOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={reassign.isPending || !reassignUserId.trim()}>
              Reassign
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={assignGroupsOpen}
        onClose={() => {
          setAssignGroupsOpen(false);
          setAssignGroupsError(null);
        }}
        title="Assign review groups"
        description="Active group membership is snapshotted onto this review when you assign."
      >
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (selectedGroupIds.length) assignGroups.mutate();
          }}
        >
          {groupChoices.isPending ? (
            <p className="text-sm text-muted-foreground">Loading groups…</p>
          ) : availableGroups.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No additional active groups are available to assign.
            </p>
          ) : (
            <ul className="max-h-64 space-y-2 overflow-y-auto rounded-md border p-3">
              {availableGroups.map((group) => {
                const checked = selectedGroupIds.includes(group.id);
                return (
                  <li key={group.id}>
                    <label className="flex cursor-pointer items-start gap-2 text-sm">
                      <input
                        type="checkbox"
                        className="mt-1"
                        checked={checked}
                        onChange={() =>
                          setSelectedGroupIds((current) =>
                            checked
                              ? current.filter((id) => id !== group.id)
                              : [...current, group.id],
                          )
                        }
                      />
                      <span>
                        <span className="font-medium">{group.name}</span>
                        <span className="block text-xs text-muted-foreground">
                          {group.code} · {group.shiftLabel} · {group.functionLabel}
                        </span>
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
          {assignGroupsError != null && (
            <p role="alert" className="text-sm text-destructive">
              {describeError(assignGroupsError)}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setAssignGroupsOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={assignGroups.isPending || selectedGroupIds.length === 0}
            >
              Assign
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={excuseTarget !== null}
        onClose={() => {
          setExcuseTarget(null);
          setExcuseError(null);
        }}
        title="Excuse assignment"
        description="Record why this employee is excused from the review assignment."
      >
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (excuseTarget == null) return;
            setAssignmentStatus.mutate({
              assignmentId: excuseTarget,
              status: "excused",
              excusedReason: excuseReason.trim(),
            });
          }}
        >
          <TextField
            label="Reason"
            value={excuseReason}
            required
            maxLength={1000}
            error={fieldError(excuseError, "excusedReason")}
            onChange={(e) => setExcuseReason(e.target.value)}
          />
          {excuseError != null && !fieldError(excuseError, "excusedReason") && (
            <p role="alert" className="text-sm text-destructive">
              {describeError(excuseError)}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setExcuseTarget(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={setAssignmentStatus.isPending || !excuseReason.trim()}
            >
              Mark excused
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}

function SectionHeading({
  title,
  action,
}: {
  title: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-sm font-semibold">{title}</h2>
      {action}
    </div>
  );
}