import type { Metadata } from "next";
import { Suspense } from "react";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewsPage } from "@/features/documents/reviews-page";

const TITLE = "Reviews";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsReviewsRoute() {
  const item = getNavItem("/documents/reviews");
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading reviews…</div>}>
      <DocumentsReviewsPage title={TITLE} description={item.description} />
    </Suspense>
  );
}
