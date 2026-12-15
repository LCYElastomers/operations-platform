"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, UserRound } from "lucide-react";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { FilterBar, FilterInput, FilterSelect } from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
import { StatusBadge } from "@/components/common/status-badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { TextField } from "@/features/admin/admin-shared";
import { ApiError } from "@/lib/api-client";

import {
  createReviewEmployee,
  deactivateReviewEmployee,
  fetchReviewEmployees,
  reactivateReviewEmployee,
  updateReviewEmployee,
  verifyReviewEmployeeEmail,
  type ReviewEmployee,
  type RosterActiveFilter,
} from "./api";
import { GenerateMissingEmailsPanel } from "./generate-missing-emails-panel";
import { OperatorHubRosterImportPanel } from "./operatorhub-roster-import-panel";

type Draft = {
  firstName: string;
  lastName: string;
  employeeNumber: string;
  employmentOrganization: string;
  sourceSystem: string;
  externalSourceId: string;
  shift: string;
  functionalArea: string;
  email: string;
};

const EMPTY_DRAFT: Draft = {
  firstName: "",
  lastName: "",
  employeeNumber: "",
  employmentOrganization: "",
  sourceSystem: "MANUAL",
  externalSourceId: "",
  shift: "",
  functionalArea: "",
  email: "",
};

function composedFullName(firstName: string, lastName: string): string {
  return [firstName.trim(), lastName.trim()].filter(Boolean).join(" ");
}

const SOURCE_OPTIONS = [
  { value: "MANUAL", label: "Manual" },
  { value: "OPERATORHUB", label: "OperatorHub" },
  { value: "MUNDY_MOM", label: "Mundy MOM" },
];

const SHIFT_OPTIONS = [
  { value: "", label: "None" },
  { value: "A", label: "Shift A" },
  { value: "B", label: "Shift B" },
  { value: "C", label: "Shift C" },
  { value: "D", label: "Shift D" },
];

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

export function DocumentsEmployeeRosterPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [draftQ, setDraftQ] = useState("");
  const [active, setActive] = useState<RosterActiveFilter>("all");
  const [sourceSystem, setSourceSystem] = useState("");
  const [shift, setShift] = useState("");
  const [functionalArea, setFunctionalArea] = useState("");
  const [draftFunctionalArea, setDraftFunctionalArea] = useState("");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<ReviewEmployee | null>(null);
  const [form, setForm] = useState<Draft>(EMPTY_DRAFT);
  const [formError, setFormError] = useState<unknown>(null);

  const employees = useQuery({
    queryKey: ["documents", "review-employees", { q, active, sourceSystem, shift, functionalArea }],
    queryFn: () =>
      fetchReviewEmployees({
        active,
        q: q || undefined,
        sourceSystem: sourceSystem || undefined,
        shift: shift || undefined,
        functionalArea: functionalArea || undefined,
      }),
  });

  const invalidate = () =>
    void queryClient.invalidateQueries({ queryKey: ["documents", "review-employees"] });

  const create = useMutation({
    mutationFn: createReviewEmployee,
    onSuccess: () => {
      toast("success", "Employee created");
      setCreating(false);
      setForm(EMPTY_DRAFT);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Parameters<typeof updateReviewEmployee>[1] }) =>
      updateReviewEmployee(id, body),
    onSuccess: () => {
      toast("success", "Employee updated");
      setEditing(null);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const toggle = useMutation({
    mutationFn: (row: ReviewEmployee) =>
      row.active ? deactivateReviewEmployee(row.id) : reactivateReviewEmployee(row.id),
    onSuccess: (row) => {
      toast("success", row.active ? "Employee reactivated" : "Employee deactivated");
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const verifyEmail = useMutation({
    mutationFn: verifyReviewEmployeeEmail,
    onSuccess: () => {
      toast("success", "Email marked verified", "Mailbox confirmation only — no message was sent.");
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const columns = useMemo<DataTableColumn<ReviewEmployee>[]>(
    () => [
      {
        accessorKey: "firstName",
        header: "First Name",
        cell: ({ row }) => (
          <span className="font-medium">{row.original.firstName ?? "—"}</span>
        ),
      },
      {
        accessorKey: "lastName",
        header: "Last Name",
        cell: ({ row }) => (
          <span className="font-medium">{row.original.lastName ?? "—"}</span>
        ),
      },
      {
        accessorKey: "employeeNumber",
        header: "Employee #",
        cell: ({ row }) => row.original.employeeNumber ?? "—",
      },
      {
        accessorKey: "sourceSystemLabel",
        header: "Source",
      },
      {
        accessorKey: "shift",
        header: "Shift",
        cell: ({ row }) => row.original.shift ?? "—",
      },
      {
        accessorKey: "functionalArea",
        header: "Function",
        cell: ({ row }) => row.original.functionalArea ?? "—",
      },
      {
        id: "email",
        header: "Email",
        cell: ({ row }) => (
          <span className="flex flex-col gap-1">
            <span className="text-sm">{row.original.email ?? "—"}</span>
            {row.original.emailAvailable ? (
              <span className="flex flex-wrap gap-1">
                <StatusBadge tone="success">
                  {row.original.emailOriginLabel ?? "Has email"}
                </StatusBadge>
                <StatusBadge tone={row.original.emailVerified ? "success" : "warning"}>
                  {row.original.emailVerificationLabel}
                </StatusBadge>
                {!row.original.notificationEligible ? (
                  <StatusBadge tone="warning">Notify blocked</StatusBadge>
                ) : null}
              </span>
            ) : (
              <StatusBadge tone="warning">Needs paper</StatusBadge>
            )}
          </span>
        ),
      },
      {
        accessorKey: "active",
        header: "Status",
        cell: ({ row }) =>
          row.original.active ? (
            <StatusBadge tone="success">Active</StatusBadge>
          ) : (
            <StatusBadge tone="neutral">Inactive</StatusBadge>
          ),
      },
      {
        id: "actions",
        header: "Actions",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="flex flex-wrap gap-1">
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setEditing(row.original);
                setForm({
                  firstName: row.original.firstName ?? "",
                  lastName: row.original.lastName ?? "",
                  employeeNumber: row.original.employeeNumber ?? "",
                  employmentOrganization: row.original.employmentOrganization ?? "",
                  sourceSystem: row.original.sourceSystem,
                  externalSourceId: row.original.externalSourceId ?? "",
                  shift: row.original.shift ?? "",
                  functionalArea: row.original.functionalArea ?? "",
                  email: row.original.email ?? "",
                });
                setFormError(null);
              }}
            >
              Edit
            </Button>
            {row.original.emailAvailable && !row.original.emailVerified ? (
              <Button
                size="sm"
                variant="ghost"
                disabled={verifyEmail.isPending}
                onClick={() => verifyEmail.mutate(row.original.id)}
              >
                Mark verified
              </Button>
            ) : null}
            <Button
              size="sm"
              variant="ghost"
              disabled={toggle.isPending}
              onClick={() => toggle.mutate(row.original)}
            >
              {row.original.active ? "Deactivate" : "Reactivate"}
            </Button>
          </span>
        ),
      },
    ],
    [toggle, verifyEmail],
  );

  const clearFilters = () => {
    setDraftQ("");
    setQ("");
    setActive("all");
    setSourceSystem("");
    setShift("");
    setDraftFunctionalArea("");
    setFunctionalArea("");
  };

  const filtersActive =
    Boolean(q) ||
    active !== "all" ||
    Boolean(sourceSystem) ||
    Boolean(shift) ||
    Boolean(functionalArea);

  const applySearch = () => {
    setQ(draftQ.trim());
    setFunctionalArea(draftFunctionalArea.trim());
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Document Control"
        title={title}
        description={description}
        status={<StatusBadge tone="info">In development</StatusBadge>}
        actions={
          <Button
            className="pointer-coarse:h-11"
            onClick={() => {
              setCreating(true);
              setForm(EMPTY_DRAFT);
              setFormError(null);
            }}
          >
            <Plus />
            Add Employee
          </Button>
        }
      />

      <OperatorHubRosterImportPanel />
      <GenerateMissingEmailsPanel />

      <FilterBar
        actions={
          <>
            <Button variant="outline" size="sm" onClick={applySearch}>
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
          placeholder="First name, last name, or employee number"
          onChange={(e) => setDraftQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") applySearch();
          }}
        />
        <FilterSelect
          label="Status"
          value={active}
          options={[
            { value: "all", label: "All" },
            { value: "active", label: "Active" },
            { value: "inactive", label: "Inactive" },
          ]}
          placeholder={false}
          onChange={(e) => setActive(e.target.value as RosterActiveFilter)}
        />
        <FilterSelect
          label="Source"
          value={sourceSystem}
          options={[{ value: "", label: "All sources" }, ...SOURCE_OPTIONS]}
          placeholder={false}
          onChange={(e) => setSourceSystem(e.target.value)}
        />
        <FilterSelect
          label="Shift"
          value={shift}
          options={[
            { value: "", label: "All shifts" },
            { value: "A", label: "A" },
            { value: "B", label: "B" },
            { value: "C", label: "C" },
            { value: "D", label: "D" },
          ]}
          placeholder={false}
          onChange={(e) => setShift(e.target.value)}
        />
        <FilterInput
          label="Function"
          value={draftFunctionalArea}
          placeholder="Functional area"
          onChange={(e) => setDraftFunctionalArea(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") applySearch();
          }}
        />
      </FilterBar>

      {employees.isError ? (
        <EmptyState
          icon={UserRound}
          title="Employee roster could not be loaded"
          description={describeError(employees.error)}
        />
      ) : (
        <DataTable
          columns={columns}
          data={employees.data?.employees ?? []}
          loading={employees.isPending}
          enableSorting={false}
          caption="Document Control employee roster"
          emptyState={
            <EmptyState
              variant="plain"
              icon={UserRound}
              title="No employees match"
              description={
                filtersActive
                  ? "Try clearing filters or adjusting the search."
                  : "Add an employee to get started. Source imports are not enabled yet."
              }
            />
          }
        />
      )}

      <Dialog
        open={creating}
        onClose={() => {
          setCreating(false);
          setFormError(null);
        }}
        title={
          composedFullName(form.firstName, form.lastName) || "Add Employee"
        }
        description="Manual roster entries start Active. Source system is fixed after creation. Full name is generated from first and last name."
      >
        <EmployeeForm
          mode="create"
          form={form}
          setForm={setForm}
          error={formError}
          pending={create.isPending}
          onCancel={() => setCreating(false)}
          onSubmit={() =>
            create.mutate({
              firstName: form.firstName.trim(),
              lastName: form.lastName.trim(),
              employeeNumber: form.employeeNumber || null,
              employmentOrganization: form.employmentOrganization || null,
              sourceSystem: form.sourceSystem,
              externalSourceId: form.externalSourceId || null,
              shift: form.shift || null,
              functionalArea: form.functionalArea || null,
              email: form.email.trim() || null,
            })
          }
        />
      </Dialog>

      <Dialog
        open={editing !== null}
        onClose={() => {
          setEditing(null);
          setFormError(null);
        }}
        title={
          editing
            ? composedFullName(form.firstName, form.lastName) || editing.fullName
            : "Edit Employee"
        }
        description={
          editing
            ? `Source ${editing.sourceSystemLabel}. Deactivated employees remain available for history.`
            : undefined
        }
      >
        {editing && (
          <EmployeeForm
            mode="edit"
            editing={editing}
            form={form}
            setForm={setForm}
            error={formError}
            pending={update.isPending}
            onCancel={() => setEditing(null)}
            onSubmit={() =>
              update.mutate({
                id: editing.id,
                body: {
                  firstName: form.firstName.trim(),
                  lastName: form.lastName.trim(),
                  employeeNumber: form.employeeNumber || null,
                  employmentOrganization: form.employmentOrganization || null,
                  externalSourceId: form.externalSourceId || null,
                  shift: form.shift || null,
                  functionalArea: form.functionalArea || null,
                  email: form.email.trim() || null,
                },
              })
            }
          />
        )}
      </Dialog>
    </div>
  );
}

function EmployeeForm({
  mode,
  editing,
  form,
  setForm,
  error,
  pending,
  onCancel,
  onSubmit,
}: {
  mode: "create" | "edit";
  editing?: ReviewEmployee | null;
  form: Draft;
  setForm: (next: Draft) => void;
  error: unknown;
  pending: boolean;
  onCancel: () => void;
  onSubmit: () => void;
}) {
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          label="First name"
          value={form.firstName}
          required
          maxLength={100}
          error={fieldError(error, "firstName")}
          onChange={(e) => setForm({ ...form, firstName: e.target.value })}
        />
        <TextField
          label="Last name"
          value={form.lastName}
          required
          maxLength={100}
          error={fieldError(error, "lastName")}
          onChange={(e) => setForm({ ...form, lastName: e.target.value })}
        />
      </div>
      <div className="rounded-md border border-border/80 bg-muted/20 px-3 py-2 text-sm">
        <p className="text-xs text-muted-foreground">Full name (generated)</p>
        <p className="font-medium">
          {composedFullName(form.firstName, form.lastName) || "—"}
        </p>
        {mode === "edit" && editing?.originalImportedName ? (
          <p className="mt-1 text-xs text-muted-foreground">
            Original import: {editing.originalImportedName}
          </p>
        ) : null}
      </div>
      <TextField
        label="Employee number"
        value={form.employeeNumber}
        maxLength={64}
        error={fieldError(error, "employeeNumber")}
        onChange={(e) => setForm({ ...form, employeeNumber: e.target.value })}
      />
      <TextField
        label="Organization"
        value={form.employmentOrganization}
        maxLength={200}
        error={fieldError(error, "employmentOrganization")}
        onChange={(e) => setForm({ ...form, employmentOrganization: e.target.value })}
      />
      <label className="block space-y-1">
        <span className="text-sm font-medium">Source system</span>
        <select
          value={form.sourceSystem}
          disabled={mode === "edit"}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-60"
          onChange={(e) => setForm({ ...form, sourceSystem: e.target.value })}
        >
          {SOURCE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        {fieldError(error, "sourceSystem") && (
          <span className="block text-xs text-destructive">{fieldError(error, "sourceSystem")}</span>
        )}
      </label>
      <TextField
        label="External source ID"
        value={form.externalSourceId}
        maxLength={200}
        hint="Optional unique key from OperatorHub or Mundy for future sync."
        error={fieldError(error, "externalSourceId")}
        onChange={(e) => setForm({ ...form, externalSourceId: e.target.value })}
      />
      <label className="block space-y-1">
        <span className="text-sm font-medium">Shift</span>
        <select
          value={form.shift}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
          onChange={(e) => setForm({ ...form, shift: e.target.value })}
        >
          {SHIFT_OPTIONS.map((option) => (
            <option key={option.value || "none"} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        {fieldError(error, "shift") && (
          <span className="block text-xs text-destructive">{fieldError(error, "shift")}</span>
        )}
      </label>
      <TextField
        label="Functional area"
        value={form.functionalArea}
        maxLength={64}
        hint="Free text for now (for example Finishing or Reaction)."
        error={fieldError(error, "functionalArea")}
        onChange={(e) => setForm({ ...form, functionalArea: e.target.value })}
      />
      <TextField
        label="Email"
        type="email"
        value={form.email}
        maxLength={254}
        hint={
          mode === "edit" && editing?.emailOriginLabel
            ? `Current source: ${editing.emailOriginLabel}. Leave blank if this employee needs paper distribution only.`
            : "Optional. Leave blank if this employee needs paper distribution only."
        }
        error={fieldError(error, "email")}
        onChange={(e) => setForm({ ...form, email: e.target.value })}
      />
      {error != null &&
        !fieldError(error, "firstName") &&
        !fieldError(error, "lastName") &&
        !fieldError(error, "employeeNumber") &&
        !fieldError(error, "externalSourceId") &&
        !fieldError(error, "email") && (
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
          disabled={pending || !form.firstName.trim() || !form.lastName.trim()}
        >
          {mode === "create" ? "Create" : "Save"}
        </Button>
      </div>
    </form>
  );
}
