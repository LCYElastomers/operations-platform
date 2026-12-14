import type { Metadata } from "next";
import { Suspense } from "react";

import { DocumentsReviewsPage } from "@/features/documents/reviews-page";

const TITLE = "Reviews";

export const metadata: Metadata = { title: TITLE };

/** Legacy plant-wide tracker URL (bookmarks). Prefer workspace routes in nav. */
export default function DocumentsReviewsRoute() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading reviews…</div>}>
      <DocumentsReviewsPage
        title={TITLE}
        description="Plant-wide review tracker. Prefer Production SOP Management or Quality Management System workspaces for scoped work. Review detail links remain /documents/reviews/[id]."
        workspace="all"
        mode="tracker"
        enableGroupAssignment
      />
    </Suspense>
  );
}
