"use client";

import { FileSpreadsheet } from "lucide-react";

import { EmptyState } from "@/components/common/empty-state";
import { PageHeader } from "@/components/common/page-header";
import { StatusBadge } from "@/components/common/status-badge";

export function DocumentsReportsPage({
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
        icon={FileSpreadsheet}
        title="Reports are not configured yet"
        description="Document Control exports will use the shared reporting platform when they are added. No report keys or downloads are available in this foundation release."
      />
    </div>
  );
}
