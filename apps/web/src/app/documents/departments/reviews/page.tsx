import type { Metadata } from "next";
import { Suspense } from "react";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewsPage } from "@/features/documents/reviews-page";

const TITLE = "Document Reviews";

export const metadata: Metadata = { title: TITLE };

export default function QmsDocumentReviewsRoute() {
  const item = getNavItem("/documents/departments/reviews");
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading…</div>}>
      <DocumentsReviewsPage
        title={TITLE}
        description={item.description}
        workspace="departments"
        mode="tracker"
        enableGroupAssignment={false}
      />
    </Suspense>
  );
}
