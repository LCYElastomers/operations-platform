import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsOverviewPage } from "@/features/documents/overview-page";

const TITLE = "Overview";

export const metadata: Metadata = { title: "Quality Management System" };

export default function QmsOverviewRoute() {
  const item = getNavItem("/documents/departments/overview");
  return (
    <DocumentsOverviewPage
      title={TITLE}
      description={item.description}
      workspace="departments"
    />
  );
}
