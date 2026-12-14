// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentsOverviewPage } from "./overview-page";

const dashboard = {
  asOf: "2026-12-08",
  dueSoonDays: 30,
  kpis: {
    totalActive: 4,
    current: 1,
    dueSoon: 1,
    overdue: 1,
    unscheduled: 1,
    awaitingApproval: 1,
    awaitingAssignment: 2,
  },
  compliance: [
    { code: "current", label: "Current", count: 1, percent: 25 },
    { code: "due_soon", label: "Due Soon", count: 1, percent: 25 },
    { code: "overdue", label: "Overdue", count: 1, percent: 25 },
    { code: "unscheduled", label: "Unscheduled", count: 1, percent: 25 },
  ],
  upcomingByMonth: Array.from({ length: 12 }, (_, index) => ({
    year: 2026,
    month: index + 1,
    label: `M${index + 1}`,
    count: index === 0 ? 1 : 0,
  })),
  byDepartment: [
    {
      departmentId: 1,
      code: "QUAL",
      name: "Quality",
      current: 1,
      dueSoon: 1,
      overdue: 0,
      unscheduled: 0,
      total: 2,
    },
    {
      departmentId: 2,
      code: "PROD",
      name: "Production",
      current: 0,
      dueSoon: 0,
      overdue: 1,
      unscheduled: 1,
      total: 2,
    },
  ],
  completionTrend: Array.from({ length: 12 }, (_, index) => ({
    year: 2026,
    month: index + 1,
    label: `C${index + 1}`,
    count: index === 3 ? 1 : 0,
  })),
  items: [
    {
      documentId: 1,
      documentNumber: "SOP-1",
      title: "Overdue SOP",
      documentType: "sop",
      departmentId: 1,
      departmentCode: "QUAL",
      departmentName: "Quality",
      reviewFrequencyDays: 365,
      dueNext: "2026-11-01",
      lastCompletedOn: null,
      reviewCompliance: "overdue",
      reviewComplianceLabel: "Overdue",
      daysUntilDue: -37,
      daysOverdue: 37,
      sharepointUrl: null,
      openReviewId: 9,
      openReviewStatus: "pending_approval",
      openReviewStatusLabel: "Pending Approval",
      assignedReviewerUserId: "u1",
      assignedReviewerName: "Ada",
      reviewDueDate: "2026-11-01",
    },
    {
      documentId: 2,
      documentNumber: "SOP-2",
      title: "Current SOP that is not actionable by default",
      documentType: "sop",
      departmentId: 1,
      departmentCode: "QUAL",
      departmentName: "Quality",
      reviewFrequencyDays: 365,
      dueNext: "2027-06-01",
      lastCompletedOn: null,
      reviewCompliance: "current",
      reviewComplianceLabel: "Current",
      daysUntilDue: 175,
      daysOverdue: null,
      sharepointUrl: null,
      openReviewId: null,
      openReviewStatus: null,
      openReviewStatusLabel: null,
      assignedReviewerUserId: null,
      assignedReviewerName: null,
      reviewDueDate: null,
    },
  ],
};

vi.mock("./api", () => ({
  fetchComplianceDashboard: vi.fn(async () => dashboard),
  fetchDepartmentReference: vi.fn(async () => ({
    departments: [
      {
        id: 1,
        code: "QUAL",
        name: "Quality",
        description: null,
        active: true,
        displayOrder: 1,
      },
    ],
  })),
  fetchClassificationReference: vi.fn(async () => ({
    classifications: [
      {
        id: 1,
        code: "CTRL",
        name: "Controlled",
        description: null,
        active: true,
        displayOrder: 1,
      },
    ],
  })),
  fetchDocumentTypes: vi.fn(async () => ({
    documentTypes: [{ code: "sop", name: "SOP", isDefault: true }],
    defaultCode: "sop",
  })),
  fetchEligibleReviewers: vi.fn(async () => ({
    reviewers: [{ id: "u1", name: "Ada", email: "ada@example.com" }],
  })),
}));

vi.mock("@/features/auth/use-session", () => ({
  usePermissions: () => ({
    has: (code: string) =>
      code === "documentControl.manageReviews" || code === "documentControl.view",
  }),
}));

vi.mock("@/components/common/bar-chart", () => ({
  BarChart: ({ title }: { title: string }) => <div data-chart={title}>{title}</div>,
}));

