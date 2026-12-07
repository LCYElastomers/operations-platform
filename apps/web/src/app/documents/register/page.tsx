import type { Metadata } from "next";

import { getNavItem } from "@/config/navigation";
import { DocumentsRegisterPage } from "@/features/documents/register-page";

const TITLE = "Document Register";

export const metadata: Metadata = { title: TITLE };

export default function DocumentsRegisterRoute() {
  const item = getNavItem("/documents/register");
  return <DocumentsRegisterPage title={TITLE} description={item.description} />;
}
