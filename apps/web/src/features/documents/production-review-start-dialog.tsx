"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useMemo, useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { TextField } from "@/features/admin/admin-shared";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  fetchControlledDocument,
  fetchReviewEmployeeReference,
  fetchReviewGroupReference,
  previewReviewAssignmentSelection,
  type ReviewTrackerItem,
} from "./api";
import {
  AssignmentSummaryPanel,
  EMPTY_REVIEWER_SELECTION,
  ReviewerAssignmentPicker,
  selectionHasAssignees,
  type ReviewerAssignmentSelection,
} from "./reviewer-assignment-picker";
import { ReviewerSelect } from "./reviewer-select";
import { isValidHttpsSharepointUrl } from "./sharepoint-link";

/** Matches API EMPLOYEE_REVIEW_WINDOW_DAYS — document anniversary stays separate. */
export const EMPLOYEE_REVIEW_WINDOW_DAYS = 14;

export type ProductionReviewStartDraft = {
  documentId: string;
  assignedReviewerUserId: string;
  dueDate: string;
  additionalNotes: string;
  selection: ReviewerAssignmentSelection;
};

export const EMPTY_PRODUCTION_START_DRAFT: ProductionReviewStartDraft = {
  documentId: "",
  assignedReviewerUserId: "",
  dueDate: "",
  additionalNotes: "",
  selection: EMPTY_REVIEWER_SELECTION,
};

type WizardStep = 1 | 2 | 3;

function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function fieldError(error: unknown, field: string): string | null {
  return error instanceof ApiError && error.detail?.field === field
    ? ((error.detail.message as string | undefined) ?? null)
    : null;
}

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
}

function StepIndicator({ step }: { step: WizardStep }) {
  const labels = ["Review Setup", "Select Reviewers", "Confirm Review"] as const;
  return (
    <ol className="flex flex-wrap gap-2 text-xs">
      {labels.map((label, index) => {
        const number = (index + 1) as WizardStep;
        const active = step === number;
        const done = step > number;
        return (
          <li
            key={label}
            className={cn(
              "rounded-full border px-2.5 py-1",
              active && "border-foreground bg-foreground text-background",
              done && "border-border bg-muted/40 text-foreground",
              !active && !done && "border-border text-muted-foreground",
            )}
          >
            {number}. {label}
          </li>
        );
      })}
    </ol>
  );
}

