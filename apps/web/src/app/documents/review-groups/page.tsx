import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewGroupsPage } from "@/features/documents/review-groups-page";

const TITLE = "Review Groups";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsReviewGroupsRoute() {
  const item = getNavItem("/documents/review-groups");
  return <DocumentsReviewGroupsPage title={TITLE} description={item.description} />;
}
