import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewsPage } from "@/features/documents/reviews-page";

const TITLE = "Reviews";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsReviewsRoute() {
  const item = getNavItem("/documents/reviews");
  return <DocumentsReviewsPage title={TITLE} description={item.description} />;
}
