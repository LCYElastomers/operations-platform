"use client";

import { useQuery } from "@tanstack/react-query";
import { History } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/common/data-table";
import { EmptyState } from "@/components/common/empty-state";
import { FilterBar, FilterInput } from "@/components/common/filter-bar";
import { PageHeader } from "@/components/common/page-header";
import { StatusBadge } from "@/components/common/status-badge";
import { buttonVariants } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import { fetchReviewHistory, type DocumentReview } from "./api";
import { DocumentsWorkspaceHeader } from "./workspace-header";
import { workspaceToDepartmentScope } from "./workspace";

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return (error.detail?.message as string | undefined) ?? error.message;
  }
  return "Something went wrong.";
}

export function DocumentsReviewHistoryPage({
  title,
  description,
  workspace = "all",
}: {
  title: string;
  description?: string;
  workspace?: "all" | "production" | "departments";
}) {
  const [draftQ, setDraftQ] = useState("");
  const [q, setQ] = useState("");
  const departmentScope = workspaceToDepartmentScope(workspace);

  const history = useQuery({
    queryKey: ["documents", "reviews", "history", departmentScope],
    queryFn: () => fetchReviewHistory({ departmentScope, limit: 200 }),
  });

  const filtered = useMemo(() => {
    const items = history.data?.reviews ?? [];
    const needle = q.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((row) => {
      const hay = `${row.documentNumber} ${row.documentTitle} ${row.assignedReviewerName}`.toLowerCase();
      return hay.includes(needle);
    });
  }, [history.data?.reviews, q]);

  const columns = useMemo<DataTableColumn<DocumentReview>[]>(
    () => [
      {
        accessorKey: "documentNumber",
        header: "Document",
        cell: ({ row }) => (
          <span className="font-mono text-xs font-medium">{row.original.documentNumber}</span>
        ),
      },
      {
        accessorKey: "documentTitle",
        header: "Title",
        cell: ({ row }) => <span className="font-medium">{row.original.documentTitle}</span>,
      },
      {
        id: "department",
        header: "Department",
        cell: ({ row }) => row.original.departmentName,
      },
      {
        accessorKey: "assignedReviewerName",
        header: "Reviewer",
      },
      {
        id: "completed",
        header: "Completed",
        cell: ({ row }) =>
          row.original.completedAt
            ? new Date(row.original.completedAt).toLocaleDateString()
            : "—",
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <StatusBadge tone="success">{row.original.statusLabel}</StatusBadge>
        ),
      },
      {
        id: "actions",
        header: "Actions",
        enableSorting: false,
        cell: ({ row }) => (
          <Link
            href={`/documents/reviews/${row.original.id}`}
            className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}
          >
            Open
          </Link>
        ),
      },
    ],
    [],
  );

  return (
    <div className="space-y-5">
      {workspace === "all" ? (
        <PageHeader eyebrow="Document Control" title={title} description={description} />
      ) : (
        <DocumentsWorkspaceHeader workspace={workspace} page={title} description={description} />
      )}

      <FilterBar
        actions={
          <button
            type="button"
            className={cn(buttonVariants({ variant: "outline", size: "sm" }))}
            onClick={() => setQ(draftQ.trim())}
          >
            Search
          </button>
        }
      >
        <FilterInput
          label="Search"
          value={draftQ}
          placeholder="Number, title, or reviewer"
          onChange={(e) => setDraftQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") setQ(draftQ.trim());
          }}
        />
      </FilterBar>

      {history.isError ? (
        <EmptyState
          icon={History}
          title="Review history could not be loaded"
          description={describeError(history.error)}
        />
      ) : (
        <DataTable
          columns={columns}
          data={filtered}
          loading={history.isPending}
          enableSorting={false}
          caption="Completed document reviews"
          emptyState={
            <EmptyState
              variant="plain"
              icon={History}
              title="No completed reviews"
              description="Completed review cycles for this workspace will appear here."
            />
          }
        />
      )}
    </div>
  );
}
