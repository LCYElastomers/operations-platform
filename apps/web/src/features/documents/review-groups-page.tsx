"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Users } from "lucide-react";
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
  addReviewGroupMember,
  createReviewGroup,
  deactivateReviewGroup,
  fetchReviewEmployeeReference,
  fetchReviewGroup,
  fetchReviewGroups,
  reactivateReviewGroup,
  removeReviewGroupMember,
  updateReviewGroup,
  type ReviewGroup,
  type RosterActiveFilter,
} from "./api";

type Draft = {
  code: string;
  name: string;
  shift: string;
  function: string;
  description: string;
  displayOrder: string;
};

const EMPTY_DRAFT: Draft = {
  code: "",
  name: "",
  shift: "A",
  function: "FINISHING",
  description: "",
  displayOrder: "0",
};

const SHIFT_OPTIONS = [
  { value: "A", label: "Shift A" },
  { value: "B", label: "Shift B" },
  { value: "C", label: "Shift C" },
  { value: "D", label: "Shift D" },
];

const FUNCTION_OPTIONS = [
  { value: "FINISHING", label: "Finishing" },
  { value: "REACTION", label: "Reaction" },
  { value: "SUPERVISOR", label: "Supervisor" },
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

export function DocumentsReviewGroupsPage({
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
  const [shift, setShift] = useState("");
  const [functionFilter, setFunctionFilter] = useState("");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<ReviewGroup | null>(null);
  const [managing, setManaging] = useState<ReviewGroup | null>(null);
  const [form, setForm] = useState<Draft>(EMPTY_DRAFT);
  const [formError, setFormError] = useState<unknown>(null);
  const [memberEmployeeId, setMemberEmployeeId] = useState("");
  const [memberError, setMemberError] = useState<unknown>(null);

  const groups = useQuery({
    queryKey: ["documents", "review-groups", { q, active, shift, functionFilter }],
    queryFn: () =>
      fetchReviewGroups({
        active,
        q: q || undefined,
        shift: shift || undefined,
        function: functionFilter || undefined,
      }),
  });

  const detail = useQuery({
    queryKey: ["documents", "review-groups", managing?.id, "detail"],
    queryFn: () => fetchReviewGroup(managing!.id, { includeInactiveMembers: true }),
    enabled: managing !== null,
  });

  const rosterChoices = useQuery({
    queryKey: ["documents", "review-employees", "reference"],
    queryFn: () => fetchReviewEmployeeReference(),
    enabled: managing !== null,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["documents", "review-groups"] });
  };

  const create = useMutation({
    mutationFn: createReviewGroup,
    onSuccess: () => {
      toast("success", "Group created");
      setCreating(false);
      setForm(EMPTY_DRAFT);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Parameters<typeof updateReviewGroup>[1] }) =>
      updateReviewGroup(id, body),
    onSuccess: () => {
      toast("success", "Group updated");
      setEditing(null);
      setFormError(null);
      invalidate();
    },
    onError: (error) => setFormError(error),
  });

  const toggle = useMutation({
    mutationFn: (row: ReviewGroup) =>
      row.active ? deactivateReviewGroup(row.id) : reactivateReviewGroup(row.id),
    onSuccess: (row) => {
      toast("success", row.active ? "Group reactivated" : "Group deactivated");
      invalidate();
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const addMember = useMutation({
    mutationFn: () => addReviewGroupMember(managing!.id, Number(memberEmployeeId)),
    onSuccess: () => {
      toast("success", "Member added");
      setMemberEmployeeId("");
      setMemberError(null);
      invalidate();
      void queryClient.invalidateQueries({
        queryKey: ["documents", "review-groups", managing?.id, "detail"],
      });
    },
    onError: (error) => setMemberError(error),
  });

  const removeMember = useMutation({
    mutationFn: (memberId: number) => removeReviewGroupMember(managing!.id, memberId),
    onSuccess: () => {
      toast("success", "Member removed");
      invalidate();
      void queryClient.invalidateQueries({
        queryKey: ["documents", "review-groups", managing?.id, "detail"],
      });
    },
    onError: (error) => toast("error", describeError(error)),
  });

  const columns = useMemo<DataTableColumn<ReviewGroup>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Group",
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
        accessorKey: "shiftLabel",
        header: "Shift",
      },
      {
        accessorKey: "functionLabel",
        header: "Function",
      },
      {
        accessorKey: "memberCount",
        header: "Members",
        cell: ({ row }) => row.original.memberCount ?? 0,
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
                setManaging(row.original);
                setMemberEmployeeId("");
                setMemberError(null);
              }}
            >
              Members
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setEditing(row.original);
                setForm({
                  code: row.original.code,
                  name: row.original.name,
                  shift: row.original.shift,
                  function: row.original.function,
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
    setShift("");
    setFunctionFilter("");
  };

  const filtersActive =
    Boolean(q) || active !== "all" || Boolean(shift) || Boolean(functionFilter);

  const activeMemberIds = new Set(
    (detail.data?.members ?? []).filter((member) => member.active).map((member) => member.employeeId),
  );
  const availableEmployees = (rosterChoices.data?.employees ?? []).filter(
    (employee) => !activeMemberIds.has(employee.id),
  );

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
            Add Group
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
          onChange={(e) => setActive(e.target.value as RosterActiveFilter)}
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
        <FilterSelect
          label="Function"
          value={functionFilter}
          options={[
            { value: "", label: "All functions" },
            ...FUNCTION_OPTIONS,
          ]}
          placeholder={false}
          onChange={(e) => setFunctionFilter(e.target.value)}
        />
      </FilterBar>

      {groups.isError ? (
        <EmptyState
          icon={Users}
          title="Review groups could not be loaded"
          description={describeError(groups.error)}
        />
      ) : (
        <DataTable
          columns={columns}
          data={groups.data?.groups ?? []}
          loading={groups.isPending}
          enableSorting={false}
          caption="Document Control review groups"
          emptyState={
            <EmptyState
              variant="plain"
              icon={Users}
              title="No groups match"
              description={
                filtersActive
                  ? "Try clearing filters or adjusting the search."
                  : "Seeded shift groups appear after migration. Add a group to extend the catalog."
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
        title="Add Review Group"
        description="Codes are stable identifiers and cannot be changed later."
      >
        <GroupForm
          mode="create"
          form={form}
          setForm={setForm}
          error={formError}
          pending={create.isPending}
          onCancel={() => setCreating(false)}
          onSubmit={() =>
            create.mutate({
              code: form.code,
              name: form.name,
              shift: form.shift,
              function: form.function,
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
        title="Edit Review Group"
        description={editing ? `Code ${editing.code} cannot be changed.` : undefined}
      >
        {editing && (
          <GroupForm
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
                  shift: form.shift,
                  function: form.function,
                  description: form.description || null,
                  displayOrder: Number(form.displayOrder) || 0,
                },
              })
            }
          />
        )}
      </Dialog>

      <Dialog
        open={managing !== null}
        onClose={() => {
          setManaging(null);
          setMemberError(null);
        }}
        title={managing ? `Members — ${managing.name}` : "Members"}
        description="Removing a member keeps the employee on the roster and preserves membership history."
      >
        {managing && (
          <div className="space-y-4">
            <form
              className="flex flex-col gap-2 sm:flex-row sm:items-end"
              onSubmit={(e) => {
                e.preventDefault();
                if (memberEmployeeId) addMember.mutate();
              }}
            >
              <label className="block min-w-0 flex-1 space-y-1">
                <span className="text-sm font-medium">Add employee</span>
                <select
                  value={memberEmployeeId}
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
                  onChange={(e) => setMemberEmployeeId(e.target.value)}
                >
                  <option value="">Select an active roster employee</option>
                  {availableEmployees.map((employee) => (
                    <option key={employee.id} value={employee.id}>
                      {employee.fullName}
                      {employee.employeeNumber ? ` (${employee.employeeNumber})` : ""}
                    </option>
                  ))}
                </select>
              </label>
              <Button type="submit" disabled={!memberEmployeeId || addMember.isPending}>
                Add
              </Button>
            </form>
            {memberError != null && (
              <p role="alert" className="text-sm text-destructive">
                {describeError(memberError)}
              </p>
            )}
            {detail.isError ? (
              <p className="text-sm text-destructive">{describeError(detail.error)}</p>
            ) : detail.isPending ? (
              <p className="text-sm text-muted-foreground">Loading members…</p>
            ) : (detail.data?.members.length ?? 0) === 0 ? (
              <p className="text-sm text-muted-foreground">No members yet.</p>
            ) : (
              <ul className="divide-y rounded-md border">
                {detail.data?.members.map((member) => (
                  <li
                    key={member.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
                  >
                    <div>
                      <div className="font-medium">{member.fullName}</div>
                      <div className="text-xs text-muted-foreground">
                        {member.employeeNumber ?? "No employee #"} · {member.sourceSystem}
                        {!member.employeeActive ? " · employee inactive" : ""}
                        {!member.active && member.leftAt
                          ? ` · left ${new Date(member.leftAt).toLocaleDateString()}`
                          : ""}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {member.active ? (
                        <StatusBadge tone="success">Active</StatusBadge>
                      ) : (
                        <StatusBadge tone="neutral">Former</StatusBadge>
                      )}
                      {member.active && (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={removeMember.isPending}
                          onClick={() => removeMember.mutate(member.id)}
                        >
                          Remove
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}

function GroupForm({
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
        label="Group name"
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
        maxLength={32}
        disabled={mode === "edit"}
        hint={
          mode === "create"
            ? "2–32 characters; letters, digits, underscores; stored uppercase."
            : "Immutable after creation."
        }
        error={fieldError(error, "code")}
        onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
      />
      <label className="block space-y-1">
        <span className="text-sm font-medium">Shift</span>
        <select
          value={form.shift}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
          onChange={(e) => setForm({ ...form, shift: e.target.value })}
        >
          {SHIFT_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        {fieldError(error, "shift") && (
          <span className="block text-xs text-destructive">{fieldError(error, "shift")}</span>
        )}
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Function</span>
        <select
          value={form.function}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
          onChange={(e) => setForm({ ...form, function: e.target.value })}
        >
          {FUNCTION_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        {fieldError(error, "function") && (
          <span className="block text-xs text-destructive">{fieldError(error, "function")}</span>
        )}
      </label>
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
