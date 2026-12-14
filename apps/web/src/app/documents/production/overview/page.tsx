import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsOverviewPage } from "@/features/documents/overview-page";

const TITLE = "Overview";

export const metadata: Metadata = { title: "Production SOP Management" };

export default function ProductionOverviewRoute() {
  const item = getNavItem("/documents/production/overview");
  return (
    <DocumentsOverviewPage
      title={TITLE}
      description={item.description}
      workspace="production"
    />
  );
}
