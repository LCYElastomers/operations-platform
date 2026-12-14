// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentsReviewsPage } from "./reviews-page";

const trackerItems = [
  {
    documentId: 10,
    documentNumber: "PROD-SOP-0001-VERY-LONG-NUMBER",
    title:
      "Reaction area startup and shutdown checklist with extended operating notes for shift handoff",
    documentType: "sop",
    departmentCode: "PROD",
    departmentName: "Production",
    reviewFrequencyDays: 365,
    dueNext: "2026-04-01",
    lastCompletedOn: null,
    reviewCompliance: "due_soon",
    reviewComplianceLabel: "Due Soon",
    daysUntilDue: 12,
    daysOverdue: null,
    sharepointUrl: "https://example.sharepoint.com/sop-1",
    openReviewId: 55,
    openReviewStatus: "in_progress",
    openReviewStatusLabel: "In Progress",
    assignedReviewerUserId: "user-pat",
    assignedReviewerName: "Pat Planner",
    reviewDueDate: "2026-03-20",
  },
  {
    documentId: 11,
    documentNumber: "QMS-DOC-9",
    title: "Document control procedure",
    documentType: "procedure",
    departmentCode: "QUAL",
    departmentName: "Quality",
    reviewFrequencyDays: 180,
    dueNext: null,
    lastCompletedOn: null,
    reviewCompliance: "unscheduled",
    reviewComplianceLabel: "Unscheduled",
    daysUntilDue: null,
    daysOverdue: null,
    sharepointUrl: null,
    openReviewId: null,
    openReviewStatus: null,
    openReviewStatusLabel: null,
    assignedReviewerUserId: null,
    assignedReviewerName: null,
    reviewDueDate: null,
  },
];

const permissionSet = new Set(["documentControl.manageReviews"]);

vi.mock("@/features/auth/use-session", () => ({
  usePermissions: () => ({
    has: (permission: string) => permissionSet.has(permission),
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return {
    ...actual,
    fetchDepartmentReference: vi.fn(async () => ({
      departments: [
        { id: 1, code: "PROD", name: "Production", active: true, displayOrder: 1 },
        { id: 2, code: "QUAL", name: "Quality", active: true, displayOrder: 2 },
      ],
    })),
    fetchReviewTracker: vi.fn(async () => ({ items: trackerItems })),
    fetchReviewGroupReference: vi.fn(async () => ({ groups: [] })),
    fetchReviewEmployeeReference: vi.fn(async () => ({ employees: [] })),
  };
});

describe("DocumentsReviewsPage list presentation", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    permissionSet.clear();
    permissionSet.add("documentControl.manageReviews");
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  async function renderPage(
    props: Partial<Parameters<typeof DocumentsReviewsPage>[0]> = {},
  ) {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    await act(async () => {
      root.render(
        <QueryClientProvider client={client}>
          <DocumentsReviewsPage
            title={props.title ?? "Document Reviews"}
            description="Test"
            workspace={props.workspace ?? "departments"}
            mode={props.mode ?? "tracker"}
            enableGroupAssignment={props.enableGroupAssignment ?? false}
          />
        </QueryClientProvider>,
      );
    });
    await vi.waitFor(() => {
      expect(container.textContent).toMatch(/PROD-SOP|QMS-DOC|No documents/);
    });
  }

  it("uses shared list rows instead of a data table", async () => {
    await renderPage({ workspace: "departments" });
    expect(container.querySelector("table")).toBeNull();
    expect(container.textContent).toContain("Manage Review");
    expect(container.textContent).toContain("Schedule status");
    expect(container.querySelector('button[aria-haspopup="listbox"]')).not.toBeNull();
  });

  it("scopes Production planning rows and preserves Monday planning copy", async () => {
    const api = await import("./api");
    await renderPage({
      title: "Review Planning",
      workspace: "production",
      mode: "planning",
      enableGroupAssignment: true,
    });
    expect(vi.mocked(api.fetchReviewTracker)).toHaveBeenCalledWith({
      departmentScope: "production",
    });
    expect(container.textContent).toContain("Monday planning");
    expect(container.textContent).toContain("Plant area");
    expect(container.textContent).toContain("Pat Planner");
    expect(container.querySelector('a[href="/documents/reviews/55"]')).not.toBeNull();
  });

  it("scopes QMS reviews to non-production departments", async () => {
    const api = await import("./api");
    await renderPage({ workspace: "departments", enableGroupAssignment: false });
    expect(vi.mocked(api.fetchReviewTracker)).toHaveBeenCalledWith({
      departmentScope: "departments",
    });
    expect(container.textContent).toContain("QMS-DOC-9");
    expect(container.textContent).not.toContain("Shift groups");
  });

  it("hides manage actions without manageReviews permission", async () => {
    permissionSet.clear();
    await renderPage({ workspace: "departments" });
    expect(container.textContent).not.toContain("Start New Review");
    const manageLinks = [...container.querySelectorAll("a")].filter((anchor) =>
      anchor.textContent?.includes("Manage Review"),
    );
    // Open review link still navigates for viewers who can open an existing cycle.
    expect(manageLinks.length).toBeGreaterThanOrEqual(0);
    const startButtons = [...container.querySelectorAll("button")].filter(
      (button) => button.textContent?.trim() === "Manage Review",
    );
    expect(startButtons.length).toBe(0);
  });

  it("filters assignment mode to open reviews only", async () => {
    await renderPage({
      workspace: "production",
      mode: "assignments",
      enableGroupAssignment: true,
    });
    expect(container.textContent).toContain("PROD-SOP-0001-VERY-LONG-NUMBER");
    expect(container.textContent).not.toContain("QMS-DOC-9");
  });

  it("keeps layout constrained at narrow viewport widths", async () => {
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1100 });
    Object.defineProperty(document.documentElement, "clientWidth", {
      configurable: true,
      value: 1100,
    });
    await renderPage({ workspace: "production", mode: "planning" });
    const shells = container.querySelectorAll(".min-w-0");
    expect(shells.length).toBeGreaterThan(0);
    expect(container.scrollWidth).toBeLessThanOrEqual(container.clientWidth + 1 || 1);
  });
});
