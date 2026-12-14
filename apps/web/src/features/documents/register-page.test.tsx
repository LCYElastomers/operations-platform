// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentsRegisterPage } from "./register-page";

const documents = [
  {
    id: 1,
    documentNumber: "QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG",
    title:
      "Calibration and verification procedure for laboratory analytical balances including quarterly cross-checks",
    documentType: "sop",
    documentTypeLabel: "SOP",
    departmentId: 1,
    departmentCode: "QUAL",
    departmentName: "Quality",
    classificationId: 15,
    classificationCode: "QMS",
    classificationName: "Quality Management System",
    revision: null,
    revisionLabel: "Not Verified",
    revisionEffectiveDate: null,
    reviewFrequencyDays: 1,
    reviewFrequencyUnit: "years",
    reviewFrequencyLabel: "Annual",
    dueNext: "2026-01-15",
    lastCompletedOn: null,
    documentOwner: "Pat Owner",
    sharepointUrl: "https://example.sharepoint.com/sites/docs/qms-42",
    notes: null,
    status: "active",
    statusLabel: "Active",
    source: "spreadsheet",
    sourceId: "import:1:2",
    metadataVerificationStatus: "needs_verification",
    metadataVerificationStatusLabel: "Needs Verification",
    metadataIssues: ["missing_status"],
    metadataIssueLabels: ["Document status was missing (defaulted to Active)"],
    metadataVerifiedAt: null,
    metadataVerifiedBy: null,
    version: 1,
    reviewCompliance: "overdue",
    reviewComplianceLabel: "Overdue",
    requiresSecondaryApproval: false,
    archivedAt: null,
    archiveReason: null,
    createdAt: "2026-12-01T00:00:00Z",
    updatedAt: "2026-12-01T00:00:00Z",
  },
  {
    id: 2,
    documentNumber: "IMS-003",
    title: "Integrated management overview",
    documentType: "sop",
    documentTypeLabel: "SOP",
    departmentId: 1,
    departmentCode: "QUAL",
    departmentName: "Quality",
    classificationId: 21,
    classificationCode: "IMS",
    classificationName: "Integrated Management System",
    revision: "A",
    revisionLabel: "A",
    revisionEffectiveDate: "2025-03-18",
    reviewFrequencyDays: null,
    reviewFrequencyUnit: "days",
    reviewFrequencyLabel: "Not set",
    dueNext: null,
    lastCompletedOn: null,
    documentOwner: "Alex Owner",
    sharepointUrl: null,
    notes: null,
    status: "active",
    statusLabel: "Active",
    source: "spreadsheet",
    sourceId: "import:1:4",
    metadataVerificationStatus: "needs_verification",
    metadataVerificationStatusLabel: "Needs Verification",
    metadataIssues: ["frequency_confirmation_required"],
    metadataIssueLabels: ["Review frequency needs confirmation"],
    metadataVerifiedAt: null,
    metadataVerifiedBy: null,
    version: 1,
    reviewCompliance: "unscheduled",
    reviewComplianceLabel: "Unscheduled",
    requiresSecondaryApproval: false,
    archivedAt: null,
    archiveReason: null,
    createdAt: "2026-12-01T00:00:00Z",
    updatedAt: "2026-12-01T00:00:00Z",
  },
  {
    id: 3,
    documentNumber: "SMS-029",
    title: "Retired safety briefing",
    documentType: "sop",
    documentTypeLabel: "SOP",
    departmentId: 2,
    departmentCode: "SAFE",
    departmentName: "Safety",
    classificationId: 17,
    classificationCode: "SMS",
    classificationName: "Safety Management System",
    revision: "New",
    revisionLabel: "New",
    revisionEffectiveDate: "2024-06-22",
    reviewFrequencyDays: 1,
    reviewFrequencyUnit: "years",
    reviewFrequencyLabel: "Annual",
    dueNext: "2027-06-22",
    lastCompletedOn: null,
    documentOwner: "Sam Owner",
    sharepointUrl: null,
    notes: null,
    status: "archived",
    statusLabel: "Archived",
    source: "manual",
    sourceId: null,
    metadataVerificationStatus: "verified",
    metadataVerificationStatusLabel: "Verified",
    metadataIssues: [],
    metadataIssueLabels: [],
    metadataVerifiedAt: "2026-12-01T00:00:00Z",
    metadataVerifiedBy: "u1",
    version: 2,
    reviewCompliance: "current",
    reviewComplianceLabel: "Current",
    requiresSecondaryApproval: false,
    archivedAt: "2026-12-01T00:00:00Z",
    archiveReason: "Superseded",
    createdAt: "2026-12-01T00:00:00Z",
    updatedAt: "2026-12-01T00:00:00Z",
  },
];

