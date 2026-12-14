import type { Metadata } from "next";
import { Suspense } from "react";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewsPage } from "@/features/documents/reviews-page";

const TITLE = "Review Planning";

export const metadata: Metadata = { title: TITLE };

export default function ProductionReviewPlanningRoute() {
  const item = getNavItem("/documents/production/planning");
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading…</div>}>
      <DocumentsReviewsPage
        title={TITLE}
        description={item.description}
        workspace="production"
        mode="planning"
        enableGroupAssignment
      />
    </Suspense>
  );
}
