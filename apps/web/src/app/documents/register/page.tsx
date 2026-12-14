import type { Metadata } from "next";

import { DocumentsRegisterPage } from "@/features/documents/register-page";

const TITLE = "Document Register";

export const metadata: Metadata = { title: TITLE };

/** Legacy plant-wide register URL (bookmarks). Prefer workspace routes in nav. */
export default function DocumentsRegisterRoute() {
  return (
    <DocumentsRegisterPage
      title={TITLE}
      description="Plant-wide controlled-document register. Prefer Production SOP Management or Quality Management System workspaces for scoped work."
      workspace="all"
    />
  );
}
