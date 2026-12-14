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
  });

  it("provides a prominent Start New Review action and creation form", () => {
    const page = readFileSync(join(__dirname, "reviews-page.tsx"), "utf8");
    expect(page).toContain("Start New Review");
    expect(page).toContain("Start Review");
    expect(page).toContain("Open Review");
    expect(page).toContain("Employee review due date");
    expect(page).toContain("EMPLOYEE_REVIEW_WINDOW_DAYS = 14");
    expect(page).toContain("groupIds");
    expect(page).toContain("employeeIds");
    expect(page).toContain("router.push(`/documents/reviews/${review.id}`)");
    expect(page).toContain("Final signer / assigned reviewer");
  });

  it("deep-links overview Start New Review into workspace create flows", () => {
    const overview = readFileSync(join(__dirname, "overview-page.tsx"), "utf8");
    expect(overview).toContain('"/documents/production/planning?start=1"');
    expect(overview).toContain('"/documents/departments/reviews?start=1"');
    expect(overview).toContain("Start New Review");
  });
});
