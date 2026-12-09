import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsImportPage } from "@/features/documents/import-page";

const TITLE = "Import Documents";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsImportRoute() {
  const item = getNavItem("/documents/import");
  return <DocumentsImportPage title={TITLE} description={item.description} />;
}
