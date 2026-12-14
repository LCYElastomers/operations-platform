import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsRegisterPage } from "@/features/documents/register-page";

const TITLE = "Document Register";

export const metadata: Metadata = { title: TITLE };

export default function DepartmentDocumentsRegisterRoute() {
  const item = getNavItem("/documents/departments/register");
  return (
    <DocumentsRegisterPage
      title={TITLE}
      description={item.description}
      workspace="departments"
      lockDepartmentScope
    />
  );
}
