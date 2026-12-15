"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Download, ExternalLink, Printer } from "lucide-react";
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
  addReviewRoundAssignees,
  approveReview,
  confirmReviewAssignmentsNotify,
  createReviewRound,
  downloadReviewPdf,
  fetchDocumentReviews,
  fetchProductionPacketTemplate,
  fetchReview,
  fetchReviewEmployeeReference,
  fetchReviewGroupReference,
  previewReviewAssignmentSelection,
  previewReviewPdf,
  prepareSignOff,
  printReviewRoundPacket,
  reassignReview,
  removeReviewGroupAssignment,
  resendAssignmentNotification,
  resolveReviewAction,
  signOffReview,
  startFollowUpReviewRound,
  startReview,
  updateReviewEmployeeAssignment,
  updateReviewFeedback,
  type DocumentReview,
  type DocumentReviewAction,
  type ReviewAssignmentStatus,
  type ReviewEmployeeAssignment,
  type ReviewRound,
  type ReviewStatus,
} from "./api";
import {
  AssignmentSummaryPanel,
  EMPTY_REVIEWER_SELECTION,
  ReviewerAssignmentPicker,
  selectionHasAssignees,
  type ReviewerAssignmentSelection,
} from "./reviewer-assignment-picker";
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

/** Matches API EMPLOYEE_REVIEW_WINDOW_DAYS for new rounds / follow-ups. */
const EMPLOYEE_REVIEW_WINDOW_DAYS = 14;

function todayIso(): string {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 10);
}

function defaultEmployeeDueIso(): string {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60_000);
  local.setDate(local.getDate() + EMPLOYEE_REVIEW_WINDOW_DAYS);
  return local.toISOString().slice(0, 10);
}