export function ProductionReviewStartDialog({
  open,
  onClose,
  eligibleDocuments,
  draft,
  onDraftChange,
  formError,
  submitting,
  onSubmit,
}: {
  open: boolean;
  onClose: () => void;
  eligibleDocuments: ReviewTrackerItem[];
  draft: ProductionReviewStartDraft;
  onDraftChange: (next: ProductionReviewStartDraft) => void;
  formError: unknown;
  submitting: boolean;
  onSubmit: () => void;
}) {
  const [step, setStep] = useState<WizardStep>(1);
  const selectedTracker = eligibleDocuments.find(
    (item) => String(item.documentId) === draft.documentId,
  );
  const documentId = draft.documentId ? Number(draft.documentId) : null;

  const documentDetail = useQuery({
    queryKey: ["documents", "controlled-document", documentId],
    queryFn: () => fetchControlledDocument(documentId!),
    enabled: open && documentId != null && Number.isFinite(documentId),
  });

  const groups = useQuery({
    queryKey: ["documents", "review-groups", "reference"],
    queryFn: fetchReviewGroupReference,
    enabled: open,
  });

  const employees = useQuery({
    queryKey: ["documents", "review-employees", "reference"],
    queryFn: fetchReviewEmployeeReference,
    enabled: open,
  });

  const assignmentPreview = useQuery({
    queryKey: ["documents", "assignment-preview", draft.selection, draft.dueDate],
    queryFn: () =>
      previewReviewAssignmentSelection({
        ...draft.selection,
        assignmentDate: todayIso(),
        dueDate: draft.dueDate || null,
      }),
    enabled: open && selectionHasAssignees(draft.selection),
    placeholderData: (previous) => previous,
  });

  const sharepointUrl =
    documentDetail.data?.sharepointUrl ?? selectedTracker?.sharepointUrl ?? null;
  const sharepointValid = isValidHttpsSharepointUrl(sharepointUrl);
  const revisionLabel =
    documentDetail.data?.revisionLabel ??
    documentDetail.data?.revision ??
    (documentDetail.data?.metadataVerificationStatus === "needs_verification"
      ? "Not Verified"
      : null) ??
    "Not Verified";
  const registerDue = documentDetail.data?.dueNext ?? selectedTracker?.dueNext ?? null;

  const canAdvanceSetup =
    Boolean(draft.documentId) &&
    Boolean(draft.assignedReviewerUserId.trim()) &&
    Boolean(draft.dueDate);

  const canAdvanceSelection = selectionHasAssignees(draft.selection);

  const selectedGroupsLabel = useMemo(() => {
    const labels = assignmentPreview.data?.selectionLabels ?? [];
    return labels.length > 0 ? labels.join(" · ") : "None selected";
  }, [assignmentPreview.data?.selectionLabels]);

  const resetAndClose = () => {
    setStep(1);
    onClose();
  };

  return (
    <Dialog
      open={open}
      onClose={() => {
        if (submitting) return;
        resetAndClose();
      }}
      title={
        selectedTracker
          ? `${selectedTracker.documentNumber}: Start Production Review`
          : "Start Production Review"
      }
      description="Guided workflow: set up the review, select roster reviewers, then confirm assignments. Document anniversary scheduling is unchanged."
    >
      <div className="space-y-4">
        <StepIndicator step={step} />

        {step === 1 ? (
          <div className="space-y-3">
            <label className="block space-y-1 text-sm">
              <span className="text-muted-foreground">Document</span>
              <select
                className="w-full rounded-md border border-border bg-background px-3 py-2"
                required
                value={draft.documentId}
                onChange={(e) => onDraftChange({ ...draft, documentId: e.target.value })}
              >
                <option value="">Select a document without an open review…</option>
                {eligibleDocuments.map((item) => (
                  <option key={item.documentId} value={item.documentId}>
                    {item.documentNumber} — {item.title}
                  </option>
                ))}
              </select>
              {fieldError(formError, "documentId") ? (
                <span className="block text-sm text-destructive">
                  {fieldError(formError, "documentId")}
                </span>
              ) : null}
            </label>

            {draft.documentId ? (
              <dl className="grid gap-2 rounded-md border border-border/80 bg-muted/15 p-3 text-sm sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <dt className="text-muted-foreground">SOP</dt>
                  <dd className="font-medium">
                    {selectedTracker?.documentNumber ?? documentDetail.data?.documentNumber} —{" "}
                    {selectedTracker?.title ?? documentDetail.data?.title}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Current revision</dt>
                  <dd className="font-medium">
                    {documentDetail.isPending ? "Loading…" : revisionLabel}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Register review due date</dt>
                  <dd className="font-medium">{registerDue ?? "—"}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-muted-foreground">SharePoint link</dt>
                  <dd className="mt-1">
                    {sharepointValid && sharepointUrl ? (
                      <a
                        href={sharepointUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={cn(
                          buttonVariants({ size: "sm", variant: "outline" }),
                          "inline-flex",
                        )}
                      >
                        <ExternalLink className="size-3.5" />
                        Open SOP in SharePoint
                      </a>
                    ) : (
                      <span className="font-medium text-amber-800 dark:text-amber-300">
                        SharePoint Link Missing
                      </span>
                    )}
                  </dd>
                </div>
              </dl>
            ) : null}

            <div className="space-y-2 rounded-md border border-border/80 p-3">
              <p className="text-sm font-medium">Review coordinator</p>
              <ReviewerSelect
                id="production-start-coordinator"
                label="Authorized application user"
                value={draft.assignedReviewerUserId}
                required
                hint="Manages the review cycle and completes final sign-off. Not replaced by roster employees."
                error={fieldError(formError, "assignedReviewerUserId")}
                onChange={(assignedReviewerUserId) =>
                  onDraftChange({ ...draft, assignedReviewerUserId })
                }
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1 text-sm">
                <span className="text-muted-foreground">Assignment date</span>
                <p className="rounded-md border border-border/60 bg-muted/20 px-3 py-2 font-medium">
                  {todayIso()}
                </p>
              </div>
              <TextField
                label="Employee due date"
                type="date"
                required
                value={draft.dueDate}
                hint={`Defaults to ${EMPLOYEE_REVIEW_WINDOW_DAYS} days from today. Separate from the register anniversary due date.`}
                error={fieldError(formError, "dueDate")}
                onChange={(e) => onDraftChange({ ...draft, dueDate: e.target.value })}
              />
            </div>

            <label className="block space-y-1 text-sm">
              <span className="text-muted-foreground">Assignment instructions (optional)</span>
              <textarea
                className="min-h-20 w-full rounded-md border border-border bg-background px-3 py-2"
                value={draft.additionalNotes}
                maxLength={5000}
                placeholder="Optional notes for this review assignment"
                onChange={(e) => onDraftChange({ ...draft, additionalNotes: e.target.value })}
              />
            </label>
          </div>
        ) : null}

        {step === 2 ? (
          <div className="space-y-3">
            <div>
              <p className="text-sm font-medium">Assigned SOP reviewers</p>
              <p className="text-xs text-muted-foreground">
                Selected from the Document Control employee roster. Overlaps count once.
              </p>
            </div>
            {groups.isPending || employees.isPending ? (
              <p className="text-sm text-muted-foreground">Loading roster…</p>
            ) : (
              <ReviewerAssignmentPicker
                groups={groups.data?.groups ?? []}
                employees={employees.data?.employees ?? []}
                value={draft.selection}
                onChange={(selection) => onDraftChange({ ...draft, selection })}
                preview={assignmentPreview.data ?? null}
                previewLoading={assignmentPreview.isFetching}
              />
            )}
            {selectionHasAssignees(draft.selection) ? (
              <p className="text-xs text-muted-foreground">
                Assignment deadline: <span className="font-medium text-foreground">{draft.dueDate}</span>
              </p>
            ) : null}
            {fieldError(formError, "groupIds") || fieldError(formError, "employeeIds") ? (
              <p className="text-sm text-destructive">
                {fieldError(formError, "groupIds") ?? fieldError(formError, "employeeIds")}
              </p>
            ) : null}
          </div>
        ) : null}

        {step === 3 ? (
          <div className="space-y-3">
            <AssignmentSummaryPanel
              selection={draft.selection}
              labels={assignmentPreview.data?.selectionLabels ?? []}
              uniqueCount={assignmentPreview.data?.uniqueEmployeeCount ?? 0}
              withEmailCount={assignmentPreview.data?.withEmailCount ?? 0}
              withoutEmailCount={assignmentPreview.data?.withoutEmailCount ?? 0}
              unverifiedGeneratedCount={assignmentPreview.data?.unverifiedGeneratedCount ?? 0}
              assignmentDate={todayIso()}
              dueDate={draft.dueDate}
              loading={assignmentPreview.isFetching && !assignmentPreview.data}
            />
            <dl className="grid gap-2 text-sm sm:grid-cols-2">
              <div className="sm:col-span-2">
                <dt className="text-muted-foreground">Selected groups</dt>
                <dd className="font-medium">{selectedGroupsLabel}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">SOP</dt>
                <dd className="font-medium">
                  {selectedTracker?.documentNumber} — {selectedTracker?.title}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">SharePoint</dt>
                <dd className="font-medium">
                  {sharepointValid ? "Link ready" : "SharePoint Link Missing"}
                </dd>
              </div>
            </dl>
            <p className="text-xs text-muted-foreground">
              Confirming freezes the employee snapshot, queues assignment emails when enabled, and
              opens the review so Production forms can be generated immediately.
            </p>
          </div>
        ) : null}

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

        <div className="flex flex-wrap justify-between gap-2 pt-1">
          <Button
            type="button"
            variant="ghost"
            disabled={submitting}
            onClick={() => {
              if (step === 1) resetAndClose();
              else setStep((current) => (current === 3 ? 2 : 1));
            }}
          >
            {step === 1 ? "Cancel" : "Back"}
          </Button>
          <div className="flex flex-wrap gap-2">
            {step < 3 ? (
              <Button
                type="button"
                disabled={
                  submitting ||
                  (step === 1 && !canAdvanceSetup) ||
                  (step === 2 && !canAdvanceSelection)
                }
                onClick={() => setStep((current) => (current === 1 ? 2 : 3))}
              >
                Continue
              </Button>
            ) : (
              <Button type="button" disabled={submitting || !canAdvanceSelection} onClick={onSubmit}>
                {submitting ? "Confirming…" : "Confirm Review Assignments"}
              </Button>
            )}
          </div>
        </div>
      </div>
    </Dialog>
  );
}
