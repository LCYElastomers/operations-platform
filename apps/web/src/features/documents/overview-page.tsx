"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight, ClipboardCheck, ClipboardList, FileSpreadsheet, FileText } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { PageHeader } from "@/components/common/page-header";
import { panelClassName } from "@/components/common/panel";
import { StatusBadge } from "@/components/common/status-badge";
import { cn } from "@/lib/utils";

import { fetchSetup } from "./api";

const EYEBROW = "Document Control";

const areas = [
  {
    href: "/documents/register",
    label: "Document Register",
    description: "Catalog of controlled documents will appear here in a later package.",
    icon: ClipboardList,
  },
  {
    href: "/documents/reviews",
    label: "Reviews",
    description: "Track due reviews, open workflows, and complete sign-off and approval cycles.",
    icon: ClipboardCheck,
  },
  {
    href: "/documents/reports",
    label: "Reports",
    description: "Compliance and register exports will be configured when reporting is ready.",
    icon: FileSpreadsheet,
  },
] as const;

export function DocumentsOverviewPage({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  const setup = useQuery({ queryKey: ["documents", "setup"], queryFn: fetchSetup });

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Module"
        title={title}
        description={description}
        status={<StatusBadge tone="info">In development</StatusBadge>}
      />

      <section aria-labelledby="documents-purpose-heading" className="space-y-3">
        <h2 id="documents-purpose-heading" className="text-sm font-semibold text-muted-foreground">
          Purpose
        </h2>
        <div className={cn(panelClassName, "space-y-2 p-4")}>
          <p className="text-sm text-foreground">
            Document Control will be the Operations Platform home for controlled documents
            (SOPs, work instructions, policies, procedures, forms, and related types), department
            ownership, periodic reviews, and compliance reporting.
          </p>
          <p className="text-sm text-muted-foreground">
            This release includes the department catalog and controlled-document register.
            Review workflows are available in this release. Email notifications and imports are not
            enabled yet.
          </p>
        </div>
      </section>

      <section aria-labelledby="documents-foundation-heading" className="space-y-3">
        <h2 id="documents-foundation-heading" className="text-sm font-semibold text-muted-foreground">
          Foundation status
        </h2>
        {setup.isError ? (
          <EmptyState
            icon={FileText}
            title="Foundation status could not be loaded"
            description="Sign in with Document Control access, or confirm the API and database migration are available."
          />
        ) : setup.isPending ? (
          <p className="py-4 text-sm text-muted-foreground">Loading foundation status…</p>
        ) : (
          <ul className="divide-y rounded-lg border bg-card">
            <li className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span>Department catalog</span>
              <StatusBadge tone="success">
                {setup.data.activeDepartmentCount} active
                {setup.data.departmentCount !== setup.data.activeDepartmentCount
                  ? ` / ${setup.data.departmentCount} total`
                  : ""}
              </StatusBadge>
            </li>
            <li className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span>Default document type</span>
              <span className="font-mono text-xs text-muted-foreground uppercase">
                {setup.data.defaultDocumentType}
              </span>
            </li>
            <li className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span>Document register</span>
              <StatusBadge tone={setup.data.documentRegisterReady ? "success" : "warning"}>
                {setup.data.documentRegisterReady ? "Ready" : "Not ready"}
              </StatusBadge>
            </li>
            <li className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span>Reviews</span>
              <StatusBadge tone={setup.data.reviewsReady ? "success" : "warning"}>
                {setup.data.reviewsReady ? "Ready" : "Not ready"}
              </StatusBadge>
            </li>
            <li className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span>Reports</span>
              <StatusBadge tone="warning">Not ready</StatusBadge>
            </li>
          </ul>
        )}
      </section>

      <section aria-labelledby="documents-areas-heading" className="space-y-3">
        <h2 id="documents-areas-heading" className="text-sm font-semibold text-muted-foreground">
          {EYEBROW} areas
        </h2>
        <ul className="divide-y rounded-lg border bg-card">
          {areas.map((area) => {
            const Icon = area.icon;
            return (
              <li key={area.href}>
                <Link
                  href={area.href}
                  className="group flex items-center gap-4 px-4 py-4 transition-colors hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
                >
                  <div className="grid size-9 shrink-0 place-items-center rounded-md border bg-muted">
                    <Icon className="size-4 text-foreground/70" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">{area.label}</p>
                    <p className="truncate text-sm text-muted-foreground">{area.description}</p>
                  </div>
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground group-hover:text-foreground" />
                </Link>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
