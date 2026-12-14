"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ClipboardList,
  ExternalLink,
  MoreHorizontal,
  Plus,
  SlidersHorizontal,
} from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
import { FilterBar, FilterInput, FilterSelect } from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
import { DocumentsWorkspaceHeader } from "@/features/documents/workspace-header";
import { panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { TextField } from "@/features/admin/admin-shared";
import { usePermissions } from "@/features/auth/use-session";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import {
  archiveControlledDocument,
  confirmControlledDocumentMetadata,
  createControlledDocument,
  fetchClassificationReference,
  fetchControlledDocuments,
  fetchDepartmentReference,
  fetchDocumentTypes,
  restoreControlledDocument,
  updateControlledDocument,
  type ControlledDocument,
  type DocumentClassification,
  type DocumentStatus,
  type ReviewCompliance,
  type ReviewFrequencyUnit,
} from "./api";
import { PRODUCTION_DEPARTMENT_CODE, workspaceToDepartmentScope } from "./workspace";

type Draft = {
  documentNumber: string;
  title: string;
  departmentId: string;
  documentType: string;
  classificationId: string;
  revision: string;
  revisionEffectiveDate: string;
  reviewFrequencyDays: string;
  reviewFrequencyUnit: ReviewFrequencyUnit;
  dueNext: string;
  lastCompletedOn: string;
  documentOwner: string;
  sharepointUrl: string;
  notes: string;
  status: string;
  scheduleChangeReason: string;
  requiresSecondaryApproval: boolean;
};

const EMPTY_DRAFT: Draft = {
  documentNumber: "",
  title: "",
  departmentId: "",
  documentType: "sop",
  classificationId: "",
  revision: "New",
  revisionEffectiveDate: "",
  reviewFrequencyDays: "1",
  reviewFrequencyUnit: "years",
  dueNext: "",
  lastCompletedOn: "",
  documentOwner: "",
  sharepointUrl: "",
  notes: "",
  status: "active",
  scheduleChangeReason: "",
  requiresSecondaryApproval: false,
};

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

function complianceTone(code: string): "danger" | "warning" | "success" | "neutral" {
  if (code === "overdue") return "danger";
  if (code === "due_soon") return "warning";
  if (code === "current") return "success";
  return "neutral";
}

function statusTone(code: string): "success" | "warning" | "neutral" | "info" {
  if (code === "active") return "success";
  if (code === "draft") return "info";
  if (code === "archived") return "neutral";
  return "warning";
}

function toDraft(row: ControlledDocument): Draft {
  return {
    documentNumber: row.documentNumber,
    title: row.title,
    departmentId: String(row.departmentId),
    documentType: row.documentType,
    classificationId: row.classificationId != null ? String(row.classificationId) : "",
    revision: row.revision ?? "",
    revisionEffectiveDate: row.revisionEffectiveDate ?? "",
    reviewFrequencyDays:
      row.reviewFrequencyDays == null ? "" : String(row.reviewFrequencyDays),
    reviewFrequencyUnit: (row.reviewFrequencyUnit as ReviewFrequencyUnit) || "days",
    dueNext: row.dueNext ?? "",
    lastCompletedOn: row.lastCompletedOn ?? "",
    documentOwner: row.documentOwner,
    sharepointUrl: row.sharepointUrl ?? "",
    notes: row.notes ?? "",
    status: row.status === "archived" ? "active" : row.status,
    scheduleChangeReason: "",
    requiresSecondaryApproval: row.requiresSecondaryApproval,
  };
}

function payloadFromDraft(form: Draft) {
  const frequencyRaw = form.reviewFrequencyDays.trim();
  return {
    documentNumber: form.documentNumber,
    title: form.title,
    departmentId: Number(form.departmentId),
    documentType: form.documentType,
    classificationId: form.classificationId ? Number(form.classificationId) : null,
    revision: form.revision.trim() ? form.revision.trim() : null,
    revisionEffectiveDate: form.revisionEffectiveDate || null,
    reviewFrequencyDays: frequencyRaw ? Number(frequencyRaw) : null,
    reviewFrequencyUnit: form.reviewFrequencyUnit,
    dueNext: form.dueNext || null,
    lastCompletedOn: form.lastCompletedOn || null,
    documentOwner: form.documentOwner,
    sharepointUrl: form.sharepointUrl || null,
    notes: form.notes.trim() ? form.notes : null,
    status: form.status,
    requiresSecondaryApproval: form.requiresSecondaryApproval,
  };
}

function MetaChip({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex max-w-full truncate text-xs text-muted-foreground">
      {children}
    </span>
  );
}

function DocumentRowActions({
  doc,
  canEdit,
  canArchive,
  restorePending,
  onDetails,
  onEdit,
  onArchive,
  onRestore,
}: {
  doc: ControlledDocument;
  canEdit: boolean;
  canArchive: boolean;
  restorePending: boolean;
  onDetails: () => void;
  onEdit: () => void;
  onArchive: () => void;
  onRestore: () => void;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const showArchive = canArchive && doc.status !== "archived";
  const showRestore = canArchive && doc.status === "archived";
  const hasMore = showArchive || showRestore;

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
      <Button size="sm" variant="ghost" className="pointer-coarse:h-11" onClick={onDetails}>
        Details
      </Button>
      {canEdit && doc.status !== "archived" ? (
        <Button size="sm" variant="ghost" className="pointer-coarse:h-11" onClick={onEdit}>
          Edit
        </Button>
      ) : null}
      {doc.sharepointUrl ? (
        <a
          href={doc.sharepointUrl}
          target="_blank"
          rel="noopener noreferrer"
          className={cn(
            buttonVariants({ size: "sm", variant: "ghost" }),
            "pointer-coarse:h-11",
          )}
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
              {showArchive ? (
                <button
                  type="button"
                  role="menuitem"
                  className="flex w-full items-center rounded-sm px-3 py-2 text-left text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none pointer-coarse:py-3"
                  onClick={() => {
                    setOpen(false);
                    onArchive();
                  }}
                >
                  Archive
                </button>
              ) : null}
              {showRestore ? (
                <button
                  type="button"
                  role="menuitem"
                  disabled={restorePending}
                  className="flex w-full items-center rounded-sm px-3 py-2 text-left text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none disabled:opacity-50 pointer-coarse:py-3"
                  onClick={() => {
                    setOpen(false);
                    onRestore();
                  }}
                >
                  Restore
                </button>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function DocumentListItem({
  doc,
  canEdit,
  canArchive,
  restorePending,
  onDetails,
  onEdit,
  onArchive,
  onRestore,
}: {
  doc: ControlledDocument;
  canEdit: boolean;
  canArchive: boolean;
  restorePending: boolean;
  onDetails: () => void;
  onEdit: () => void;
  onArchive: () => void;
  onRestore: () => void;
}) {
  const secondary = [
    doc.documentTypeLabel,
    doc.classificationName,
    `Rev ${doc.revisionLabel}`,
    doc.reviewFrequencyLabel,
  ].filter(Boolean);

  return (
    <li className="border-b border-border last:border-b-0">
      {/* Mobile card */}
      <div className="space-y-3 p-4 md:hidden">
        <div className="min-w-0 space-y-1">
          <p
            className="truncate font-mono text-xs font-semibold tracking-tight"
            title={doc.documentNumber}
          >
            {doc.documentNumber}
          </p>
          <p className="text-sm font-medium leading-snug wrap-break-word">{doc.title}</p>
          <p className="text-xs text-muted-foreground">{doc.departmentName}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone={complianceTone(doc.reviewCompliance)}>
            {doc.reviewComplianceLabel}
          </StatusBadge>
          <span className="text-sm tabular-nums">
            <span className="text-muted-foreground">Next review </span>
            {doc.dueNext ?? "—"}
          </span>
          {doc.status !== "active" ? (
            <StatusBadge tone={statusTone(doc.status)}>{doc.statusLabel}</StatusBadge>
          ) : null}
          {doc.metadataVerificationStatus === "needs_verification" ? (
            <StatusBadge tone="warning">{doc.metadataVerificationStatusLabel}</StatusBadge>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-x-3 gap-y-1">
          {secondary.map((item) => (
            <MetaChip key={item}>{item}</MetaChip>
          ))}
        </div>
        <DocumentRowActions
          doc={doc}
          canEdit={canEdit}
          canArchive={canArchive}
          restorePending={restorePending}
          onDetails={onDetails}
          onEdit={onEdit}
          onArchive={onArchive}
          onRestore={onRestore}
        />
      </div>

      {/* Tablet / narrow desktop */}
      <div className="hidden gap-3 p-4 md:grid md:grid-cols-[minmax(0,1fr)_auto] xl:hidden">
        <div className="min-w-0 space-y-1.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
            <p
              className="max-w-full truncate font-mono text-xs font-semibold"
              title={doc.documentNumber}
            >
              {doc.documentNumber}
            </p>
            <StatusBadge tone={complianceTone(doc.reviewCompliance)}>
              {doc.reviewComplianceLabel}
            </StatusBadge>
            {doc.status !== "active" ? (
              <StatusBadge tone={statusTone(doc.status)}>{doc.statusLabel}</StatusBadge>
            ) : null}
            {doc.metadataVerificationStatus === "needs_verification" ? (
              <StatusBadge tone="warning">{doc.metadataVerificationStatusLabel}</StatusBadge>
            ) : null}
          </div>
          <p className="text-sm font-medium leading-snug wrap-break-word">{doc.title}</p>
          <p className="text-xs text-muted-foreground">
            {doc.departmentName}
            <span className="mx-1.5 text-border">·</span>
            Next review {doc.dueNext ?? "—"}
          </p>
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {secondary.map((item) => (
              <MetaChip key={item}>{item}</MetaChip>
            ))}
          </div>
        </div>
        <div className="shrink-0 self-start">
          <DocumentRowActions
            doc={doc}
            canEdit={canEdit}
            canArchive={canArchive}
            restorePending={restorePending}
            onDetails={onDetails}
            onEdit={onEdit}
            onArchive={onArchive}
            onRestore={onRestore}
          />
        </div>
      </div>

      {/* Desktop ≥1280 */}
      <div className="hidden xl:grid xl:grid-cols-[9.5rem_minmax(0,1.6fr)_7.5rem_7rem_minmax(12rem,auto)] xl:items-center xl:gap-4 xl:px-4 xl:py-3">
        <p
          className="min-w-0 truncate font-mono text-xs font-semibold"
          title={doc.documentNumber}
        >
          {doc.documentNumber}
        </p>
        <div className="min-w-0 space-y-1">
          <p className="truncate text-sm font-medium" title={doc.title}>
            {doc.title}
          </p>
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <span className="truncate text-xs text-muted-foreground">{doc.departmentName}</span>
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
            {doc.status !== "active" ? (
              <StatusBadge tone={statusTone(doc.status)}>{doc.statusLabel}</StatusBadge>
            ) : null}
            {doc.metadataVerificationStatus === "needs_verification" ? (
              <StatusBadge tone="warning">{doc.metadataVerificationStatusLabel}</StatusBadge>
            ) : null}
          </div>
          {doc.documentOwner ? (
            <p className="truncate text-xs text-muted-foreground" title={doc.documentOwner}>
              Owner {doc.documentOwner}
            </p>
          ) : null}
        </div>
        <div>
          <StatusBadge tone={complianceTone(doc.reviewCompliance)}>
            {doc.reviewComplianceLabel}
          </StatusBadge>
        </div>
        <p className="text-sm tabular-nums text-foreground">{doc.dueNext ?? "—"}</p>
        <DocumentRowActions
          doc={doc}
          canEdit={canEdit}
          canArchive={canArchive}
          restorePending={restorePending}
          onDetails={onDetails}
          onEdit={onEdit}
          onArchive={onArchive}
          onRestore={onRestore}
        />
      </div>
    </li>
  );
}

function DocumentListSkeleton() {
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

export function DocumentsRegisterPage({
  title,
  description,
  workspace = "all",
  defaultDocumentType = "",
  lockDepartmentScope = false,
}: {
  title: string;
  description?: string;
  workspace?: "all" | "production" | "departments";
  /** When set (e.g. "sop"), seeds the type filter. */
  defaultDocumentType?: string;
  /** Hide department filter when the workspace already scopes departments. */
  lockDepartmentScope?: boolean;
}) {
  const { has } = usePermissions();
  const queryClient = useQueryClient();
  const canCreate = has("documentControl.create");
  const canEdit = has("documentControl.edit");
  const canArchive = has("documentControl.archive");

  const [q, setQ] = useState("");
  const [draftQ, setDraftQ] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [documentType, setDocumentType] = useState(defaultDocumentType);
  const [classificationId, setClassificationId] = useState("");
  const [reviewStatus, setReviewStatus] = useState<ReviewCompliance | "all">("all");
  const [status, setStatus] = useState<DocumentStatus | "all">("active");
  const [creating, setCreating] = useState(false);
  const [viewing, setViewing] = useState<ControlledDocument | null>(null);
  const [editing, setEditing] = useState<ControlledDocument | null>(null);
  const [archiving, setArchiving] = useState<ControlledDocument | null>(null);
  const [archiveReason, setArchiveReason] = useState("");
  const [form, setForm] = useState<Draft>(EMPTY_DRAFT);
  const [formError, setFormError] = useState<unknown>(null);

  const departments = useQuery({
    queryKey: ["documents", "departments", "reference"],
    queryFn: fetchDepartmentReference,
  });
  const classifications = useQuery({
    queryKey: ["documents", "classifications", "reference"],
    queryFn: fetchClassificationReference,
  });
  const types = useQuery({
    queryKey: ["documents", "document-types"],
    queryFn: fetchDocumentTypes,
  });
  const departmentScope = workspaceToDepartmentScope(workspace);
  const scopedDepartments = (departments.data?.departments ?? []).filter((d) => {
    if (workspace === "production") return d.code === PRODUCTION_DEPARTMENT_CODE;
    if (workspace === "departments") return d.code !== PRODUCTION_DEPARTMENT_CODE;
    return true;
  });

  const documents = useQuery({
    queryKey: [
      "documents",
      "controlled-documents",
      {
        q,
        departmentId,
        departmentScope,
        documentType,
        classificationId,
        reviewStatus,
        status,
        workspace,
      },
    ],
    queryFn: () =>
      fetchControlledDocuments({
        q: q || undefined,
        departmentId: departmentId ? Number(departmentId) : undefined,
        departmentScope,
        documentType: documentType || undefined,
        classificationId: classificationId ? Number(classificationId) : undefined,
        reviewStatus,
        status,
      }),
  });

  const invalidate = () =>
    void queryClient.invalidateQueries({ queryKey: ["documents", "controlled-documents"] });

  const create = useMutation({
    mutationFn: createControlledDocument,
    onSuccess: () => {
      toast("success", "Document created");
      setCreating(false);
      setForm(EMPTY_DRAFT);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Parameters<typeof updateControlledDocument>[1] }) =>
      updateControlledDocument(id, body),
    onSuccess: () => {
      toast("success", "Document updated");
      setEditing(null);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const archive = useMutation({
    mutationFn: ({ id, version, reason }: { id: number; version: number; reason: string }) =>
      archiveControlledDocument(id, { version, reason }),
    onSuccess: () => {
      toast("success", "Document archived");
      setArchiving(null);
      setArchiveReason("");
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const restore = useMutation({
    mutationFn: (row: ControlledDocument) =>
      restoreControlledDocument(row.id, { version: row.version }),
    onSuccess: () => {
      toast("success", "Document restored");
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const confirmMetadata = useMutation({
    mutationFn: (row: ControlledDocument) =>
      confirmControlledDocumentMetadata(row.id, { version: row.version }),
    onSuccess: (row) => {
      toast("success", "Metadata marked verified");
      setViewing(row);
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const clearFilters = () => {
    setDraftQ("");
    setQ("");
    setDepartmentId("");
    setDocumentType(defaultDocumentType);
    setClassificationId("");
    setReviewStatus("all");
    setStatus("active");
  };

  const secondaryFiltersActive =
    Boolean(documentType) || Boolean(classificationId) || status !== "active";

  const filtersActive =
    Boolean(q) ||
    Boolean(departmentId) ||
    Boolean(documentType) ||
    Boolean(classificationId) ||
    reviewStatus !== "all" ||
    status !== "active";

  const departmentOptions = [
    {
      value: "",
      label:
        workspace === "production"
          ? "Production"
          : workspace === "departments"
            ? "All non-Production departments"
            : "All departments",
    },
    ...(scopedDepartments.map((d) => ({
      value: String(d.id),
      label: d.name,
    })) ?? []),
  ];
  const typeOptions = [
    { value: "", label: "All types" },
    ...(types.data?.documentTypes.map((t) => ({ value: t.code, label: t.name })) ?? []),
  ];
  const classificationOptions = [
    { value: "", label: "All classifications" },
    ...(classifications.data?.classifications.map((c) => ({
      value: String(c.id),
      label: c.name,
    })) ?? []),
  ];

  const rows = documents.data?.documents ?? [];

  const headerActions = canCreate ? (
    <Button
      className="pointer-coarse:h-11"
      onClick={() => {
        setCreating(true);
        const preferredDept =
          scopedDepartments.find((d) =>
            workspace === "production" ? d.code === PRODUCTION_DEPARTMENT_CODE : true,
          ) ?? scopedDepartments[0];
        setForm({
          ...EMPTY_DRAFT,
          documentType: defaultDocumentType || types.data?.defaultCode || "sop",
          departmentId: preferredDept ? String(preferredDept.id) : "",
          classificationId: classifications.data?.classifications[0]
            ? String(classifications.data.classifications[0].id)
            : "",
        });
        setFormError(null);
      }}
    >
      <Plus />
      Add Document
    </Button>
  ) : undefined;

  return (
    <div className="min-w-0 space-y-5">
      {workspace === "all" ? (
        <PageHeader
          eyebrow="Document Control"
          title={title}
          description={description}
          status={<StatusBadge tone="info">In development</StatusBadge>}
          actions={headerActions}
        />
      ) : (
        <DocumentsWorkspaceHeader
          workspace={workspace}
          page={title}
          description={description}
          status={<StatusBadge tone="info">In development</StatusBadge>}
          actions={headerActions}
        />
      )}

      <div className="min-w-0 space-y-3">
        <FilterBar
          actions={
            <>
              <Button variant="outline" size="sm" onClick={() => setQ(draftQ.trim())}>
                Search
              </Button>
              {filtersActive ? (
                <Button variant="ghost" size="sm" onClick={clearFilters}>
                  Clear Filters
                </Button>
              ) : null}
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
          {!lockDepartmentScope || workspace === "departments" ? (
            <FilterSelect
              label="Department"
              value={departmentId}
              options={departmentOptions}
              placeholder={false}
              onChange={(e) => setDepartmentId(e.target.value)}
            />
          ) : null}
          <FilterSelect
            label="Review status"
            value={reviewStatus}
            options={[
              { value: "all", label: "All" },
              { value: "overdue", label: "Overdue" },
              { value: "due_soon", label: "Due Soon" },
              { value: "current", label: "Current" },
              { value: "unscheduled", label: "Unscheduled" },
            ]}
            placeholder={false}
            onChange={(e) => setReviewStatus(e.target.value as ReviewCompliance | "all")}
          />
        </FilterBar>

        <details
          className="group"
          open={secondaryFiltersActive ? true : undefined}
        >
          <summary
            className={cn(
              "inline-flex h-9 cursor-pointer list-none items-center gap-2 rounded-md border bg-card px-3 text-sm font-medium select-none hover:bg-muted pointer-coarse:h-11",
              "focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none [&::-webkit-details-marker]:hidden",
            )}
          >
            <SlidersHorizontal aria-hidden className="size-4" />
            More filters
            {secondaryFiltersActive ? (
              <span className="size-1.5 rounded-full bg-primary" aria-label="(filters active)" />
            ) : null}
            <ChevronDown
              aria-hidden
              className="size-4 text-muted-foreground transition-transform group-open:rotate-180"
            />
          </summary>
          <div className="mt-2 grid grid-cols-1 gap-2.5 rounded-lg border bg-card p-3 sm:grid-cols-3">
            <FilterSelect
              label="Document type"
              value={documentType}
              options={typeOptions}
              placeholder={false}
              onChange={(e) => setDocumentType(e.target.value)}
            />
            <FilterSelect
              label="Classification"
              value={classificationId}
              options={classificationOptions}
              placeholder={false}
              onChange={(e) => setClassificationId(e.target.value)}
            />
            <FilterSelect
              label="Status"
              value={status}
              options={[
                { value: "active", label: "Active" },
                { value: "draft", label: "Draft" },
                { value: "inactive", label: "Inactive" },
                { value: "archived", label: "Archived" },
                { value: "all", label: "All" },
              ]}
              placeholder={false}
              onChange={(e) => setStatus(e.target.value as DocumentStatus | "all")}
            />
          </div>
        </details>
      </div>

      {documents.isError ? (
        <EmptyState
          icon={ClipboardList}
          title="Document register could not be loaded"
          description={describeError(documents.error)}
        />
      ) : documents.isPending ? (
        <DocumentListSkeleton />
      ) : rows.length === 0 ? (
        <div className={cn(panelClassName, "p-6")}>
          <EmptyState
            variant="plain"
            icon={ClipboardList}
            title="No documents match"
            description={
              filtersActive
                ? "Try clearing filters or adjusting the search."
                : "Add a controlled document to get started."
            }
          />
        </div>
      ) : (
        <div className="min-w-0">
          <div className="mb-2 hidden items-center gap-4 px-4 text-xs font-medium text-muted-foreground xl:grid xl:grid-cols-[9.5rem_minmax(0,1.6fr)_7.5rem_7rem_minmax(12rem,auto)]">
            <span>Document number</span>
            <span>Title</span>
            <span>Review status</span>
            <span>Next review</span>
            <span className="text-right">Actions</span>
          </div>
          <ul className={cn(panelClassName, "min-w-0 overflow-hidden")}>
            {rows.map((doc) => (
              <DocumentListItem
                key={doc.id}
                doc={doc}
                canEdit={canEdit}
                canArchive={canArchive}
                restorePending={restore.isPending}
                onDetails={() => setViewing(doc)}
                onEdit={() => {
                  setEditing(doc);
                  setForm(toDraft(doc));
                  setFormError(null);
                }}
                onArchive={() => {
                  setArchiving(doc);
                  setArchiveReason("");
                }}
                onRestore={() => restore.mutate(doc)}
              />
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted-foreground tabular-nums">
            {rows.length} document{rows.length === 1 ? "" : "s"}
          </p>
        </div>
      )}

      <Dialog
        open={viewing !== null}
        onClose={() => setViewing(null)}
        title="Document details"
        description={
          viewing
            ? `${viewing.documentNumber} · ${viewing.documentTypeLabel}`
            : undefined
        }
      >
        {viewing ? (
          <div className="space-y-3 text-sm">
            <dl className="grid gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">Title</dt>
                <dd className="font-medium">{viewing.title}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Department</dt>
                <dd className="font-medium">{viewing.departmentName}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Owner</dt>
                <dd className="font-medium">{viewing.documentOwner}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Revision</dt>
                <dd className="font-medium">{viewing.revisionLabel}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Status</dt>
                <dd className="font-medium">{viewing.statusLabel}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Review frequency</dt>
                <dd className="font-medium">{viewing.reviewFrequencyLabel}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Next review</dt>
                <dd className="font-medium">{viewing.dueNext ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Review compliance</dt>
                <dd className="font-medium">{viewing.reviewComplianceLabel}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Metadata verification</dt>
                <dd className="font-medium">{viewing.metadataVerificationStatusLabel}</dd>
              </div>
            </dl>
            {viewing.metadataVerificationStatus === "needs_verification" ? (
              <div className="rounded-md border border-amber-500/40 bg-amber-500/5 p-3">
                <p className="font-medium">Needs Verification</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Separate from review compliance. Correct fields in Edit, then confirm when
                  metadata is accurate.
                </p>
                {viewing.metadataIssueLabels.length ? (
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                    {viewing.metadataIssueLabels.map((label) => (
                      <li key={label}>{label}</li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
            <div>
              <p className="text-muted-foreground">Document notes</p>
              <p className="mt-1 whitespace-pre-wrap rounded-md border bg-muted/30 p-3">
                {viewing.notes?.trim() ? viewing.notes : "No document notes."}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                General information about the controlled document. Review findings remain on the
                review record.
              </p>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              {canEdit &&
              viewing.metadataVerificationStatus === "needs_verification" ? (
                <Button
                  type="button"
                  disabled={confirmMetadata.isPending}
                  onClick={() => confirmMetadata.mutate(viewing)}
                >
                  Confirm metadata verified
                </Button>
              ) : null}
              <Button type="button" variant="ghost" onClick={() => setViewing(null)}>
                Close
              </Button>
            </div>
          </div>
        ) : null}
      </Dialog>

      <Dialog
        open={creating}
        onClose={() => {
          setCreating(false);
          setFormError(null);
        }}
        title="Add Document"
        description="SOP is the default type. Document numbers are not auto-generated."
      >
        <DocumentForm
          mode="create"
          form={form}
          setForm={setForm}
          error={formError}
          pending={create.isPending}
          departments={scopedDepartments}
          classifications={classifications.data?.classifications ?? []}
          types={types.data?.documentTypes ?? []}
          onCancel={() => setCreating(false)}
          onSubmit={() => create.mutate(payloadFromDraft(form))}
        />
      </Dialog>

      <Dialog
        open={editing !== null}
        onClose={() => {
          setEditing(null);
          setFormError(null);
        }}
        title="Edit Document"
        description={
          editing
            ? "Changing the next review due date requires a reason for the audit trail."
            : undefined
        }
      >
        {editing && (
          <DocumentForm
            mode="edit"
            form={form}
            setForm={setForm}
            error={formError}
            pending={update.isPending}
            departments={scopedDepartments}
            classifications={classifications.data?.classifications ?? []}
            types={types.data?.documentTypes ?? []}
            originalDueNext={editing.dueNext}
            onCancel={() => setEditing(null)}
            onSubmit={() =>
              update.mutate({
                id: editing.id,
                body: {
                  version: editing.version,
                  ...payloadFromDraft(form),
                  scheduleChangeReason: form.scheduleChangeReason || null,
                },
              })
            }
          />
        )}
      </Dialog>

      <Dialog
        open={archiving !== null}
        onClose={() => setArchiving(null)}
        title="Archive Document"
        description="Archived documents remain available for historical reporting."
      >
        {archiving && (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              archive.mutate({
                id: archiving.id,
                version: archiving.version,
                reason: archiveReason,
              });
            }}
          >
            <TextField
              label="Reason"
              value={archiveReason}
              required
              maxLength={1000}
              onChange={(e) => setArchiveReason(e.target.value)}
            />
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" onClick={() => setArchiving(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={archive.isPending || !archiveReason.trim()}>
                Archive
              </Button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}

function DocumentForm({
  mode,
  form,
  setForm,
  error,
  pending,
  departments,
  classifications,
  types,
  originalDueNext,
  onCancel,
  onSubmit,
}: {
  mode: "create" | "edit";
  form: Draft;
  setForm: (next: Draft) => void;
  error: unknown;
  pending: boolean;
  departments: { id: number; name: string; code: string }[];
  classifications: DocumentClassification[];
  types: { code: string; name: string }[];
  originalDueNext?: string | null;
  onCancel: () => void;
  onSubmit: () => void;
}) {
  const dueChanged =
    mode === "edit" && (form.dueNext || null) !== (originalDueNext || null);

  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <TextField
        label="Document number"
        value={form.documentNumber}
        required
        maxLength={100}
        error={fieldError(error, "documentNumber")}
        onChange={(e) => setForm({ ...form, documentNumber: e.target.value })}
      />
      <TextField
        label="Title"
        value={form.title}
        required
        maxLength={500}
        error={fieldError(error, "title")}
        onChange={(e) => setForm({ ...form, title: e.target.value })}
      />
      <label className="block space-y-1">
        <span className="text-sm font-medium">Department</span>
        <select
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs"
          value={form.departmentId}
          required
          onChange={(e) => setForm({ ...form, departmentId: e.target.value })}
        >
          <option value="" disabled>
            Select department
          </option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} ({d.code})
            </option>
          ))}
        </select>
        {fieldError(error, "departmentId") && (
          <span className="block text-xs text-destructive">
            {fieldError(error, "departmentId")}
          </span>
        )}
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Document type</span>
        <select
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs"
          value={form.documentType}
          onChange={(e) => setForm({ ...form, documentType: e.target.value })}
        >
          {types.map((t) => (
            <option key={t.code} value={t.code}>
              {t.name}
            </option>
          ))}
        </select>
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Classification</span>
        <select
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs"
          value={form.classificationId}
          onChange={(e) => setForm({ ...form, classificationId: e.target.value })}
        >
          <option value="">Unspecified</option>
          {classifications.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.code})
            </option>
          ))}
        </select>
        {fieldError(error, "classificationId") && (
          <span className="block text-xs text-destructive">
            {fieldError(error, "classificationId")}
          </span>
        )}
      </label>
      <TextField
        label="Revision"
        value={form.revision}
        maxLength={50}
        hint='Leave blank for Not Verified. Text labels are allowed (for example "New" or "A"). Final review sign-off still requires a verified revision.'
        error={fieldError(error, "revision")}
        onChange={(e) => setForm({ ...form, revision: e.target.value })}
      />
      <TextField
        label="Revision effective date"
        type="date"
        value={form.revisionEffectiveDate}
        error={fieldError(error, "revisionEffectiveDate")}
        onChange={(e) => setForm({ ...form, revisionEffectiveDate: e.target.value })}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          label="Review frequency"
          type="number"
          min={1}
          value={form.reviewFrequencyDays}
          required
          error={fieldError(error, "reviewFrequencyDays")}
          onChange={(e) => setForm({ ...form, reviewFrequencyDays: e.target.value })}
        />
        <label className="block space-y-1">
          <span className="text-sm font-medium">Frequency unit</span>
          <select
            className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs"
            value={form.reviewFrequencyUnit}
            onChange={(e) =>
              setForm({
                ...form,
                reviewFrequencyUnit: e.target.value as ReviewFrequencyUnit,
              })
            }
          >
            <option value="days">Days</option>
            <option value="months">Months</option>
            <option value="years">Years</option>
          </select>
        </label>
      </div>
      <TextField
        label="Next review due"
        type="date"
        value={form.dueNext}
        error={fieldError(error, "dueNext")}
        onChange={(e) => setForm({ ...form, dueNext: e.target.value })}
      />
      {dueChanged && (
        <TextField
          label="Reason for schedule change"
          value={form.scheduleChangeReason}
          required
          maxLength={1000}
          error={fieldError(error, "scheduleChangeReason")}
          onChange={(e) => setForm({ ...form, scheduleChangeReason: e.target.value })}
        />
      )}
      <TextField
        label="Last completed"
        type="date"
        value={form.lastCompletedOn}
        onChange={(e) => setForm({ ...form, lastCompletedOn: e.target.value })}
      />
      <TextField
        label="Document owner"
        value={form.documentOwner}
        required
        maxLength={200}
        hint="Free-text name; the owner does not need an Operations Platform login."
        error={fieldError(error, "documentOwner")}
        onChange={(e) => setForm({ ...form, documentOwner: e.target.value })}
      />
      <TextField
        label="SharePoint URL"
        value={form.sharepointUrl}
        maxLength={2000}
        hint="https:// links only. Opens in a new tab from Open Document."
        error={fieldError(error, "sharepointUrl")}
        onChange={(e) => setForm({ ...form, sharepointUrl: e.target.value })}
      />
      <label className="block space-y-1">
        <span className="text-sm font-medium">Document notes</span>
        <textarea
          className="min-h-24 w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs whitespace-pre-wrap"
          value={form.notes}
          maxLength={4000}
          placeholder="Optional administrative comments about this controlled document."
          onChange={(e) => setForm({ ...form, notes: e.target.value })}
        />
        <span className="block text-xs text-muted-foreground">
          General information about the controlled document. Separate from review findings
          recorded during a review cycle.
        </span>
        {fieldError(error, "notes") && (
          <span className="block text-xs text-destructive">{fieldError(error, "notes")}</span>
        )}
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Status</span>
        <select
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs"
          value={form.status}
          onChange={(e) => setForm({ ...form, status: e.target.value })}
        >
          <option value="draft">Draft</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
        </select>
      </label>
      <label className="flex cursor-pointer items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={form.requiresSecondaryApproval}
          onChange={(e) => setForm({ ...form, requiresSecondaryApproval: e.target.checked })}
        />
        <span>
          <span className="font-medium">Requires secondary approval</span>
          <span className="mt-0.5 block text-xs text-muted-foreground">
            When enabled, completed reviews need a second approver before advancing the document
            schedule.
          </span>
        </span>
      </label>
      {error != null &&
        !fieldError(error, "documentNumber") &&
        !fieldError(error, "title") &&
        !fieldError(error, "sharepointUrl") &&
        !fieldError(error, "scheduleChangeReason") && (
          <p role="alert" className="text-sm text-destructive">
            {describeError(error)}
          </p>
        )}
      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          type="submit"
          disabled={
            pending ||
            !form.documentNumber.trim() ||
            !form.title.trim() ||
            !form.departmentId ||
            !form.documentOwner.trim() ||
            (dueChanged && !form.scheduleChangeReason.trim())
          }
        >
          {mode === "create" ? "Create" : "Save"}
        </Button>
      </div>
    </form>
  );
}
