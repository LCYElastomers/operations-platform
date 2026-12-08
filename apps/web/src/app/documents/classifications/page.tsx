import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsClassificationsPage } from "@/features/documents/classifications-page";

const TITLE = "Classifications";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsClassificationsRoute() {
  const item = getNavItem("/documents/classifications");
  return <DocumentsClassificationsPage title={TITLE} description={item.description} />;
}
