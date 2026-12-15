import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { DocumentsReviewDetailPage } from "@/features/documents/review-detail-page";

export const metadata: Metadata = { title: "Document Review" };

export default async function DocumentReviewPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  if (!/^[1-9]\d{0,8}$/.test(id)) notFound();
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading review…</div>}>
      <DocumentsReviewDetailPage reviewId={Number(id)} />
    </Suspense>
  );
}