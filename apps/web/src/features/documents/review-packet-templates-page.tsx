"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
import { PageHeader } from "@/components/common/page-header";
import { panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { TextField } from "@/features/admin/admin-shared";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  fetchProductionPacketTemplate,
  previewProductionPacketTemplate,
  printProductionPacketTemplate,
  resetProductionPacketTemplate,
  updateProductionPacketTemplate,
  type ReviewPacketTemplate,
  type ReviewPacketTemplateUpdateInput,
} from "./api";

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

function toDraft(row: ReviewPacketTemplate): ReviewPacketTemplateUpdateInput {
  return {
    packetTitle: row.packetTitle,
    reviewInstructions: row.reviewInstructions,
    showShift: row.showShift,
    showEmployeeName: row.showEmployeeName,
    showEmployeeNumber: row.showEmployeeNumber,
    showSignature: row.showSignature,
    showCompletionDate: row.showCompletionDate,
    feedbackEntriesPerPage: row.feedbackEntriesPerPage,
    defaultExtraFeedbackPages: row.defaultExtraFeedbackPages,
    showMocSection: row.showMocSection,
    showRfcField: row.showRfcField,
    showMocNumberField: row.showMocNumberField,
    showTrainingIdField: row.showTrainingIdField,
  };
}

function draftsEqual(
  a: ReviewPacketTemplateUpdateInput,
  b: ReviewPacketTemplateUpdateInput,
): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export function DocumentsReviewPacketTemplatesPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<ReviewPacketTemplateUpdateInput | null>(null);
  const [saved, setSaved] = useState<ReviewPacketTemplateUpdateInput | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [resetOpen, setResetOpen] = useState(false);
  const [discardOpen, setDiscardOpen] = useState(false);

  const template = useQuery({
    queryKey: ["documents", "review-packet-template", "production"],
    queryFn: fetchProductionPacketTemplate,
  });

  useEffect(() => {
    if (!template.data) return;
    const next = toDraft(template.data);
    setSaved(next);
    setDraft(next);
  }, [template.data]);

  const dirty = useMemo(() => {
    if (!draft || !saved) return false;
    return !draftsEqual(draft, saved);
  }, [draft, saved]);

  const save = useMutation({
    mutationFn: updateProductionPacketTemplate,
    onSuccess: (row) => {
      const next = toDraft(row);
      setSaved(next);
      setDraft(next);
      toast("success", "Template saved");
      void queryClient.invalidateQueries({
        queryKey: ["documents", "review-packet-template", "production"],
      });
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const reset = useMutation({
    mutationFn: resetProductionPacketTemplate,
    onSuccess: (row) => {
      const next = toDraft(row);
      setSaved(next);
      setDraft(next);
      setResetOpen(false);
      toast("success", "Template reset to defaults");
      void queryClient.invalidateQueries({
        queryKey: ["documents", "review-packet-template", "production"],
      });
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const setField = <K extends keyof ReviewPacketTemplateUpdateInput>(
    key: K,
    value: ReviewPacketTemplateUpdateInput[K],
  ) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  if (template.isError) {
    return (
      <EmptyState
        icon={Printer}
        title="Template could not be loaded"
        description={describeError(template.error)}
      />
    );
  }

  if (!draft || template.isPending) {
    return <p className="py-8 text-sm text-muted-foreground">Loading template…</p>;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Document Control"
        title={title}
        description={description}
        status={
          dirty ? (
            <StatusBadge tone="warning">Unsaved changes</StatusBadge>
          ) : (
            <StatusBadge tone="success">Saved</StatusBadge>
          )
        }
        actions={
          <span className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              disabled={busy !== null}
              onClick={() => {
                setBusy("preview");
                void previewProductionPacketTemplate(draft)
                  .then(() => toast("success", "Sample preview opened"))
                  .catch((error) => toast("error", describeError(error)))
                  .finally(() => setBusy(null));
              }}
            >
              {busy === "preview" ? "Preparing…" : "Preview Template"}
            </Button>
            <Button
              variant="outline"
              disabled={busy !== null}
              onClick={() => {
                setBusy("print");
                void printProductionPacketTemplate(draft)
                  .then(() =>
                    toast(
                      "success",
                      "Printer dialog opened",
                      "Choose a printer. This is a SAMPLE packet only.",
                    ),
                  )
                  .catch((error) => toast("error", describeError(error)))
                  .finally(() => setBusy(null));
              }}
            >
              <Printer className="size-3.5" />
              {busy === "print" ? "Preparing…" : "Print Test Packet"}
            </Button>
            <Button
              variant="outline"
              disabled={!dirty || save.isPending}
              onClick={() => setDiscardOpen(true)}
            >
              Reset Unsaved Changes
            </Button>
            <Button
              disabled={!dirty || save.isPending}
              onClick={() => save.mutate(draft)}
            >
              {save.isPending ? "Saving…" : "Save Template"}
            </Button>
          </span>
        }
      />

      <section className={cn(panelClassName, "space-y-4 p-4")}>
        <div className="space-y-1">
          <h2 className="text-sm font-semibold">Packet layout</h2>
          <p className="text-sm text-muted-foreground">
            Changes apply to new Production review packets after Save. Historical reviews and
            previously generated PDFs are not modified. Preview always uses labeled SAMPLE data.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <TextField
            label="Packet title"
            value={draft.packetTitle}
            onChange={(e) => setField("packetTitle", e.target.value)}
          />
          <TextField
            label="Feedback entries per page"
            type="number"
            value={String(draft.feedbackEntriesPerPage)}
            onChange={(e) =>
              setField(
                "feedbackEntriesPerPage",
                Math.min(20, Math.max(1, Number(e.target.value) || 1)),
              )
            }
          />
          <TextField
            label="Default additional feedback pages"
            type="number"
            value={String(draft.defaultExtraFeedbackPages)}
            onChange={(e) =>
              setField(
                "defaultExtraFeedbackPages",
                Math.min(10, Math.max(0, Number(e.target.value) || 0)),
              )
            }
          />
          <label className="block space-y-1 text-sm md:col-span-2">
            <span className="text-muted-foreground">Review instructions</span>
            <textarea
              className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              value={draft.reviewInstructions ?? ""}
              onChange={(e) => setField("reviewInstructions", e.target.value || null)}
              placeholder="Optional instructions printed on the cover sheet"
            />
          </label>
        </div>

        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Employee acknowledgment columns</legend>
          <div className="flex flex-wrap gap-4 text-sm">
            {(
              [
                ["showShift", "Shift"],
                ["showEmployeeName", "Employee name"],
                ["showEmployeeNumber", "Employee number"],
                ["showSignature", "Signature line"],
                ["showCompletionDate", "Completion date"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="inline-flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={draft[key]}
                  onChange={(e) => setField(key, e.target.checked)}
                />
                {label}
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">MOC / RFC / Training</legend>
          <div className="flex flex-wrap gap-4 text-sm">
            {(
              [
                ["showMocSection", "Show MOC section"],
                ["showRfcField", "RFC Number"],
                ["showMocNumberField", "MOC Number"],
                ["showTrainingIdField", "Training ID"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="inline-flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={draft[key]}
                  disabled={key !== "showMocSection" && !draft.showMocSection}
                  onChange={(e) => setField(key, e.target.checked)}
                />
                {label}
              </label>
            ))}
          </div>
        </fieldset>

        <div className="flex flex-wrap gap-2 border-t pt-4">
          <Button
            variant="outline"
            disabled={busy !== null || save.isPending}
            onClick={() => {
              setBusy("preview-changes");
              void previewProductionPacketTemplate(draft)
                .then(() => toast("success", "Preview changes opened", "SAMPLE data only"))
                .catch((error) => toast("error", describeError(error)))
                .finally(() => setBusy(null));
            }}
          >
            {busy === "preview-changes" ? "Preparing…" : "Preview Changes"}
          </Button>
          <Button variant="ghost" disabled={reset.isPending} onClick={() => setResetOpen(true)}>
            Reset saved settings to defaults…
          </Button>
        </div>
      </section>

      <Dialog
        open={discardOpen}
        onClose={() => setDiscardOpen(false)}
        title="Reset unsaved changes?"
        description="Discard draft edits and restore the last saved template settings."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setDiscardOpen(false)}>
            Cancel
          </Button>
          <Button
            onClick={() => {
              if (saved) setDraft(saved);
              setDiscardOpen(false);
              toast("info", "Unsaved changes discarded");
            }}
          >
            Discard changes
          </Button>
        </div>
      </Dialog>

      <Dialog
        open={resetOpen}
        onClose={() => setResetOpen(false)}
        title="Reset saved template settings?"
        description="This overwrites the saved Production packet template with built-in defaults. Historical reviews are not changed."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setResetOpen(false)}>
            Cancel
          </Button>
          <Button disabled={reset.isPending} onClick={() => reset.mutate()}>
            {reset.isPending ? "Resetting…" : "Confirm reset"}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
