"use client";

import { PageHeader } from "@/components/common/page-header";

import type { DocumentsWorkspace } from "./workspace";
import { workspaceTitle } from "./workspace";

/**
 * Consistent Document Control workspace heading:
 *   Quality Management System
 *   Document Register
 */
export function DocumentsWorkspaceHeader({
  workspace,
  page,
  description,
  status,
  actions,
}: {
  workspace: Exclude<DocumentsWorkspace, "all">;
  page: string;
  description?: string;
  status?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <PageHeader
      eyebrow="Document Control"
      title={workspaceTitle(workspace)}
      subtitle={page}
      description={description}
      status={status}
      actions={actions}
    />
  );
}
