"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Plus } from "lucide-react";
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
  createDepartment,
  deactivateDepartment,
  fetchDepartments,
  reactivateDepartment,
  updateDepartment,
  type Department,
  type DepartmentActiveFilter,
} from "./api";

type Draft = {
  name: string;
  code: string;
  description: string;
  displayOrder: string;
};

const EMPTY_DRAFT: Draft = { name: "", code: "", description: "", displayOrder: "0" };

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

export function DocumentsDepartmentsPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [active, setActive] = useState<DepartmentActiveFilter>("all");
  const [draftQ, setDraftQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Department | null>(null);
  const [form, setForm] = useState<Draft>(EMPTY_DRAFT);
  const [formError, setFormError] = useState<unknown>(null);

  const departments = useQuery({
    queryKey: ["documents", "departments", { q, active }],
    queryFn: () => fetchDepartments({ includeInactive: true, active, q: q || undefined }),
  });

  const invalidate = () =>
    void queryClient.invalidateQueries({ queryKey: ["documents", "departments"] });

  const create = useMutation({
    mutationFn: createDepartment,
    onSuccess: () => {
      toast("success", "Department created");
      setCreating(false);
      setForm(EMPTY_DRAFT);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Parameters<typeof updateDepartment>[1] }) =>
      updateDepartment(id, body),
    onSuccess: () => {
      toast("success", "Department updated");
      setEditing(null);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const toggle = useMutation({
    mutationFn: (row: Department) =>
      row.active ? deactivateDepartment(row.id) : reactivateDepartment(row.id),
    onSuccess: (row) => {
      toast("success", row.active ? "Department reactivated" : "Department deactivated");
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const columns = useMemo<DataTableColumn<Department>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Department",
        cell: ({ row }) => <span className="font-medium">{row.original.name}</span>,
      },
      {
        accessorKey: "code",
        header: "Code",
        cell: ({ row }) => (
          <span className="font-mono text-xs text-muted-foreground">{row.original.code}</span>
        ),
      },
      {
        accessorKey: "description",
        header: "Description",
        enableSorting: false,
        cell: ({ row }) => row.original.description ?? null,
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
        accessorKey: "displayOrder",
        header: "Display Order",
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
                  name: row.original.name,
                  code: row.original.code,
                  description: row.original.description ?? "",
                  displayOrder: String(row.original.displayOrder),
                });
                setFormError(null);
              }}
            >
              Edit
            </Button>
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
    [toggle],
  );

  const clearFilters = () => {
    setDraftQ("");
    setQ("");
    setActive("all");
  };

  const filtersActive = Boolean(q) || active !== "all";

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
            Add Department
          </Button>
        }
      />

      <FilterBar
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => setQ(draftQ.trim())}>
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
          placeholder="Name, code, or description"
          onChange={(e) => setDraftQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") setQ(draftQ.trim());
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
          onChange={(e) => setActive(e.target.value as DepartmentActiveFilter)}
        />
      </FilterBar>

      {departments.isError ? (
        <EmptyState
          icon={Building2}
          title="Departments could not be loaded"
          description={describeError(departments.error)}
        />
      ) : (
        <DataTable
          columns={columns}
          data={departments.data?.departments ?? []}
          loading={departments.isPending}
          enableSorting={false}
          caption="Document Control departments"
          emptyState={
            <EmptyState
              variant="plain"
              icon={Building2}
              title="No departments match"
              description={
                filtersActive
                  ? "Try clearing filters or adjusting the search."
                  : "Add a department to get started."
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
        title="Add Department"
        description="New departments start Active. Codes cannot be changed later."
      >
        <DepartmentForm
          mode="create"
          form={form}
          setForm={setForm}
          error={formError}
          pending={create.isPending}
          onCancel={() => setCreating(false)}
          onSubmit={() =>
            create.mutate({
              name: form.name,
              code: form.code,
              description: form.description || null,
              displayOrder: Number(form.displayOrder) || 0,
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
        title="Edit Department"
        description={editing ? `Code ${editing.code} cannot be changed.` : undefined}
      >
        {editing && (
          <DepartmentForm
            mode="edit"
            form={form}
            setForm={setForm}
            error={formError}
            pending={update.isPending}
            onCancel={() => setEditing(null)}
            onSubmit={() =>
              update.mutate({
                id: editing.id,
                body: {
                  name: form.name,
                  description: form.description || null,
                  displayOrder: Number(form.displayOrder) || 0,
                },
              })
            }
          />
        )}
      </Dialog>
    </div>
  );
}

function DepartmentForm({
  mode,
  form,
  setForm,
  error,
  pending,
  onCancel,
  onSubmit,
}: {
  mode: "create" | "edit";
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
      <TextField
        label="Department name"
        value={form.name}
        required
        maxLength={200}
        error={fieldError(error, "name")}
        onChange={(e) => setForm({ ...form, name: e.target.value })}
      />
      <TextField
        label="Code"
        value={form.code}
        required
        maxLength={16}
        disabled={mode === "edit"}
        hint={
          mode === "create"
            ? "2–16 characters; letters and digits; stored uppercase."
            : "Immutable after creation."
        }
        error={fieldError(error, "code")}
        onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
      />
      <label className="block space-y-1">
        <span className="text-sm font-medium">Description</span>
        <textarea
          value={form.description}
          maxLength={1000}
          rows={3}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        {fieldError(error, "description") && (
          <span className="block text-xs text-destructive">{fieldError(error, "description")}</span>
        )}
      </label>
      <TextField
        label="Display order"
        type="number"
        min={0}
        value={form.displayOrder}
        error={fieldError(error, "displayOrder")}
        onChange={(e) => setForm({ ...form, displayOrder: e.target.value })}
      />
      {error != null &&
        !fieldError(error, "name") &&
        !fieldError(error, "code") &&
        !fieldError(error, "description") && (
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
          disabled={pending || !form.name.trim() || (mode === "create" && !form.code.trim())}
        >
          {mode === "create" ? "Create" : "Save"}
        </Button>
      </div>
    </form>
  );
}