vi.mock("@/components/common/donut-chart", () => ({
  DonutChart: ({ title }: { title: string }) => <div data-chart={title}>{title}</div>,
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

let root: Root | null = null;
let container: HTMLDivElement;
let queryClient: QueryClient;

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

async function renderPage() {
  root = createRoot(container);
  await act(async () => {
    root!.render(
      <QueryClientProvider client={queryClient}>
        <DocumentsOverviewPage title="Document Control" description="Compliance dashboard" />
      </QueryClientProvider>,
    );
  });
  await settle();
  await settle();
}

describe("DocumentsOverviewPage", () => {
  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
  });

  afterEach(async () => {
    const { fetchComplianceDashboard } = await import("./api");
    vi.mocked(fetchComplianceDashboard).mockResolvedValue(dashboard);
    act(() => {
      root?.unmount();
    });
    root = null;
    container.remove();
    queryClient.clear();
  });

  it("renders KPI grid, charts, actionable list, and manage links", async () => {
    await renderPage();

    expect(container.textContent).toContain("Total Active Documents");
    expect(container.textContent).toContain("Awaiting Approval");
    expect(container.querySelector('[aria-label="Compliance KPIs"]')?.className).toContain(
      "xl:grid-cols-6",
    );
    expect(container.querySelector('[aria-label="Compliance charts"]')?.className).toContain(
      "lg:grid-cols-2",
    );
    expect(container.querySelector('[data-chart="Compliance Donut"]')).toBeTruthy();
    expect(container.querySelector('[data-chart="Upcoming Reviews"]')).toBeTruthy();
    expect(container.querySelector('[data-chart="Compliance by Department"]')).toBeTruthy();
    expect(container.querySelector('[data-chart="Review Completion Trend"]')).toBeTruthy();
    expect(container.textContent).toContain("SOP-1");
    expect(container.textContent).not.toContain("SOP-2");
    expect(container.textContent).toContain("Manage Review");
    expect(container.querySelector('a[href="/documents/reviews/9"]')).toBeTruthy();
    expect(container.querySelector('a[href="/documents/production/overview"]')).toBeTruthy();
    expect(container.querySelector('a[href="/documents/departments/overview"]')).toBeTruthy();
    expect(container.textContent).toContain("Quality Management System");
    expect(container.textContent).toContain("View All");
    expect(container.textContent).toContain("Classification");
    expect(container.textContent).toContain("Assigned reviewer");
  });

  it("orders KPI cards with overdue before due soon and current", async () => {
    await renderPage();
    const labels = [...container.querySelectorAll('[aria-label="Compliance KPIs"] button')].map(
      (button) => button.textContent ?? "",
    );
    const overdueAt = labels.findIndex((text) => text.includes("Overdue"));
    const dueSoonAt = labels.findIndex((text) => text.includes("Due Within 30 Days"));
    const currentAt = labels.findIndex((text) => text.includes("Current"));
    expect(overdueAt).toBeGreaterThanOrEqual(0);
    expect(dueSoonAt).toBeGreaterThan(overdueAt);
    expect(currentAt).toBeGreaterThan(dueSoonAt);
  });

  it("filters the actionable list when an overdue KPI is pressed", async () => {
    const { fetchComplianceDashboard } = await import("./api");
    await renderPage();

    const overdue = [...container.querySelectorAll("button")].find((button) =>
      button.textContent?.includes("Overdue"),
    );
    expect(overdue).toBeTruthy();
    await act(async () => overdue!.click());
    await settle();

    expect(fetchComplianceDashboard).toHaveBeenCalledWith(
      expect.objectContaining({ reviewStatus: "overdue" }),
      expect.anything(),
    );
  });

  it("View All reveals the full query result set", async () => {
    await renderPage();
    expect(container.textContent).not.toContain("SOP-2");

    const viewAll = [...container.querySelectorAll("button")].find((button) =>
      button.textContent?.includes("View All"),
    );
    expect(viewAll).toBeTruthy();
    await act(async () => viewAll!.click());
    await settle();

    expect(container.textContent).toContain("SOP-2");
  });

  it("keeps all four chart panels when the register is empty", async () => {
    const { fetchComplianceDashboard } = await import("./api");
    vi.mocked(fetchComplianceDashboard).mockResolvedValueOnce({
      ...dashboard,
      kpis: {
        totalActive: 0,
        current: 0,
        dueSoon: 0,
        overdue: 0,
        unscheduled: 0,
        awaitingApproval: 0,
      },
      compliance: dashboard.compliance.map((slice) => ({ ...slice, count: 0, percent: 0 })),
      upcomingByMonth: dashboard.upcomingByMonth.map((row) => ({ ...row, count: 0 })),
      byDepartment: dashboard.byDepartment.map((row) => ({
        ...row,
        current: 0,
        dueSoon: 0,
        overdue: 0,
        unscheduled: 0,
        total: 0,
      })),
      completionTrend: dashboard.completionTrend.map((row) => ({ ...row, count: 0 })),
      items: [],
    });

    await renderPage();

    expect(container.querySelector('[aria-label="Compliance KPIs"]')).toBeTruthy();
    expect(container.querySelectorAll('[aria-label="Compliance KPIs"] button')).toHaveLength(6);
    expect(container.querySelector('[aria-label="Compliance charts"]')?.className).toContain(
      "lg:grid-cols-2",
    );
    expect(container.querySelector('[data-chart="Compliance Donut"]')).toBeTruthy();
    expect(container.querySelector('[data-chart="Upcoming Reviews"]')).toBeTruthy();
    expect(container.querySelector('[data-chart="Compliance by Department"]')).toBeTruthy();
    expect(container.querySelector('[data-chart="Review Completion Trend"]')).toBeTruthy();
    expect(container.textContent).toContain("No documents in this view");
  });
});
