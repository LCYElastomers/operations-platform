"use client";

import { ExternalLink, MoreHorizontal } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import { panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Desktop column template shared by register and review list headers/rows. */
export const DOCUMENT_LIST_GRID =
  "xl:grid-cols-[9.5rem_minmax(0,1.6fr)_7.5rem_7rem_minmax(12rem,auto)]";

export function complianceTone(code: string): "danger" | "warning" | "success" | "neutral" {
  if (code === "overdue") return "danger";
  if (code === "due_soon") return "warning";
  if (code === "current") return "success";
  return "neutral";
}

export function statusTone(code: string): "success" | "warning" | "neutral" | "info" {
  if (code === "active") return "success";
  if (code === "draft") return "info";
  if (code === "archived") return "neutral";
  return "warning";
}

export function workflowTone(status: string | null | undefined): "info" | "warning" | "success" | "neutral" {
  if (!status) return "neutral";
  if (status === "completed") return "success";
  if (status === "changes_required" || status === "pending_approval") return "warning";
  if (status === "ready_for_signoff") return "info";
  return "info";
}

export function MetaChip({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex max-w-full truncate text-xs text-muted-foreground">{children}</span>
  );
}

export function DocumentComplianceBadge({
  code,
  label,
}: {
  code: string;
  label: string;
}) {
  return <StatusBadge tone={complianceTone(code)}>{label}</StatusBadge>;
}

export function DocumentWorkflowBadge({
  status,
  label,
}: {
  status: string | null | undefined;
  label: string | null | undefined;
}) {
  if (!status || !label) {
    return <span className="text-sm text-muted-foreground">—</span>;
  }
  return <StatusBadge tone={workflowTone(status)}>{label}</StatusBadge>;
}

export type DocumentRowMenuItem = {
  label: string;
  onClick: () => void;
  disabled?: boolean;
};

/**
 * Compact action cluster matching Production SOP Register:
 * primary buttons + optional SharePoint link + overflow menu.
 */
export function DocumentRowActions({
  primary,
  sharepointUrl,
  menuItems = [],
}: {
  primary?: React.ReactNode;
  sharepointUrl?: string | null;
  menuItems?: DocumentRowMenuItem[];
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const hasMore = menuItems.length > 0;

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="flex min-w-0 flex-wrap items-center justify-end gap-1">
      {primary}
      {sharepointUrl ? (
        <a
          href={sharepointUrl}
          target="_blank"
          rel="noopener noreferrer"
          className={cn(buttonVariants({ size: "sm", variant: "ghost" }), "pointer-coarse:h-11")}
        >
          <ExternalLink className="size-3.5" />
          <span className="hidden sm:inline">Open Document</span>
          <span className="sm:hidden">Open</span>
        </a>
      ) : null}
      {hasMore ? (
        <div ref={root} className="relative">
          <Button
            ref={trigger}
            size="sm"
            variant="ghost"
            className="pointer-coarse:h-11"
            aria-haspopup="menu"
            aria-expanded={open}
            aria-controls={open ? `${id}-menu` : undefined}
            aria-label="More actions"
            onClick={() => setOpen((current) => !current)}
          >
            <MoreHorizontal className="size-4" />
            <span className="hidden sm:inline">More</span>
          </Button>
          {open ? (
            <div
              id={`${id}-menu`}
              role="menu"
              aria-label="More document actions"
              className="absolute right-0 z-40 mt-1 w-44 rounded-md border bg-card p-1 shadow-lg"
            >
              {menuItems.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  role="menuitem"
                  disabled={item.disabled}
                  className="flex w-full items-center rounded-sm px-3 py-2 text-left text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none disabled:opacity-50 pointer-coarse:py-3"
                  onClick={() => {
                    setOpen(false);
                    item.onClick();
                  }}
                >
                  {item.label}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export type DocumentListRowProps = {
  documentNumber: string;
  title: string;
  departmentName: string;
  dueNext: string | null;
  dueLabel?: string;
  scheduleCode: string;
  scheduleLabel: string;
  /** Secondary meta chips (type, classification, reviewer, frequency, …). */
  secondary?: string[];
  /** Extra line under meta (owner, plant area, assignment progress, …). */
  detailLine?: string | null;
  badges?: React.ReactNode;
  actions: React.ReactNode;
};

/**
 * Responsive document row matching Production SOP Register:
 * mobile card → tablet split → xl five-column grid.
 */
export function DocumentListRow({
  documentNumber,
  title,
  departmentName,
  dueNext,
  dueLabel = "Next review",
  scheduleCode,
  scheduleLabel,
  secondary = [],
  detailLine,
  badges,
  actions,
}: DocumentListRowProps) {
  const scheduleBadge = (
    <DocumentComplianceBadge code={scheduleCode} label={scheduleLabel} />
  );

  return (
    <li className="border-b border-border last:border-b-0">
      {/* Mobile card */}
      <div className="space-y-3 p-4 md:hidden">
        <div className="min-w-0 space-y-1">
          <p
            className="truncate font-mono text-xs font-semibold tracking-tight"
            title={documentNumber}
          >
            {documentNumber}
          </p>
          <p className="text-sm font-medium leading-snug wrap-break-word">{title}</p>
          <p className="text-xs text-muted-foreground">{departmentName}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {scheduleBadge}
          <span className="text-sm tabular-nums">
            <span className="text-muted-foreground">{dueLabel} </span>
            {dueNext ?? "—"}
          </span>
          {badges}
        </div>
        {secondary.length > 0 ? (
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {secondary.map((item) => (
              <MetaChip key={item}>{item}</MetaChip>
            ))}
          </div>
        ) : null}
        {detailLine ? (
          <p className="text-xs text-muted-foreground wrap-break-word">{detailLine}</p>
        ) : null}
        {actions}
      </div>

      {/* Tablet / narrow desktop */}
      <div className="hidden gap-3 p-4 md:grid md:grid-cols-[minmax(0,1fr)_auto] xl:hidden">
        <div className="min-w-0 space-y-1.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
            <p
              className="max-w-full truncate font-mono text-xs font-semibold"
              title={documentNumber}
            >
              {documentNumber}
            </p>
            {scheduleBadge}
            {badges}
          </div>
          <p className="text-sm font-medium leading-snug wrap-break-word">{title}</p>
          <p className="text-xs text-muted-foreground">
            {departmentName}
            <span className="mx-1.5 text-border">·</span>
            {dueLabel} {dueNext ?? "—"}
          </p>
          {secondary.length > 0 ? (
            <div className="flex flex-wrap gap-x-3 gap-y-1">
              {secondary.map((item) => (
                <MetaChip key={item}>{item}</MetaChip>
              ))}
            </div>
          ) : null}
          {detailLine ? (
            <p className="text-xs text-muted-foreground wrap-break-word">{detailLine}</p>
          ) : null}
        </div>
        <div className="shrink-0 self-start">{actions}</div>
      </div>

      {/* Desktop ≥1280 */}
      <div
        className={cn(
          "hidden xl:grid xl:items-center xl:gap-4 xl:px-4 xl:py-3",
          DOCUMENT_LIST_GRID,
        )}
      >
        <p className="min-w-0 truncate font-mono text-xs font-semibold" title={documentNumber}>
          {documentNumber}
        </p>
        <div className="min-w-0 space-y-1">
          <p className="truncate text-sm font-medium" title={title}>
            {title}
          </p>
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <span className="truncate text-xs text-muted-foreground">{departmentName}</span>
            {secondary.length > 0 ? (
              <>
                <span className="text-border" aria-hidden>
                  ·
                </span>
                {secondary.map((item, index) => (
                  <span key={item} className="contents">
                    {index > 0 ? (
                      <span className="text-border" aria-hidden>
                        ·
                      </span>
                    ) : null}
                    <MetaChip>{item}</MetaChip>
                  </span>
                ))}
              </>
            ) : null}
            {badges}
          </div>
          {detailLine ? (
            <p className="truncate text-xs text-muted-foreground" title={detailLine}>
              {detailLine}
            </p>
          ) : null}
        </div>
        <div>{scheduleBadge}</div>
        <p className="text-sm tabular-nums text-foreground">{dueNext ?? "—"}</p>
        {actions}
      </div>
    </li>
  );
}

export function DocumentListHeader({
  dueColumnLabel = "Next review",
}: {
  dueColumnLabel?: string;
}) {
  return (
    <div
      className={cn(
        "mb-2 hidden items-center gap-4 px-4 text-xs font-medium text-muted-foreground xl:grid",
        DOCUMENT_LIST_GRID,
      )}
    >
      <span>Document number</span>
      <span>Title</span>
      <span>Review status</span>
      <span>{dueColumnLabel}</span>
      <span className="text-right">Actions</span>
    </div>
  );
}

export function DocumentListSkeleton() {
  return (
    <ul className={cn(panelClassName, "overflow-hidden")} aria-busy="true" aria-label="Loading">
      {Array.from({ length: 6 }).map((_, index) => (
        <li key={index} className="border-b border-border px-4 py-4 last:border-b-0">
          <div className="animate-pulse space-y-2">
            <div className="h-3 w-28 rounded bg-muted" />
            <div className="h-4 w-3/4 max-w-md rounded bg-muted" />
            <div className="h-3 w-48 rounded bg-muted" />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function DocumentListShell({
  children,
  countLabel,
  dueColumnLabel,
}: {
  children: React.ReactNode;
  countLabel: string;
  dueColumnLabel?: string;
}) {
  return (
    <div className="min-w-0">
      <DocumentListHeader dueColumnLabel={dueColumnLabel} />
      <ul className={cn(panelClassName, "min-w-0 overflow-hidden")}>{children}</ul>
      <p className="mt-2 text-xs text-muted-foreground tabular-nums">{countLabel}</p>
    </div>
  );
}
