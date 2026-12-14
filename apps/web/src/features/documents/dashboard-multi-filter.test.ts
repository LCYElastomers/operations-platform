import { describe, expect, it } from "vitest";

import type { DashboardDocumentItem } from "./api";
import {
  aggregateDashboardItems,
  applyDashboardMultiFilters,
} from "./overview-page";

const items: DashboardDocumentItem[] = [
  {
    documentId: 1,
    documentNumber: "Q-1",
    title: "Qual overdue",
    documentType: "sop",
    departmentId: 10,
    departmentCode: "QUAL",
    departmentName: "Quality",
    classificationId: 100,
    reviewFrequencyDays: 365,
    dueNext: "2026-01-01",
    lastCompletedOn: null,
    reviewCompliance: "overdue",
    reviewComplianceLabel: "Overdue",
    daysUntilDue: -10,
    daysOverdue: 10,
    sharepointUrl: null,
    openReviewId: null,
    openReviewStatus: null,
    openReviewStatusLabel: null,
    assignedReviewerUserId: null,
    assignedReviewerName: null,
    reviewDueDate: null,
  },
  {
    documentId: 2,
    documentNumber: "S-1",
    title: "Safety current",
    documentType: "procedure",
    departmentId: 20,
    departmentCode: "SAFE",
    departmentName: "Safety",
    classificationId: 200,
    reviewFrequencyDays: 365,
    dueNext: "2026-06-01",
    lastCompletedOn: null,
    reviewCompliance: "current",
    reviewComplianceLabel: "Current",
    daysUntilDue: 120,
    daysOverdue: null,
    sharepointUrl: null,
    openReviewId: 9,
    openReviewStatus: "pending_approval",
    openReviewStatusLabel: "Pending Approval",
    assignedReviewerUserId: "u1",
    assignedReviewerName: "Ada",
    reviewDueDate: "2026-06-01",
  },
  {
    documentId: 3,
    documentNumber: "P-1",
    title: "Prod due soon",
    documentType: "sop",
    departmentId: 30,
    departmentCode: "PROD",
    departmentName: "Production",
    classificationId: 100,
    reviewFrequencyDays: 365,
    dueNext: "2026-03-01",
    lastCompletedOn: null,
    reviewCompliance: "due_soon",
    reviewComplianceLabel: "Due Soon",
    daysUntilDue: 20,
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

describe("applyDashboardMultiFilters", () => {
  it("selects one department only", () => {
    const filtered = applyDashboardMultiFilters(items, {
      departments: ["10"],
      classifications: [],
      types: [],
      statuses: [],
    });
    expect(filtered.map((row) => row.documentNumber)).toEqual(["Q-1"]);
  });

  it("selects two departments without expanding to all", () => {
    const filtered = applyDashboardMultiFilters(items, {
      departments: ["10", "20"],
      classifications: [],
      types: [],
      statuses: [],
    });
    expect(filtered.map((row) => row.documentNumber)).toEqual(["Q-1", "S-1"]);
  });

  it("combines department and classification filters", () => {
    const filtered = applyDashboardMultiFilters(items, {
      departments: ["10", "30"],
      classifications: ["100"],
      types: [],
      statuses: [],
    });
    expect(filtered.map((row) => row.documentNumber)).toEqual(["Q-1", "P-1"]);
  });

  it("respects Production vs QMS workspace item sets already scoped by caller", () => {
    const qmsOnly = items.filter((row) => row.departmentCode !== "PROD");
    const filtered = applyDashboardMultiFilters(qmsOnly, {
      departments: ["10", "30"],
      classifications: [],
      types: [],
      statuses: [],
    });
    expect(filtered.map((row) => row.documentNumber)).toEqual(["Q-1"]);
  });
});

describe("aggregateDashboardItems", () => {
  it("rebuilds KPIs for exactly the filtered rows", () => {
    const filtered = applyDashboardMultiFilters(items, {
      departments: ["10", "20"],
      classifications: [],
      types: [],
      statuses: [],
    });
    const dashboard = aggregateDashboardItems(filtered, {
      asOf: "2026-12-14",
      dueSoonDays: 30,
      completionTrend: [],
    });
    expect(dashboard.kpis.totalActive).toBe(2);
    expect(dashboard.kpis.overdue).toBe(1);
    expect(dashboard.kpis.current).toBe(1);
    expect(dashboard.kpis.awaitingApproval).toBe(1);
    expect(dashboard.kpis.awaitingAssignment).toBe(1);
    expect(dashboard.items).toHaveLength(2);
  });
});
