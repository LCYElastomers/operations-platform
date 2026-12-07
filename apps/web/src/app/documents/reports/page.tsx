import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsReportsPage } from "@/features/documents/reports-page";

const TITLE = "Reports";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsReportsRoute() {
  const item = getNavItem("/documents/reports");
  return <DocumentsReportsPage title={TITLE} description={item.description} />;
}
