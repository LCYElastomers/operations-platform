import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsOverviewPage } from "@/features/documents/overview-page";

const TITLE = "Document Control";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsOverviewRoute() {
  const item = getNavItem("/documents");
  return <DocumentsOverviewPage title={TITLE} description={item.description} />;
}
