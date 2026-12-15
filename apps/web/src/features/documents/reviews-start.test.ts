import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { createDocumentReview } from "./api";

describe("Review Tracker start-new-review wiring", () => {
  it("exposes createDocumentReview with optional group and employee ids", () => {
    expect(typeof createDocumentReview).toBe("function");
    const api = readFileSync(join(__dirname, "api.ts"), "utf8");
    expect(api).toContain("groupIds?: number[]");
    expect(api).toContain("employeeIds?: number[]");
    expect(api).toContain("additionalNotes?: string | null");
  });

  it("provides a prominent Start New Review action and Production guided wizard", () => {
    const page = readFileSync(join(__dirname, "reviews-page.tsx"), "utf8");
    expect(page).toContain("Start New Review");
    expect(page).toContain("ProductionReviewStartDialog");
    expect(page).toContain("Manage Review");
    expect(page).toContain("EMPLOYEE_REVIEW_WINDOW_DAYS");
    expect(page).toContain("groupIds");
    expect(page).toContain("employeeIds");
    expect(page).toContain("router.push(");
    expect(page).toContain("packet=1");
  });

  it("defines a three-step Production start wizard", () => {
    const wizard = readFileSync(join(__dirname, "production-review-start-dialog.tsx"), "utf8");
    expect(wizard).toContain("Review Setup");
    expect(wizard).toContain("Select Reviewers");
    expect(wizard).toContain("Confirm Review");
    expect(wizard).toContain("SharePoint Link Missing");
    expect(wizard).toContain("Confirm Review Assignments");
    expect(wizard).toContain("Employee due date");
  });

  it("deep-links overview Start New Review into workspace create flows", () => {
    const overview = readFileSync(join(__dirname, "overview-page.tsx"), "utf8");
    expect(overview).toContain("production/planning?start=1");
    expect(overview).toContain("departments/reviews?start=1");
    expect(overview).toContain("Start New Review");
  });
});