type RoundDialog = "create" | "add" | "followup";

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
  const [roundDialog, setRoundDialog] = useState<RoundDialog | null>(null);
  const [assignmentDate, setAssignmentDate] = useState("");
  const [roundDueDate, setRoundDueDate] = useState("");
  const [roundSelection, setRoundSelection] =
    useState<ReviewerAssignmentSelection>(EMPTY_REVIEWER_SELECTION);
  const [reusePrevious, setReusePrevious] = useState(false);
  const [roundError, setRoundError] = useState<unknown>(null);
  const [excuseTarget, setExcuseTarget] = useState<number | null>(null);
  const [excuseReason, setExcuseReason] = useState("");
  const [excuseError, setExcuseError] = useState<unknown>(null);
  const [notifyDialogOpen, setNotifyDialogOpen] = useState(false);
  const [notifyError, setNotifyError] = useState<unknown>(null);
  const [resendBusyId, setResendBusyId] = useState<number | null>(null);
  const [packetRoundId, setPacketRoundId] = useState<number | null>(null);
  const [extraFeedbackPages, setExtraFeedbackPages] = useState(0);
  const [packetBusy, setPacketBusy] = useState<string | null>(null);

  const packetTemplate = useQuery({
    queryKey: ["documents", "review-packet-template", "production"],
    queryFn: fetchProductionPacketTemplate,
    enabled: canExport,
  });

  const reviewQuery = useQuery({
    queryKey: ["documents", "reviews", reviewId],
    queryFn: () => fetchReview(reviewId),
  });

  const pickerOpen = roundDialog !== null && !(roundDialog === "followup" && reusePrevious);
  const groupChoices = useQuery({
    queryKey: ["documents", "review-groups", "reference"],
    queryFn: () => fetchReviewGroupReference(),
    enabled: pickerOpen,
  });
  const employeeChoices = useQuery({
    queryKey: ["documents", "review-employees", "reference"],
    queryFn: () => fetchReviewEmployeeReference(),
    enabled: pickerOpen,
  });
  const roundPreview = useQuery({
    queryKey: [
      "documents",
      "assignment-preview",
      reviewId,
      roundSelection,
      assignmentDate,
      roundDueDate,
    ],
    queryFn: () =>
      previewReviewAssignmentSelection({
        ...roundSelection,
        assignmentDate: assignmentDate || null,
        dueDate: roundDueDate || null,
      }),
    enabled: pickerOpen && selectionHasAssignees(roundSelection),
    placeholderData: (previous) => previous,
  });

  const historyQuery = useQuery({
    queryKey: ["documents", "reviews", "by-document", reviewQuery.data?.documentId],
    queryFn: () => fetchDocumentReviews(reviewQuery.data!.documentId),
    enabled: Boolean(reviewQuery.data?.documentId),
  });

  const review = reviewQuery.data;
  const isCompleted = review?.status === "completed";
  const showWorkflow = review && !isCompleted;
  const rounds = review?.reviewRounds ?? [];
  const openRound = rounds.find((row) => row.status === "open") ?? null;
  const notifySummary = useMemo(() => {
    const assignments = openRound?.employeeAssignments ?? [];
    const withEmail = assignments.filter((row) => row.emailAvailable).length;
    const unverifiedGenerated = assignments.filter(
      (row) => row.emailAvailable && !row.notificationEligible,
    ).length;
    return {
      selectedCount: assignments.length,
      withEmailCount: withEmail,
      paperDistributionCount: assignments.length - withEmail,
      unverifiedGeneratedCount: unverifiedGenerated,
    };
  }, [openRound?.employeeAssignments]);
  const canUpdateAssignments =
    Boolean(review) &&
    !isCompleted &&
    (canManageReviews ||
      (has("documentControl.review") &&
        session?.user.id === review?.assignedReviewerUserId));

  function openRoundDialog(mode: RoundDialog) {
    setRoundDialog(mode);
    setAssignmentDate(todayIso());
    setRoundDueDate(review?.dueDate ?? defaultEmployeeDueIso());
    setRoundSelection(EMPTY_REVIEWER_SELECTION);
    setReusePrevious(mode === "followup");
    setRoundError(null);
  }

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

  const saveRound = useMutation({
    mutationFn: () => {
      if (roundDialog === "add") {
        return addReviewRoundAssignees(reviewId, {
          version: review!.version,
          groupIds: roundSelection.groupIds,
          shifts: roundSelection.shifts,
          functions: roundSelection.functions,
          shiftFunctionPairs: roundSelection.shiftFunctionPairs,
          employeeIds: roundSelection.employeeIds,
          notify: true,
        });
      }
      if (roundDialog === "followup") {
        return startFollowUpReviewRound(reviewId, {
          version: review!.version,
          assignmentDate,
          dueDate: roundDueDate,
          reusePrevious,
          groupIds: reusePrevious ? [] : roundSelection.groupIds,
          shifts: reusePrevious ? [] : roundSelection.shifts,
          functions: reusePrevious ? [] : roundSelection.functions,
          shiftFunctionPairs: reusePrevious ? [] : roundSelection.shiftFunctionPairs,
          employeeIds: reusePrevious ? [] : roundSelection.employeeIds,
          notify: true,
        });
      }
      return createReviewRound(reviewId, {
        version: review!.version,
        assignmentDate,
        dueDate: roundDueDate,
        groupIds: roundSelection.groupIds,
        shifts: roundSelection.shifts,
        functions: roundSelection.functions,
        shiftFunctionPairs: roundSelection.shiftFunctionPairs,
        employeeIds: roundSelection.employeeIds,
        notify: true,
      });
    },
    onSuccess: () => {
      toast(
        "success",
        roundDialog === "followup"
          ? "Follow-up round opened"
          : "Review assignments confirmed",
      );
      setRoundDialog(null);
      setRoundError(null);
      invalidateReview();
    },
    onError: (error) => setRoundError(error),
  });

  const removeGroup = useMutation({
    mutationFn: (groupAssignmentId: number) =>
      removeReviewGroupAssignment(reviewId, groupAssignmentId, review!.version),
    onSuccess: () => onMutationSuccess("Group removed from review"),
    onError: (error) => toast("error", describeError(error)),
  });

  const confirmNotify = useMutation({
    mutationFn: () =>
      confirmReviewAssignmentsNotify(reviewId, {
        confirm: true,
        roundId: openRound?.id,
      }),
    onSuccess: (result) => {
      toast(
        "success",
        "Assignment notifications queued",
        `${result.queuedCount} queued · ${result.paperDistributionCount} need paper distribution`,
      );
      setNotifyDialogOpen(false);
      setNotifyError(null);
      invalidateReview();
    },
    onError: (error) => setNotifyError(error),
  });

  const resendNotify = useMutation({
    mutationFn: (assignmentId: number) =>
      resendAssignmentNotification(reviewId, assignmentId),
    onSuccess: (result) => {
      toast("success", "Notification resent", result.outcomeLabel);
      setResendBusyId(null);
      invalidateReview();
    },
    onError: (error) => {
      setResendBusyId(null);
      toast("error", describeError(error));
    },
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
            <Link
              href={
                review.departmentCode === "PROD"
                  ? "/documents/production/reviews"
                  : "/documents/departments/reviews"
              }
              className={cn(buttonVariants({ variant: "outline" }))}
            >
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
                Reassign coordinator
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
            <dt className="text-muted-foreground">Review coordinator</dt>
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
            Open SOP in SharePoint
          </a>
        ) : (
          <p className="mt-2 text-xs text-muted-foreground">
            No SharePoint link on this controlled document. Print the SOP separately when available.
          </p>
        )}
      </Panel>

      {review.departmentCode === "PROD" || rounds.length > 0 ? (
      <Panel className="space-y-4 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">Employee review rounds</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Assign individuals, groups, or both for this pass. Each round keeps
              its own snapshot, dates, and completion history. Printing uses your
              browser&apos;s printer dialog and does not change the SharePoint file.
            </p>
          </div>
          <span className="flex flex-wrap gap-2">
            {canManageReviews &&
            !isCompleted &&
            rounds.length === 0 &&
            review.departmentCode === "PROD" ? (
              <Button variant="outline" size="sm" onClick={() => openRoundDialog("create")}>
                Assign review round
              </Button>
            ) : null}
            {canManageReviews && !isCompleted && openRound && review.status !== "pending_approval" ? (
              <Button variant="outline" size="sm" onClick={() => openRoundDialog("add")}>
                Add reviewers
              </Button>
            ) : null}
            {canManageReviews &&
            !isCompleted &&
            review.actionCount > 0 &&
            review.openActionCount === 0 &&
            rounds.length > 0 &&
            (review.status === "in_review" || review.status === "ready_for_signoff") ? (
              <Button variant="outline" size="sm" onClick={() => openRoundDialog("followup")}>
                Start follow-up round
              </Button>
            ) : null}
            {canManageReviews &&
            !isCompleted &&
            openRound &&
            notifySummary.selectedCount > 0 ? (
              <Button
                size="sm"
                onClick={() => {
                  setNotifyError(null);
                  setNotifyDialogOpen(true);
                }}
              >
                Confirm Assignments & Notify
              </Button>
            ) : null}
          </span>
        </div>
        <dl className="grid gap-2 text-sm sm:grid-cols-4">
          <div>
            <dt className="text-muted-foreground">Current pending</dt>
            <dd className="font-medium">{openRound?.assignmentSummary.pending ?? 0}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Current completed</dt>
            <dd className="font-medium">{openRound?.assignmentSummary.completed ?? 0}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Current excused</dt>
            <dd className="font-medium">{openRound?.assignmentSummary.excused ?? 0}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Rounds</dt>
            <dd className="font-medium">{rounds.length}</dd>
          </div>
        </dl>
        {rounds.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No employee review round yet. Assign individuals, groups, or both.
          </p>
        ) : (
          rounds.map((round) => (
            <ReviewRoundCard
              key={round.id}
              round={round}
              editable={Boolean(openRound && round.id === openRound.id && canUpdateAssignments)}
              canResendNotify={canManageReviews && !isCompleted}
              canRemoveGroups={
                canManageReviews && !isCompleted && Boolean(openRound && round.id === openRound.id)
              }
              canPreparePacket={canExport}
              statusBusy={setAssignmentStatus.isPending || removeGroup.isPending}
              resendBusyId={resendBusyId}
              onResendNotify={(assignmentId) => {
                setResendBusyId(assignmentId);
                resendNotify.mutate(assignmentId);
              }}
              onPreparePacket={() => {
                setPacketRoundId(round.id);
                setExtraFeedbackPages(
                  packetTemplate.data?.defaultExtraFeedbackPages ?? 0,
                );
                setPacketBusy(null);
              }}
              onRemoveGroup={(groupId) => removeGroup.mutate(groupId)}
              onComplete={(assignmentId) =>
                setAssignmentStatus.mutate({ assignmentId, status: "completed" })
              }
              onExcuse={(assignmentId) => {
                setExcuseTarget(assignmentId);
                setExcuseReason("");
                setExcuseError(null);
              }}
              onReset={(assignmentId) =>
                setAssignmentStatus.mutate({ assignmentId, status: "pending" })
              }
            />
          ))
        )}
      </Panel>
      ) : null}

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
                <div className="space-y-3">
                  {(openRound?.assignmentSummary.pending ?? 0) > 0 ? (
                    <p className="text-sm text-amber-700 dark:text-amber-400" role="status">
                      {openRound?.assignmentSummary.pending} pending{" "}
                      {openRound?.assignmentSummary.pending === 1 ? "employee" : "employees"} on
                      the current review round must be completed or excused before sign-off.
                    </p>
                  ) : null}
                  {review.openActionCount > 0 ? (
                    <p className="text-sm text-amber-700 dark:text-amber-400" role="status">
                      Unresolved required changes must be finished before sign-off.
                    </p>
                  ) : null}
                  <div className="flex justify-end">
                    <Button
                      disabled={
                        signOff.isPending ||
                        !signOffRevision.trim() ||
                        !revisionAcknowledged ||
                        (openRound?.assignmentSummary.pending ?? 0) > 0 ||
                        review.openActionCount > 0
                      }
                      onClick={() => signOff.mutate()}
                    >
                      Complete sign-off
                    </Button>
                  </div>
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
        title="Reassign review coordinator"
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
            label="New review coordinator"
            value={reassignUserId}
            selectedLabel={review.assignedReviewerName}
            required
            hint="Authorized application user who manages and closes the review."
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
        open={roundDialog !== null}
        onClose={() => {
          setRoundDialog(null);
          setRoundError(null);
        }}
        title={
          roundDialog === "followup"
            ? "Start follow-up round"
            : roundDialog === "add"
              ? "Add reviewers"
              : "Assign review round"
        }
        description={
          roundDialog === "followup"
            ? "Reuse the previous assignment snapshot or choose new reviewers. The original round and its feedback stay on record."
            : "Select individuals, groups, or both. Membership is snapshotted onto this round."
        }
      >
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            const needsSelection = !(roundDialog === "followup" && reusePrevious);
            if (needsSelection && !selectionHasAssignees(roundSelection)) {
              return;
            }
            saveRound.mutate();
          }}
        >
          {roundDialog !== "add" ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label="Assignment date"
                type="date"
                required
                value={assignmentDate}
                error={fieldError(roundError, "assignmentDate")}
                onChange={(e) => setAssignmentDate(e.target.value)}
              />
              <TextField
                label="Review deadline"
                type="date"
                required
                value={roundDueDate}
                error={fieldError(roundError, "dueDate")}
                onChange={(e) => setRoundDueDate(e.target.value)}
              />
            </div>
          ) : null}
          {roundDialog === "followup" ? (
            <label className="flex cursor-pointer items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={reusePrevious}
                onChange={(e) => setReusePrevious(e.target.checked)}
              />
              <span>Reuse the previous assignment snapshot</span>
            </label>
          ) : null}
          {!(roundDialog === "followup" && reusePrevious) ? (
            <>
              <div className="space-y-1">
                <p className="text-sm font-medium">Assigned SOP reviewers</p>
                <p className="text-xs text-muted-foreground">
                  Roster employees and groups only. The review coordinator stays an authorized
                  application user.
                </p>
              </div>
              {groupChoices.isPending || employeeChoices.isPending ? (
                <p className="text-sm text-muted-foreground">Loading roster…</p>
              ) : (
                <ReviewerAssignmentPicker
                  groups={groupChoices.data?.groups ?? []}
                  employees={employeeChoices.data?.employees ?? []}
                  value={roundSelection}
                  onChange={setRoundSelection}
                  preview={roundPreview.data ?? null}
                  previewLoading={roundPreview.isFetching}
                  excludeGroupIds={
                    roundDialog === "add"
                      ? (openRound?.groupAssignments ?? [])
                          .filter((assigned) => assigned.active)
                          .map((assigned) => assigned.groupId)
                      : undefined
                  }
                  excludeEmployeeIds={
                    roundDialog === "add"
                      ? (openRound?.employeeAssignments ?? []).map(
                          (assigned) => assigned.employeeId,
                        )
                      : undefined
                  }
                />
              )}
              {selectionHasAssignees(roundSelection) ? (
                <AssignmentSummaryPanel
                  selection={roundSelection}
                  labels={roundPreview.data?.selectionLabels ?? []}
                  uniqueCount={roundPreview.data?.uniqueEmployeeCount ?? 0}
                  withEmailCount={roundPreview.data?.withEmailCount ?? 0}
                  unverifiedGeneratedCount={roundPreview.data?.unverifiedGeneratedCount ?? 0}
                  withoutEmailCount={roundPreview.data?.withoutEmailCount ?? 0}
                  assignmentDate={assignmentDate || null}
                  dueDate={roundDueDate || null}
                  loading={roundPreview.isFetching && !roundPreview.data}
                />
              ) : null}
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              The follow-up round copies the previous employees and groups as Pending.
              Live roster changes are not pulled in.
            </p>
          )}
          {roundError != null &&
            !fieldError(roundError, "assignmentDate") &&
            !fieldError(roundError, "dueDate") && (
              <p role="alert" className="text-sm text-destructive">
                {describeError(roundError)}
              </p>
            )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setRoundDialog(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                saveRound.isPending ||
                (roundDialog !== "add" && (!assignmentDate || !roundDueDate)) ||
                (!(roundDialog === "followup" && reusePrevious) &&
                  !selectionHasAssignees(roundSelection))
              }
            >
              {saveRound.isPending
                ? "Confirming…"
                : roundDialog === "followup"
                  ? "Confirm Review Assignments"
                  : "Confirm Review Assignments"}
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={packetRoundId !== null}
        onClose={() => {
          if (packetBusy) return;
          setPacketRoundId(null);
          setPacketBusy(null);
        }}
        title="Prepare Review Packet"
        description="Generate printable Annual Operating Procedure Review cover and feedback forms from this round’s assignment snapshot. The controlled SOP is opened separately in SharePoint."
      >
        {(() => {
          const packetRound = rounds.find((row) => row.id === packetRoundId) ?? null;
          const assigneeCount = packetRound?.employeeAssignments.length ?? 0;
          return (
            <div className="space-y-4">
              <dl className="grid gap-2 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-muted-foreground">Review round</dt>
                  <dd className="font-medium">
                    {packetRound
                      ? `Round ${packetRound.roundNumber} · ${packetRound.kindLabel}`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Assigned employees</dt>
                  <dd className="font-medium tabular-nums">{assigneeCount}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Date issued</dt>
                  <dd className="font-medium">{packetRound?.assignmentDate ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Date due</dt>
                  <dd className="font-medium">{packetRound?.dueDate ?? "—"}</dd>
                </div>
              </dl>
              <label className="block space-y-1 text-sm">
                <span className="text-muted-foreground">Additional feedback pages</span>
                <input
                  type="number"
                  min={0}
                  max={10}
                  className="w-full rounded-md border border-input bg-background px-3 py-2"
                  value={extraFeedbackPages}
                  disabled={packetBusy !== null}
                  onChange={(e) => {
                    const next = Number(e.target.value);
                    setExtraFeedbackPages(
                      Number.isFinite(next) ? Math.min(10, Math.max(0, Math.trunc(next))) : 0,
                    );
                  }}
                />
                <span className="block text-xs text-muted-foreground">
                  One feedback page is always included. Add 0–10 more blank pages for handwriting.
                </span>
              </label>
              <p className="text-xs text-muted-foreground">
                Forms are generated on demand and are not stored. Printing opens your browser’s
                printer dialog so you can choose the printer, copies, and duplex options.
              </p>
              <div className="flex flex-wrap gap-2">
                {review.sharepointUrl ? (
                  <a
                    href={review.sharepointUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={cn(buttonVariants({ size: "sm", variant: "outline" }), "inline-flex")}
                  >
                    <ExternalLink className="size-3.5" />
                    Open SOP in SharePoint
                  </a>
                ) : null}
                <Button
                  size="sm"
                  variant="outline"
                  disabled={packetBusy !== null || packetRoundId == null}
                  onClick={() => {
                    if (packetRoundId == null) return;
                    setPacketBusy("preview");
                    void previewReviewPdf(reviewId, "production-forms", {
                      roundId: packetRoundId,
                      extraFeedbackPages,
                    })
                      .then(() => toast("success", "Preview opened"))
                      .catch((error) => toast("error", describeError(error)))
                      .finally(() => setPacketBusy(null));
                  }}
                >
                  {packetBusy === "preview" ? "Preparing…" : "Preview Review Forms"}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={packetBusy !== null || packetRoundId == null}
                  onClick={() => {
                    if (packetRoundId == null) return;
                    setPacketBusy("download");
                    void downloadReviewPdf(reviewId, "production-forms", {
                      roundId: packetRoundId,
                      extraFeedbackPages,
                    })
                      .then((name) => toast("success", "Review forms ready", name))
                      .catch((error) => toast("error", describeError(error)))
                      .finally(() => setPacketBusy(null));
                  }}
                >
                  <Download className="size-3.5" />
                  {packetBusy === "download" ? "Preparing…" : "Download Review Forms"}
                </Button>
                <Button
                  size="sm"
                  disabled={packetBusy !== null || packetRoundId == null}
                  onClick={() => {
                    if (packetRoundId == null) return;
                    setPacketBusy("print");
                    void printReviewRoundPacket(reviewId, packetRoundId, {
                      extraFeedbackPages,
                      type: "production-forms",
                    })
                      .then(() =>
                        toast(
                          "success",
                          "Printer dialog opened",
                          "Choose a printer. The SharePoint document is not changed.",
                        ),
                      )
                      .catch((error) => toast("error", describeError(error)))
                      .finally(() => setPacketBusy(null));
                  }}
                >
                  <Printer className="size-3.5" />
                  {packetBusy === "print" ? "Preparing…" : "Print Review Forms"}
                </Button>
              </div>
              <div className="flex justify-end">
                <Button
                  type="button"
                  variant="ghost"
                  disabled={packetBusy !== null}
                  onClick={() => {
                    setPacketRoundId(null);
                    setPacketBusy(null);
                  }}
                >
                  Close
                </Button>
              </div>
            </div>
          );
        })()}
      </Dialog>

      <Dialog
        open={notifyDialogOpen}
        onClose={() => {
          setNotifyDialogOpen(false);
          setNotifyError(null);
        }}
        title="Confirm assignments & notify"
        description="Queue SharePoint assignment emails for employees with an address on file. Everyone else needs a printed packet."
      >
        <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-muted-foreground">Selected</dt>
            <dd className="font-medium tabular-nums">{notifySummary.selectedCount}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">With email</dt>
            <dd className="font-medium tabular-nums">{notifySummary.withEmailCount}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Paper distribution</dt>
            <dd className="font-medium tabular-nums">{notifySummary.paperDistributionCount}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Unverified generated</dt>
            <dd className="font-medium tabular-nums">{notifySummary.unverifiedGeneratedCount}</dd>
          </div>
        </dl>
        {notifySummary.unverifiedGeneratedCount > 0 ? (
          <p className="text-sm text-amber-700 dark:text-amber-400">
            {notifySummary.unverifiedGeneratedCount} recipient
            {notifySummary.unverifiedGeneratedCount === 1 ? " has" : "s have"} an unverified
            generated address and will be skipped until marked verified on the roster.
          </p>
        ) : null}
        {!review.sharepointUrl ? (
          <p className="text-sm text-amber-700 dark:text-amber-400">
            This document has no SharePoint link. Notifications may be skipped until a valid HTTPS
            link is on the register.
          </p>
        ) : null}
        {notifyError != null ? (
          <p role="alert" className="text-sm text-destructive">
            {describeError(notifyError)}
          </p>
        ) : null}
        <div className="flex justify-end gap-2 pt-2">
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setNotifyDialogOpen(false);
              setNotifyError(null);
            }}
          >
            Cancel
          </Button>
          <Button
            type="button"
            disabled={confirmNotify.isPending || notifySummary.selectedCount === 0}
            onClick={() => confirmNotify.mutate()}
          >
            {confirmNotify.isPending ? "Confirming…" : "Confirm & notify"}
          </Button>
        </div>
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

function assignmentNotifyTone(
  status: string,
): "success" | "warning" | "info" | "neutral" | "danger" {
  if (status === "notified" || status === "queued") return "success";
  if (status === "failed") return "danger";
  if (status.startsWith("skipped")) return "warning";
  return "neutral";
}

function canResendAssignmentNotification(assignment: ReviewEmployeeAssignment): boolean {
  return (
    assignment.notificationStatus === "failed" ||
    assignment.notificationStatus === "skipped_invalid_link"
  );
}

function shiftFunctionLabel(assignment: ReviewEmployeeAssignment): string {
  const shift = assignment.shift ?? "—";
  const fn = assignment.functionalArea ?? "—";
  return `Shift ${shift} · ${fn}`;
}

function ReviewRoundCard({
  round,
  editable,
  canRemoveGroups,
  canResendNotify,
  canPreparePacket,
  statusBusy,
  resendBusyId,
  onPreparePacket,
  onRemoveGroup,
  onResendNotify,
  onComplete,
  onExcuse,
  onReset,
}: {
  round: ReviewRound;
  editable: boolean;
  canRemoveGroups: boolean;
  canResendNotify: boolean;
  canPreparePacket: boolean;
  statusBusy: boolean;
  resendBusyId: number | null;
  onPreparePacket: () => void;
  onRemoveGroup: (groupId: number) => void;
  onResendNotify: (assignmentId: number) => void;
  onComplete: (assignmentId: number) => void;
  onExcuse: (assignmentId: number) => void;
  onReset: (assignmentId: number) => void;
}) {
  const activeGroups = round.groupAssignments.filter((group) => group.active);
  const feedback = [
    round.generalFindings ? `General findings: ${round.generalFindings}` : null,
    round.operatorFeedbackSummary
      ? `Operator feedback: ${round.operatorFeedbackSummary}`
      : null,
    round.additionalNotes ? `Additional notes: ${round.additionalNotes}` : null,
  ].filter(Boolean);
  return (
    <section className="space-y-3 rounded-md border p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">
            Round {round.roundNumber} · {round.kindLabel}
          </h3>
          <p className="text-xs text-muted-foreground">
            Assigned {round.assignmentDate} · Due {round.dueDate} · {round.statusLabel}
            {round.reusedFromRoundId ? " · Reused previous assignment" : ""}
          </p>
        </div>
        <span className="flex items-center gap-2">
          <StatusBadge tone={round.status === "open" ? "info" : "neutral"}>
            {round.assignmentSummary.pending} pending
          </StatusBadge>
          {canPreparePacket ? (
            <Button size="sm" variant="outline" onClick={onPreparePacket}>
              <Printer className="size-3.5" />
              Prepare Review Packet
            </Button>
          ) : null}
        </span>
      </div>
      {activeGroups.length === 0 ? (
        <p className="text-xs text-muted-foreground">No groups on this round.</p>
      ) : (
        <ul className="divide-y rounded-md border">
          {activeGroups.map((group) => (
            <li
              key={group.id}
              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
            >
              <div>
                <div className="font-medium">{group.groupName}</div>
                <div className="text-xs text-muted-foreground">
                  {group.groupCode} · {group.shiftLabel} · {group.expandedMemberCount} snapshotted
                </div>
              </div>
              {canRemoveGroups ? (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={statusBusy}
                  onClick={() => onRemoveGroup(group.id)}
                >
                  Remove
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {round.employeeAssignments.length === 0 ? (
        <p className="text-xs text-muted-foreground">No employees snapshotted on this round.</p>
      ) : (
        <ul className="divide-y rounded-md border">
          {round.employeeAssignments.map((assignment) => (
            <li
              key={assignment.id}
              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
            >
              <div className="min-w-0 flex-1">
                <div className="font-medium">{assignment.fullName}</div>
                <div className="text-xs text-muted-foreground">
                  {shiftFunctionLabel(assignment)}
                  {assignment.groupName ? ` · ${assignment.groupName}` : " · Individual"}
                  {assignment.employeeNumber ? ` · #${assignment.employeeNumber}` : ""}
                  {assignment.excusedReason ? ` · ${assignment.excusedReason}` : ""}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {assignment.emailAvailable ? (
                  assignment.notificationEligible ? (
                    <StatusBadge tone="success">Has email</StatusBadge>
                  ) : (
                    <StatusBadge tone="warning">Unverified email</StatusBadge>
                  )
                ) : (
                  <StatusBadge tone="warning">Needs paper</StatusBadge>
                )}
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
                <StatusBadge tone={assignmentNotifyTone(assignment.notificationStatus)}>
                  {assignment.notificationStatusLabel}
                </StatusBadge>
                {assignment.notificationError ? (
                  <span className="text-xs text-destructive">{assignment.notificationError}</span>
                ) : null}
                {canResendNotify && canResendAssignmentNotification(assignment) ? (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={resendBusyId === assignment.id}
                    onClick={() => onResendNotify(assignment.id)}
                  >
                    {resendBusyId === assignment.id ? "Resending…" : "Resend"}
                  </Button>
                ) : null}
                {editable ? (
                  <>
                    {assignment.status !== "completed" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={statusBusy}
                        onClick={() => onComplete(assignment.id)}
                      >
                        Complete
                      </Button>
                    ) : null}
                    {assignment.status !== "excused" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={statusBusy}
                        onClick={() => onExcuse(assignment.id)}
                      >
                        Excuse
                      </Button>
                    ) : null}
                    {assignment.status !== "pending" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={statusBusy}
                        onClick={() => onReset(assignment.id)}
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
      {round.status === "closed" && feedback.length > 0 ? (
        <div className="space-y-1 border-t pt-2 text-sm">
          {feedback.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      ) : null}
    </section>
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