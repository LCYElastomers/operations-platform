import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsEmployeeRosterPage } from "@/features/documents/employee-roster-page";

const TITLE = "Employee Roster";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsEmployeeRosterRoute() {
  const item = getNavItem("/documents/employee-roster");
  return <DocumentsEmployeeRosterPage title={TITLE} description={item.description} />;
}
