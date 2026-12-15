import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsReviewPacketTemplatesPage } from "@/features/documents/review-packet-templates-page";

const TITLE = "Review Packet Templates";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsReviewPacketTemplatesRoute() {
  const item = getNavItem("/documents/admin/review-packets");
  return <DocumentsReviewPacketTemplatesPage title={TITLE} description={item.description} />;
}
