"use client";

import { Download, ExternalLink, Printer, Upload } from "lucide-react";
import { useMemo, useState } from "react";

import { Panel } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  downloadReviewPdf,
  previewReviewPdf,
  printReviewRoundPacket,
  type DocumentReview,
  type ReviewRound,
} from "./api";
import { isValidHttpsSharepointUrl } from "./sharepoint-link";

export type PacketFormsStatus = "forms_ready" | "awaiting_assignment" | "failed";
export type PacketSopStatus = "sop_needed" | "sop_ready" | "link_missing";
export type PacketCompleteStatus = "incomplete" | "complete_ready" | "failed";

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
}

export function derivePacketStatuses(args: {
  round: ReviewRound | null;
  sharepointUrl: string | null;
  sopUploaded?: boolean;
}): {
  forms: PacketFormsStatus;
  sop: PacketSopStatus;
  complete: PacketCompleteStatus;
  formsLabel: string;
  sopLabel: string;
  completeLabel: string;
} {
  const hasAssignees = (args.round?.employeeAssignments.length ?? 0) > 0;
  const linkOk = isValidHttpsSharepointUrl(args.sharepointUrl);
  const sopReady =
    args.sopUploaded === true ||
    args.round?.sopCopy?.completePacketReady === true ||
    args.round?.sopCopy?.status === "ready";
  const forms: PacketFormsStatus = hasAssignees ? "forms_ready" : "awaiting_assignment";
  const sop: PacketSopStatus = sopReady
    ? "sop_ready"
    : linkOk
      ? "sop_needed"
      : "link_missing";
  const complete: PacketCompleteStatus =
    forms === "forms_ready" && sopReady
      ? "complete_ready"
      : args.round?.sopCopy?.status === "failed"
        ? "failed"
        : "incomplete";
  return {
    forms,
    sop,
    complete,
    formsLabel: forms === "forms_ready" ? "Forms Ready" : "Awaiting Assignment",
    sopLabel:
      sop === "sop_ready"
        ? "SOP Copy Ready"
        : sop === "link_missing"
          ? "SharePoint Link Missing"
          : "SOP Needed",
    completeLabel:
      complete === "complete_ready"
        ? "Complete Packet Ready"
        : complete === "failed"
          ? "Generation Failed"
          : "Complete Packet Incomplete",
  };
}

type BusyAction =
  | "preview"
  | "download"
  | "print"
  | "preview_complete"
  | "download_complete"
  | "print_complete"
  | null;

/**
 * Consolidated Production review-packet workspace for one review round.
 * Forms use the approved template renderer (production-forms). Complete packet
 * merges those forms with a retained SOP PDF/DOCX copy.
 */
