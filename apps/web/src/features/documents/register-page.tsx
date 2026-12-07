"use client";

import { ClipboardList } from "lucide-react";

import { EmptyState } from "@/components/common/empty-state";
import { PageHeader } from "@/components/common/page-header";
import { StatusBadge } from "@/components/common/status-badge";

export function DocumentsRegisterPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Document Control"
        title={title}
        description={description}
        status={<StatusBadge tone="info">In development</StatusBadge>}
      />
      <EmptyState
        icon={ClipboardList}
        title="Document register is not available yet"
        description="Controlled document records will be managed here in a later package. No documents have been created, and no actions are offered until the register is implemented."
      />
    </div>
  );
}
