import type { Metadata } from "next";
import { Suspense } from "react";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewsPage } from "@/features/documents/reviews-page";

const TITLE = "Review Assignments";

export const metadata: Metadata = { title: TITLE };

export default function ProductionReviewAssignmentsRoute() {
  const item = getNavItem("/documents/production/reviews");
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading…</div>}>
      <DocumentsReviewsPage
        title={TITLE}
        description={item.description}
        workspace="production"
        mode="assignments"
        enableGroupAssignment
      />
    </Suspense>
  );
}
