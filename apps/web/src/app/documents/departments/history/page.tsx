import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewHistoryPage } from "@/features/documents/review-history-page";

const TITLE = "Review History";

export const metadata: Metadata = { title: TITLE };

export default function DepartmentDocumentsHistoryRoute() {
  const item = getNavItem("/documents/departments/history");
  return (
    <DocumentsReviewHistoryPage
      title={TITLE}
      description={item.description}
      workspace="departments"
    />
  );
}
