"use client";

import { ClipboardCheck } from "lucide-react";

import { EmptyState } from "@/components/common/empty-state";
import { PageHeader } from "@/components/common/page-header";
import { StatusBadge } from "@/components/common/status-badge";

export function DocumentsReviewsPage({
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
        icon={ClipboardCheck}
        title="Reviews are not available yet"
        description="Scheduled and in-progress controlled-document reviews will appear here once the review lifecycle is implemented. Nothing is shown until then."
      />
    </div>
  );
}
