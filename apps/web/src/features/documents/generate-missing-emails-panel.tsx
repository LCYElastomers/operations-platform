"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  applyGenerateMissingEmails,
  previewGenerateMissingEmails,
  type GenerateMissingEmailsPreviewRow,
} from "./api";

type DraftRow = {
  selected: boolean;
  email: string;
};

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return error instanceof Error ? error.message : "Generate missing emails failed.";
}

function statusTone(
  status: string,
): "success" | "warning" | "danger" | "neutral" | "info" {
  if (status === "ok") return "success";
  if (status === "duplicate") return "danger";
  if (status === "ambiguous" || status === "missing_name" || status === "invalid") {
    return "warning";
  }
  return "neutral";
}

export function GenerateMissingEmailsPanel() {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [drafts, setDrafts] = useState<Record<number, DraftRow>>({});

  const preview = useQuery({
    queryKey: ["documents", "generate-missing-emails", "preview"],
    queryFn: previewGenerateMissingEmails,
    enabled: open,
  });

  useEffect(() => {
    if (!preview.data) return;
    const next: Record<number, DraftRow> = {};
    for (const row of preview.data.rows) {
      next[row.employeeId] = {
        selected: row.selectable,
        email: row.proposedEmail ?? "",
      };
    }
    setDrafts(next);
  }, [preview.data]);

  const apply = useMutation({
    mutationFn: applyGenerateMissingEmails,
    onSuccess: (result) => {
      toast(
        "success",
        "Generated emails applied",
        `${result.appliedCount} saved as unverified. ${result.skippedCount} skipped. No notifications were sent.`,
      );
      void queryClient.invalidateQueries({ queryKey: ["documents", "review-employees"] });
      void queryClient.invalidateQueries({
        queryKey: ["documents", "generate-missing-emails", "preview"],
      });
    },
    onError: (error) => {
      toast("error", "Apply failed", describeError(error));
    },
  });

  const rows = preview.data?.rows ?? [];
  const selectedCount = useMemo(
    () =>
      rows.filter((row) => {
        const draft = drafts[row.employeeId];
        return draft?.selected && draft.email.trim();
      }).length,
    [drafts, rows],
  );

  const columns = useMemo<DataTableColumn<GenerateMissingEmailsPreviewRow>[]>(
    () => [
      {
        id: "select",
        header: "Accept",
        enableSorting: false,
        cell: ({ row }) => {
          const draft = drafts[row.original.employeeId];
          const canSelect =
            row.original.selectable ||
            Boolean(draft?.email.trim() && row.original.validationStatus !== "has_email");
          return (
            <input
              type="checkbox"
              className="size-4"
              disabled={!canSelect || apply.isPending}
              checked={Boolean(draft?.selected)}
              onChange={(e) =>
                setDrafts((prev) => ({
                  ...prev,
                  [row.original.employeeId]: {
                    selected: e.target.checked,
                    email: prev[row.original.employeeId]?.email ?? row.original.proposedEmail ?? "",
                  },
                }))
              }
              aria-label={`Accept email for ${row.original.fullName}`}
            />
          );
        },
      },
      {
        accessorKey: "fullName",
        header: "Employee",
        cell: ({ row }) => (
          <span className="flex flex-col">
            <span className="font-medium">{row.original.fullName}</span>
            <span className="text-xs text-muted-foreground">
              {[row.original.firstName, row.original.lastName].filter(Boolean).join(" ") || "—"}
            </span>
          </span>
        ),
      },
      {
        accessorKey: "employeeNumber",
        header: "Employee #",
        cell: ({ row }) => row.original.employeeNumber ?? "—",
      },
      {
        id: "proposed",
        header: "Proposed email",
        cell: ({ row }) => (
          <input
            className="w-full min-w-[14rem] rounded-md border border-input bg-background px-2 py-1 text-sm"
            value={drafts[row.original.employeeId]?.email ?? ""}
            disabled={apply.isPending}
            placeholder="firstname.lastname@lcygroup.com"
            onChange={(e) =>
              setDrafts((prev) => ({
                ...prev,
                [row.original.employeeId]: {
                  selected: prev[row.original.employeeId]?.selected ?? false,
                  email: e.target.value,
                },
              }))
            }
          />
        ),
      },
      {
        id: "existing",
        header: "Existing / source",
        cell: ({ row }) => (
          <span className="text-sm text-muted-foreground">
            {row.original.existingEmail
              ? `${row.original.existingEmail} (${row.original.existingEmailOriginLabel ?? "—"})`
              : "None"}
          </span>
        ),
      },
      {
        id: "status",
        header: "Validation",
        cell: ({ row }) => (
          <span className="flex flex-col gap-1">
            <StatusBadge tone={statusTone(row.original.validationStatus)}>
              {row.original.validationStatusLabel}
            </StatusBadge>
            {row.original.validationReason ? (
              <span className="text-xs text-muted-foreground">{row.original.validationReason}</span>
            ) : null}
          </span>
        ),
      },
    ],
    [apply.isPending, drafts],
  );

  const selectAllReady = () => {
    setDrafts((prev) => {
      const next = { ...prev };
      for (const row of rows) {
        if (!row.selectable) continue;
        next[row.employeeId] = {
          selected: true,
          email: next[row.employeeId]?.email || row.proposedEmail || "",
        };
      }
      return next;
    });
  };

  const clearSelection = () => {
    setDrafts((prev) => {
      const next: Record<number, DraftRow> = {};
      for (const [id, draft] of Object.entries(prev)) {
        next[Number(id)] = { ...draft, selected: false };
      }
      return next;
    });
  };

  return (
    <section className={cn(panelClassName, "space-y-4 p-4")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-base font-semibold tracking-tight">Generate Missing Emails</h2>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Propose <span className="font-medium">firstname.lastname@lcygroup.com</span> for
            employees without an address. Review and approve before saving. Generated addresses
            stay unverified and do not trigger notifications.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            setOpen((value) => !value);
          }}
        >
          <Mail className="size-4" />
          {open ? "Hide preview" : "Generate Missing Emails"}
        </Button>
      </div>

      {open ? (
        <div className="space-y-3">
          {preview.isError ? (
            <EmptyState
              icon={Mail}
              title="Preview could not be loaded"
              description={describeError(preview.error)}
            />
          ) : (
            <>
              <div className="flex flex-wrap gap-3 text-sm text-muted-foreground">
                <span>Missing: {preview.data?.totalMissing ?? "—"}</span>
                <span>Ready: {preview.data?.proposableCount ?? "—"}</span>
                <span>Ambiguous: {preview.data?.ambiguousCount ?? "—"}</span>
                <span>Conflicts: {preview.data?.conflictCount ?? "—"}</span>
                <span>Selected: {selectedCount}</span>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={preview.isPending || apply.isPending}
                  onClick={() => void preview.refetch()}
                >
                  Refresh preview
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!rows.some((row) => row.selectable) || apply.isPending}
                  onClick={selectAllReady}
                >
                  Select all ready
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={selectedCount === 0 || apply.isPending}
                  onClick={clearSelection}
                >
                  Clear selection
                </Button>
                <Button
                  size="sm"
                  disabled={selectedCount === 0 || apply.isPending}
                  onClick={() => {
                    const items = rows
                      .map((row) => {
                        const draft = drafts[row.employeeId];
                        if (!draft?.selected) return null;
                        const email = draft.email.trim();
                        if (!email) return null;
                        return { employeeId: row.employeeId, email };
                      })
                      .filter((item): item is { employeeId: number; email: string } => item != null);
                    apply.mutate(items);
                  }}
                >
                  {apply.isPending ? "Applying…" : `Apply approved (${selectedCount})`}
                </Button>
              </div>
              <DataTable
                columns={columns}
                data={rows}
                loading={preview.isPending}
                enableSorting={false}
                caption="Proposed LCY emails for employees without an address"
                emptyState={
                  <EmptyState
                    variant="plain"
                    icon={Mail}
                    title="No missing emails"
                    description="Every roster employee already has an email address, or the roster is empty."
                  />
                }
              />
            </>
          )}
        </div>
      ) : null}
    </section>
  );
}
