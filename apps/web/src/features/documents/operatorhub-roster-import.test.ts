import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  createOperatorHubRosterImportApproval,
  executeOperatorHubRosterImport,
  getOperatorHubRosterImportRun,
  listOperatorHubRosterImportRuns,
  previewOperatorHubRosterImport,
} from "./api";

describe("OperatorHub roster import UI wiring (DOCCTRL-090C)", () => {
  it("exposes OperatorHub roster connector API helpers", () => {
    expect(typeof previewOperatorHubRosterImport).toBe("function");
    expect(typeof createOperatorHubRosterImportApproval).toBe("function");
    expect(typeof executeOperatorHubRosterImport).toBe("function");
    expect(typeof listOperatorHubRosterImportRuns).toBe("function");
    expect(typeof getOperatorHubRosterImportRun).toBe("function");
  });

  it("embeds the roster refresh panel on the employee roster page", () => {
    const page = readFileSync(join(__dirname, "employee-roster-page.tsx"), "utf8");
    expect(page).toContain("OperatorHubRosterImportPanel");
    expect(page).toContain('from "./operatorhub-roster-import-panel"');
  });

  it("requires extract, approval, and typed IMPORT confirmation before execute", () => {
    const panel = readFileSync(join(__dirname, "operatorhub-roster-import-panel.tsx"), "utf8");
    expect(panel).toContain("Extract & preview");
    expect(panel).toContain("Approve selected");
    expect(panel).toContain("Type IMPORT to confirm");
    expect(panel).toContain("confirm: true");
    expect(panel).toContain("destinationDatabase");
    expect(panel).toContain("proposedGroupCode");
    expect(panel).toContain("preserve_manual");
    expect(panel).toContain("confirmGroupChange");
    expect(panel).toContain("previewOperatorHubRosterImport");
    expect(panel).toContain("executeOperatorHubRosterImport");
  });

  it("points roster API helpers at operatorhub-roster endpoints", () => {
    const api = readFileSync(join(__dirname, "api.ts"), "utf8");
    expect(api).toContain("/api/v1/documents/imports/operatorhub-roster/preview");
    expect(api).toContain("/api/v1/documents/imports/operatorhub-roster/approvals");
    expect(api).toContain("/api/v1/documents/imports/operatorhub-roster/runs");
  });
});