export function ReviewPacketPanel({
  review,
  round,
  canExport,
  canManage,
  highlighted,
  sopUploaded = false,
  onUploadSop,
  onRoundChange,
  rounds,
}: {
  review: DocumentReview;
  round: ReviewRound | null;
  canExport: boolean;
  canManage: boolean;
  highlighted?: boolean;
  sopUploaded?: boolean;
  onUploadSop?: () => void;
  onRoundChange?: (roundId: number) => void;
  rounds?: ReviewRound[];
}) {
  const [extraFeedbackPages, setExtraFeedbackPages] = useState(0);
  const [busy, setBusy] = useState<BusyAction>(null);
  const statuses = useMemo(
    () =>
      derivePacketStatuses({
        round,
        sharepointUrl: review.sharepointUrl,
        sopUploaded,
      }),
    [round, review.sharepointUrl, sopUploaded],
  );
  const sharepointValid = isValidHttpsSharepointUrl(review.sharepointUrl);
  const assigneeCount = round?.employeeAssignments.length ?? 0;
  const completeReady = statuses.complete === "complete_ready";
  const primaryAction =
    statuses.forms === "forms_ready"
      ? completeReady
        ? "print_complete"
        : statuses.sop === "sop_ready"
          ? "preview_complete"
          : "print_forms"
      : statuses.forms === "awaiting_assignment"
        ? "assign"
        : "retry";

  const runForms = async (action: Exclude<BusyAction, null>) => {
    if (!round || !canExport) return;
    const isComplete =
      action === "preview_complete" ||
      action === "download_complete" ||
      action === "print_complete";
    if (isComplete && !completeReady) return;
    setBusy(action);
    try {
      const type = isComplete ? "complete-packet" : "production-forms";
      if (action === "preview" || action === "preview_complete") {
        await previewReviewPdf(review.id, type, {
          roundId: round.id,
          extraFeedbackPages,
        });
        toast("success", "Preview opened");
      } else if (action === "download" || action === "download_complete") {
        const name = await downloadReviewPdf(review.id, type, {
          roundId: round.id,
          extraFeedbackPages,
        });
        toast("success", isComplete ? "Complete packet ready" : "Review forms ready", name);
      } else {
        await printReviewRoundPacket(review.id, round.id, {
          extraFeedbackPages,
          type,
        });
        toast(
          "success",
          "Printer dialog opened",
          "Choose a printer. The SharePoint document is not changed.",
        );
      }
    } catch (error) {
      toast("error", describeError(error));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Panel
      id="review-packet-panel"
      className={cn("space-y-4 p-4", highlighted && "ring-2 ring-ring/60")}
    >
      <div>
        <h2 className="text-sm font-semibold">Review Packet</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Production review forms use the approved packet template. Open the controlled SOP in
          SharePoint, then upload a copy to assemble the complete printable packet.
        </p>
      </div>
      <div className="space-y-4">
        {(rounds?.length ?? 0) > 1 && onRoundChange ? (
          <label className="block space-y-1 text-sm">
            <span className="text-muted-foreground">Review round</span>
            <select
              className="w-full rounded-md border border-input bg-background px-3 py-2"
              value={round?.id ?? ""}
              onChange={(e) => onRoundChange(Number(e.target.value))}
            >
              {rounds!.map((row) => (
                <option key={row.id} value={row.id}>
                  Round {row.roundNumber} · {row.kindLabel}
                </option>
              ))}
            </select>
          </label>
        ) : null}

        <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <dt className="text-muted-foreground">Review round</dt>
            <dd className="font-medium">
              {round ? `Round ${round.roundNumber} · ${round.kindLabel}` : "—"}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Reviewer count</dt>
            <dd className="font-medium tabular-nums">{assigneeCount}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Assignment date</dt>
            <dd className="font-medium">{round?.assignmentDate ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Review deadline</dt>
            <dd className="font-medium">{round?.dueDate ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Forms status</dt>
            <dd className="font-medium">{statuses.formsLabel}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">SharePoint link</dt>
            <dd className="font-medium">
              {sharepointValid ? "HTTPS link ready" : "SharePoint Link Missing"}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">SOP packet status</dt>
            <dd className="font-medium">{statuses.sopLabel}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-muted-foreground">SOP copy file</dt>
            <dd className="font-medium truncate" title={round?.sopCopy?.originalFilename ?? undefined}>
              {round?.sopCopy?.originalFilename ?? "Not uploaded"}
            </dd>
          </div>
        </dl>

        <div className="flex flex-wrap gap-2">
          <StatusBadge tone={statuses.forms === "forms_ready" ? "success" : "neutral"}>
            {statuses.formsLabel}
          </StatusBadge>
          <StatusBadge
            tone={
              statuses.sop === "sop_ready"
                ? "success"
                : statuses.sop === "link_missing"
                  ? "warning"
                  : "neutral"
            }
          >
            {statuses.sopLabel}
          </StatusBadge>
          <StatusBadge
            tone={
              statuses.complete === "complete_ready"
                ? "success"
                : statuses.complete === "failed"
                  ? "danger"
                  : "neutral"
            }
          >
            {statuses.completeLabel}
          </StatusBadge>
        </div>

        {round?.sopCopy?.status === "failed" && round.sopCopy.errorMessage ? (
          <p className="text-sm text-destructive">{round.sopCopy.errorMessage}</p>
        ) : null}

        <label className="block max-w-xs space-y-1 text-sm">
          <span className="text-muted-foreground">Additional feedback pages</span>
          <input
            type="number"
            min={0}
            max={10}
            className="w-full rounded-md border border-input bg-background px-3 py-2"
            value={extraFeedbackPages}
            disabled={busy !== null}
            onChange={(e) => {
              const next = Number(e.target.value);
              setExtraFeedbackPages(
                Number.isFinite(next) ? Math.min(10, Math.max(0, Math.trunc(next))) : 0,
              );
            }}
          />
          <span className="block text-xs text-muted-foreground">
            One feedback page is always included. Add 0–10 more blank pages.
          </span>
        </label>

        <div className="flex flex-wrap gap-2">
          {sharepointValid && review.sharepointUrl ? (
            <a
              href={review.sharepointUrl}
              target="_blank"
              rel="noopener noreferrer"
              className={cn(buttonVariants({ size: "sm", variant: "outline" }), "inline-flex")}
            >
              <ExternalLink className="size-3.5" />
              Open SOP in SharePoint
            </a>
          ) : (
            <span className="inline-flex items-center rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-xs font-medium text-amber-900 dark:text-amber-200">
              SharePoint Link Missing
            </span>
          )}
          {canExport ? (
            <>
              <Button
                size="sm"
                variant="outline"
                disabled={busy !== null || statuses.forms !== "forms_ready"}
                onClick={() => void runForms("preview")}
              >
                {busy === "preview" ? "Preparing…" : "Preview Review Forms"}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={busy !== null || statuses.forms !== "forms_ready"}
                onClick={() => void runForms("download")}
              >
                <Download className="size-3.5" />
                {busy === "download" ? "Preparing…" : "Download Review Forms"}
              </Button>
              <Button
                size="sm"
                disabled={busy !== null || statuses.forms !== "forms_ready"}
                onClick={() => void runForms("print")}
              >
                <Printer className="size-3.5" />
                {busy === "print" ? "Preparing…" : "Print Review Forms"}
              </Button>
            </>
          ) : null}
          {canManage && onUploadSop ? (
            <Button size="sm" variant="outline" onClick={onUploadSop}>
              <Upload className="size-3.5" />
              {round?.sopCopy ? "Replace SOP in Packet" : "Add SOP to Packet"}
            </Button>
          ) : null}
          {canExport ? (
            <>
              <Button
                size="sm"
                variant="outline"
                disabled={busy !== null || !completeReady}
                title={completeReady ? undefined : "Available after a SOP copy is uploaded"}
                onClick={() => void runForms("preview_complete")}
              >
                {busy === "preview_complete" ? "Preparing…" : "Preview Complete Packet"}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={busy !== null || !completeReady}
                title={completeReady ? undefined : "Available after a SOP copy is uploaded"}
                onClick={() => void runForms("download_complete")}
              >
                <Download className="size-3.5" />
                {busy === "download_complete" ? "Preparing…" : "Download Complete Packet"}
              </Button>
              <Button
                size="sm"
                disabled={busy !== null || !completeReady}
                title={completeReady ? undefined : "Available after a SOP copy is uploaded"}
                onClick={() => void runForms("print_complete")}
              >
                <Printer className="size-3.5" />
                {busy === "print_complete" ? "Preparing…" : "Print Complete Packet"}
              </Button>
            </>
          ) : null}
        </div>

        <p className="text-sm text-muted-foreground">
          Next action:{" "}
          <span className="font-medium text-foreground">
            {primaryAction === "print_forms"
              ? "Print Review Forms"
              : primaryAction === "print_complete"
                ? "Print Complete Packet"
                : primaryAction === "preview_complete"
                  ? "Preview Complete Packet"
                  : primaryAction === "assign"
                    ? "Confirm reviewer assignments"
                    : "Retry packet generation"}
          </span>
          {statuses.forms === "forms_ready" && statuses.sop !== "sop_ready"
            ? " · Add the current SOP from SharePoint to unlock the complete packet (forms alone are not a complete packet)."
            : null}
        </p>
      </div>
    </Panel>
  );
}
