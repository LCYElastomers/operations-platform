import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsRegisterPage } from "@/features/documents/register-page";

const TITLE = "SOP Register";

export const metadata: Metadata = { title: TITLE };

export default function ProductionSopRegisterRoute() {
  const item = getNavItem("/documents/production");
  return (
    <DocumentsRegisterPage
      title={TITLE}
      description={item.description}
      workspace="production"
      defaultDocumentType="sop"
      lockDepartmentScope
    />
  );
}
