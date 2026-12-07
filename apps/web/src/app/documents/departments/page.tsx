import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsDepartmentsPage } from "@/features/documents/departments-page";

const TITLE = "Departments";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsDepartmentsRoute() {
  const item = getNavItem("/documents/departments");
  return <DocumentsDepartmentsPage title={TITLE} description={item.description} />;
}
