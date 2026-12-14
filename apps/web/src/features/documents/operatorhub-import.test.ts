import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  createOperatorHubImportApproval,
  executeOperatorHubImport,
  getOperatorHubImportRun,
  listOperatorHubImportRuns,
  previewOperatorHubImport,
} from "./api";

describe("OperatorHub import UI wiring (DOCCTRL-090C)", () => {
  it("exposes OperatorHub connector API helpers", () => {
    expect(typeof previewOperatorHubImport).toBe("function");
    expect(typeof createOperatorHubImportApproval).toBe("function");
    expect(typeof executeOperatorHubImport).toBe("function");
    expect(typeof listOperatorHubImportRuns).toBe("function");
    expect(typeof getOperatorHubImportRun).toBe("function");
  });

  it("adds Import from OperatorHub beside Excel on the import page", () => {
    const page = readFileSync(join(__dirname, "import-page.tsx"), "utf8");
    expect(page).toContain('ImportSourceMode = "excel" | "operatorhub"');
    expect(page).toContain("Import from OperatorHub");
    expect(page).toContain("OperatorHubImportPanel");
    expect(page).toContain("Excel workbook");
  });

  it("requires approval then separate destination confirmation before execute", () => {
    const panel = readFileSync(join(__dirname, "operatorhub-import-panel.tsx"), "utf8");
    expect(panel).toContain("Approve import plan");
    expect(panel).toContain("Type destination database name to enable execution");
    expect(panel).toContain("confirm: true");
    expect(panel).toContain("destinationDatabase");
    expect(panel).toContain("Verified database identity");
    expect(panel).toContain("window.confirm(");
    expect(panel).toContain("executeConfirmText.trim() !== preview.destinationDatabase");
    expect(panel).not.toContain(
      "Live operations_platform is refused. Point DATABASE_URL at operations_platform_dev.",
    );
    expect(panel).toContain(
      "Production Import: You are importing SOP records into the live Operations Platform",
    );
    expect(panel).toContain(
      "Development Import: Records will be imported into operations_platform_dev.",
    );
    // Execute may target production when the backend returns that destination;
    // do not hard-disable solely because destinationDatabase is operations_platform.
    expect(panel).toContain(
      "executeConfirmText.trim() !== preview.destinationDatabase\n                }",
    );
    expect(panel).not.toContain(
      'executeConfirmText.trim() !== preview.destinationDatabase ||\n                  preview.destinationDatabase === "operations_platform"',
    );
  });

  it("keeps Excel workbook endpoints unchanged", () => {
    const api = readFileSync(join(__dirname, "api.ts"), "utf8");
    expect(api).toContain('"/api/v1/documents/imports/preview"');
    expect(api).toContain('"/api/v1/documents/imports/approvals"');
    expect(api).toContain('"/api/v1/documents/imports/operatorhub/preview"');
    expect(api).toContain('"/api/v1/documents/imports/operatorhub/approvals"');
  });
});