vi.mock("@/features/auth/use-session", () => ({
  usePermissions: () => ({
    has: (permission: string) =>
      [
        "documentControl.create",
        "documentControl.edit",
        "documentControl.archive",
      ].includes(permission),
  }),
}));

vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return {
    ...actual,
    fetchDepartmentReference: vi.fn(async () => ({
      departments: [{ id: 1, code: "QUAL", name: "Quality", active: true, displayOrder: 1 }],
    })),
    fetchClassificationReference: vi.fn(async () => ({
      classifications: [
        { id: 15, code: "QMS", name: "Quality Management System", active: true, displayOrder: 1 },
        { id: 21, code: "IMS", name: "Integrated Management System", active: true, displayOrder: 2 },
      ],
    })),
    fetchDocumentTypes: vi.fn(async () => ({
      documentTypes: [{ code: "sop", name: "SOP" }],
      defaultCode: "sop",
    })),
    fetchControlledDocuments: vi.fn(async () => ({ documents })),
  };
});

describe("DocumentsRegisterPage", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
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

  it("renders compact list with primary filters and more-filters disclosure", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    await act(async () => {
      root.render(
        <QueryClientProvider client={client}>
          <DocumentsRegisterPage title="Document Register" description="Test" />
        </QueryClientProvider>,
      );
    });
    await vi.waitFor(() => {
      expect(container.textContent).toContain("QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG");
    });

    expect(container.textContent).toContain("Document Register");
    expect(container.textContent).toContain("More filters");
    expect(container.textContent).toContain("IMS-003");
    expect(container.textContent).toContain("Needs Verification");
    expect(container.textContent).toContain("Not set");
    expect(container.textContent).toContain("Archived");
    expect(container.querySelectorAll("button").length).toBeGreaterThan(0);
    const detailsButtons = [...container.querySelectorAll("button")].filter(
      (button) => button.textContent?.trim() === "Details",
    );
    expect(detailsButtons.length).toBeGreaterThan(0);
    expect(container.textContent).toContain("Open Document");
    expect(container.querySelector('button[aria-label="More actions"]')).not.toBeNull();
    expect(container.querySelector("table")).toBeNull();
  });

  it("shows empty state when no documents match", async () => {
    const api = await import("./api");
    vi.mocked(api.fetchControlledDocuments).mockResolvedValueOnce({ documents: [] });
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    await act(async () => {
      root.render(
        <QueryClientProvider client={client}>
          <DocumentsRegisterPage title="Document Register" />
        </QueryClientProvider>,
      );
    });
    await vi.waitFor(() => {
      expect(container.textContent).toContain("No documents match");
    });
  });

  it("scopes QMS register fetch and keeps archive/restore overflow actions", async () => {
    const api = await import("./api");
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    await act(async () => {
      root.render(
        <QueryClientProvider client={client}>
          <DocumentsRegisterPage
            title="Document Register"
            workspace="departments"
            lockDepartmentScope
          />
        </QueryClientProvider>,
      );
    });
    await vi.waitFor(() => {
      expect(container.textContent).toContain("IMS-003");
    });
    expect(vi.mocked(api.fetchControlledDocuments)).toHaveBeenCalled();
    const call = vi.mocked(api.fetchControlledDocuments).mock.calls.at(-1)?.[0];
    expect(call?.departmentScope).toBe("departments");
    expect(container.querySelector('button[aria-label="More actions"]')).not.toBeNull();
    expect(container.querySelector('button[aria-haspopup="listbox"]')).not.toBeNull();
  });
});
