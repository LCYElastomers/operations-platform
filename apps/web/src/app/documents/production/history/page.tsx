import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewHistoryPage } from "@/features/documents/review-history-page";

const TITLE = "Review History";

export const metadata: Metadata = { title: TITLE };

export default function ProductionReviewHistoryRoute() {
  const item = getNavItem("/documents/production/history");
  return (
    <DocumentsReviewHistoryPage
      title={TITLE}
      description={item.description}
      workspace="production"
    />
  );
}
