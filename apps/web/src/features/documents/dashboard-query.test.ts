import { describe, expect, it } from "vitest";

import { fetchComplianceDashboard, type ComplianceDashboardQuery } from "./api";

describe("fetchComplianceDashboard query serialization", () => {
  it("omits empty multi-cleared dimensions and keeps departmentScope", async () => {
    const calls: string[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      calls.push(String(input));
      return new Response(
        JSON.stringify({
          asOf: "2026-12-14",
          dueSoonDays: 30,
          kpis: {
            totalActive: 0,
            current: 0,
            dueSoon: 0,
            overdue: 0,
            unscheduled: 0,
            awaitingApproval: 0,
            awaitingAssignment: 0,
          },
          compliance: [],
          upcomingByMonth: [],
          byDepartment: [],
          completionTrend: [],
          items: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const query: ComplianceDashboardQuery = {
        departmentScope: "departments",
        departmentId: "",
        classificationId: "",
        documentType: "",
        reviewStatus: "all",
        q: "pipe",
      };
      await fetchComplianceDashboard(query);
      expect(calls).toHaveLength(1);
      const url = calls[0];
      expect(url).toContain("departmentScope=departments");
      expect(url).toContain("q=pipe");
      expect(url).not.toContain("departmentId=");
      expect(url).not.toContain("classificationId=");
      expect(url).not.toContain("documentType=");
      expect(url).not.toContain("reviewStatus=");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("sends single selected dimension values", async () => {
    const calls: string[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      calls.push(String(input));
      return new Response(
        JSON.stringify({
          asOf: "2026-12-14",
          dueSoonDays: 30,
          kpis: {
            totalActive: 1,
            current: 1,
            dueSoon: 0,
            overdue: 0,
            unscheduled: 0,
            awaitingApproval: 0,
          },
          compliance: [],
          upcomingByMonth: [],
          byDepartment: [],
          completionTrend: [],
          items: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      await fetchComplianceDashboard({
        departmentScope: "production",
        departmentId: "3",
        documentType: "sop",
        reviewStatus: "overdue",
      });
      const url = calls[0];
      expect(url).toContain("departmentScope=production");
      expect(url).toContain("departmentId=3");
      expect(url).toContain("documentType=sop");
      expect(url).toContain("reviewStatus=overdue");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
