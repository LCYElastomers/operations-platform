// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OverviewPage } from "./overview-page";
import { SettingsPage } from "./settings-page";
import { TemplatesPage } from "./templates-page";

const LONG_TEMPLATE_CODE = "document_control.review.approval_requested";

vi.mock("@/features/auth/use-session", () => ({
  usePermissions: () => ({
    has: (code: string) =>
      code === "notifications.settings.manage" ||
      code === "notifications.view" ||
      code === "notifications.templates.manage",
  }),
}));

vi.mock("./use-notifications", () => ({
  useOverview: () => ({
    isPending: false,
    isError: false,
    error: null,
    data: {
      provider: "resend",
      apiKeyConfigured: true,
      deliveryMode: "disabled",
      emailEnabled: false,
      emergencyPause: false,
      pendingOutbox: 0,
      acceptedCount: 0,
      failedCount: 0,
      warnings: ["Email delivery is disabled."],
      recentDeliveries: [],
    },
  }),
  useNotificationSettings: () => ({
    isPending: false,
    isError: false,
    error: null,
    data: {
      provider: "resend",
      apiKeyConfigured: true,
      emailEnabled: false,
      deliveryMode: "disabled",
      emailFromAddress: "noreply@example.com",
      emailFromName: "Ops",
      emailReplyTo: null,
      emailRedirectTo: null,
      emergencyPause: false,
    },
  }),
  useTemplates: () => ({
    isPending: false,
    isError: false,
    error: null,
    data: [
      {
        id: 1,
        code: LONG_TEMPLATE_CODE,
        displayName: "Document Control approval requested",
        description: "",
        moduleCode: "documentControl",
        active: true,
        currentPublishedRevisionId: null,
        draftRevision: {
          id: 10,
          templateId: 1,
          revisionNumber: 1,
          status: "draft",
          subjectTemplate: "Approval Requested: {{document.number}}",
          htmlTemplate: "<p>Hello</p>",
          textTemplate: "Hello",
          variableSchemaJson: {},
          createdAt: "2026-12-09T00:00:00Z",
          createdBy: "test",
          publishedAt: null,
          publishedBy: null,
        },
        publishedRevision: null,
        createdAt: "2026-12-09T00:00:00Z",
        updatedAt: "2026-12-09T00:00:00Z",
      },
    ],
  }),
  useEventTypes: () => ({
    isPending: false,
    isError: false,
    error: null,
    data: [
      {
        code: LONG_TEMPLATE_CODE,
        displayName: "Document Control approval requested",
        moduleCode: "documentControl",
        description: "Secondary approval required",
        active: true,
        variables: ["document.number", "review.url"],
      },
    ],
  }),
  useNotificationsMutation: () => ({
    isPending: false,
    mutate: vi.fn(),
  }),
}));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root | null = null;

beforeEach(() => {
  container = document.createElement("div");
  document.body.append(container);
});

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  container.remove();
});

function renderPage(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(container);
  act(() => {
    root!.render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  });
}

describe("Email Management UI", () => {
  it("renders overview provider status and warnings", () => {
    renderPage(<OverviewPage title="Overview" description="Status" />);
    expect(container.textContent).toContain("Overview");
    expect(container.textContent).toContain("resend");
    expect(container.textContent).toContain("Email delivery is disabled.");
    expect(container.textContent).toContain("No deliveries yet");
  });

  it("shows env-controlled settings without a secret API key field", () => {
    renderPage(<SettingsPage title="Settings" description="Config" />);
    expect(container.textContent).toContain("Environment configuration");
    expect(container.textContent).toContain("noreply@example.com");
    expect(container.querySelector('input[type="password"]')).toBeNull();
    expect(container.textContent).toContain("Pause all shared email delivery");
  });

  it("keeps long template identifiers inside the sidebar list items", () => {
    renderPage(<TemplatesPage title="Templates" description="Email templates" />);
    expect(container.textContent).toContain("Document Control approval requested");
    expect(container.textContent).toContain(LONG_TEMPLATE_CODE);

    const selected = container.querySelector('button[aria-current="true"]');
    expect(selected).not.toBeNull();
    expect(selected?.getAttribute("title")).toBe(LONG_TEMPLATE_CODE);
    expect(selected?.className).toContain("min-w-0");

    const identifier = Array.from(selected?.querySelectorAll("span") ?? []).find((el) =>
      el.textContent?.includes(LONG_TEMPLATE_CODE),
    );
    expect(identifier?.className).toMatch(/truncate/);
    expect(identifier?.className).toMatch(/min-w-0/);
    expect(selected?.className).toMatch(/overflow-hidden/);
    expect(selected?.getAttribute("aria-label")).toContain(LONG_TEMPLATE_CODE);

    const layout = container.querySelector(".grid");
    expect(layout?.className).toContain("min-w-0");
    expect(layout?.className).toMatch(/minmax\(0,1fr\)/);
  });
});
