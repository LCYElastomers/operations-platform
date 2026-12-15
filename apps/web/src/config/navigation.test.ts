import { describe, expect, it } from "vitest";

import { findNavTrail } from "@/lib/navigation";

import { getNavItem, moduleItems, navigation } from "./navigation";

const requiredRoutes = [
  "/",
  "/quality",
  "/quality/raw-materials/moisture",
  "/mechanical-integrity",
  "/safety",
  "/safety/incidents/data-entry",
  "/safety/incidents/dashboard",
  "/safety/observations",
  "/safety/observations/dashboard",
  "/safety/performance/data-entry",
  "/safety/performance/dashboard",
  "/safety/trir",
  "/safety/psm",
  "/safety/psm/pha",
  "/safety/psm/actions",
  "/safety/psm/audits",
  "/safety/psm/reports",
  "/safety/psm/settings",
  "/documents",
  "/documents/production/overview",
  "/documents/production",
  "/documents/production/planning",
  "/documents/production/reviews",
  "/documents/production/history",
  "/documents/departments/overview",
  "/documents/departments/register",
  "/documents/departments/reviews",
  "/documents/departments/history",
  "/documents/reports",
  "/documents/departments",
  "/environmental",
  "/procurement",
  "/sales",
  "/system/data-sources",
  "/system/sync",
  "/system/audit",
  "/admin/email",
  "/admin/email/templates",
  "/admin/email/workflows",
  "/admin/email/deliveries",
  "/admin/email/test",
  "/admin/email/settings",
];

describe("navigation config", () => {
  it.each(requiredRoutes)("registers %s", (route) => {
    expect(getNavItem(route).href).toBe(route);
  });

  it("nests Moisture Analysis under Quality > Raw Materials", () => {
    const trail = findNavTrail(navigation, "/quality/raw-materials/moisture");
    expect(trail.map((item) => item.label)).toEqual([
      "Quality",
      "Raw Materials",
      "Moisture Analysis",
    ]);
  });

  it.each([
    ["/safety/incidents/data-entry", "Data Entry"],
    ["/safety/incidents/dashboard", "Dashboard"],
  ])("nests %s under Safety > Incident & Near Miss", (route, label) => {
    const trail = findNavTrail(navigation, route);
    expect(trail.map((item) => item.label)).toEqual(["Safety", "Incident & Near Miss", label]);
  });

  it("lists exactly Data Entry and Dashboard under Incident & Near Miss", () => {
    const safety = moduleItems.find((item) => item.id === "safety");
    const incidents = safety?.children?.find((item) => item.id === "safety-incidents");
    expect(incidents?.children?.map((item) => [item.label, item.href])).toEqual([
      ["Data Entry", "/safety/incidents/data-entry"],
      ["Dashboard", "/safety/incidents/dashboard"],
    ]);
  });

  it("has no Incident Analytics entry", () => {
    const hrefs: (string | undefined)[] = [];
    const collect = (items: typeof moduleItems) =>
      items.forEach((item) => {
        hrefs.push(item.href);
        if (item.children) collect(item.children);
      });
    navigation.forEach((section) => collect(section.items));
    expect(hrefs).not.toContain("/safety/incidents/analytics");
    expect(() => getNavItem("/safety/incidents/analytics")).toThrow();
  });

  it.each([
    ["/safety/observations", "Observations"],
    ["/safety/observations/dashboard", "Dashboard"],
  ])("nests %s under Safety > Safety Observations", (route, label) => {
    const trail = findNavTrail(navigation, route);
    expect(trail.map((item) => item.label)).toEqual(["Safety", "Safety Observations", label]);
  });

  it("has no Supervisor Safety Contact entry", () => {
    const labels: string[] = [];
    const hrefs: (string | undefined)[] = [];
    const collect = (items: typeof moduleItems) =>
      items.forEach((item) => {
        labels.push(item.label, item.description ?? "");
        hrefs.push(item.href);
        if (item.children) collect(item.children);
      });
    navigation.forEach((section) => collect(section.items));
    expect(labels.join(" ")).not.toMatch(/supervisor safety contact/i);
    expect(hrefs.filter((href) => href?.startsWith("/safety/contacts"))).toEqual([]);
  });

  it("nests TRIR Experience under Safety", () => {
    const trail = findNavTrail(navigation, "/safety/trir");
    expect(trail.map((item) => item.label)).toEqual(["Safety", "TRIR Experience", "Experience"]);
  });

  it.each([
    ["/safety/performance/data-entry", "Data Entry"],
    ["/safety/performance/dashboard", "Dashboard"],
  ])("nests %s under Safety > Safety Performance", (route, label) => {
    const trail = findNavTrail(navigation, route);
    expect(trail.map((item) => item.label)).toEqual(["Safety", "Safety Performance", label]);
  });

  it("lists the Safety areas in order", () => {
    const safety = moduleItems.find((item) => item.id === "safety");
    expect(safety?.children?.map((item) => item.label)).toEqual([
      "Overview",
      "Incident & Near Miss",
      "Safety Observations",
      "Safety Performance",
      "TRIR Experience",
      "Process Safety Management",
    ]);
  });

  it.each([
    ["/safety/psm", "Command Center"],
    ["/safety/psm/pha", "PHA Management"],
    ["/safety/psm/actions", "Action Items"],
    ["/safety/psm/audits", "PSM Audits"],
    ["/safety/psm/reports", "Reports"],
  ])("nests %s under Safety > Process Safety Management", (route, label) => {
    const trail = findNavTrail(navigation, route);
    expect(trail.map((item) => item.label)).toEqual(["Safety", "Process Safety Management", label]);
  });

  it("keeps PSM record pages within their section", () => {
    expect(findNavTrail(navigation, "/safety/psm/pha/recommendations/12").at(-1)?.id).toBe("safety-psm-pha");
    expect(findNavTrail(navigation, "/safety/psm/actions/3").at(-1)?.id).toBe("safety-psm-actions");
    expect(findNavTrail(navigation, "/safety/psm/actions").at(-1)?.id).toBe("safety-psm-actions");
  });

  it("restricts PSM pages to PSM permissions", () => {
    const safety = moduleItems.find((item) => item.id === "safety");
    const psm = safety?.children?.find((item) => item.id === "safety-psm");
    for (const child of psm?.children ?? []) expect(child.requires?.all).toContain("psm.view");
    expect(psm?.children?.find((c) => c.id === "safety-psm-reports")?.requires?.all).toContain("psm.export");
    expect(psm?.children?.find((c) => c.id === "safety-psm-settings")?.requires?.any).toEqual(["psm.admin", "psm.import"]);
  });

  it("marks only the Observations page active on its dashboard", () => {
    expect(findNavTrail(navigation, "/safety/observations/dashboard").at(-1)?.id).toBe(
      "safety-observations-dashboard",
    );
    expect(findNavTrail(navigation, "/safety/observations").at(-1)?.id).toBe(
      "safety-observations-entry",
    );
  });

  it("does not mark Safety Overview active on Safety function pages", () => {
    const trail = findNavTrail(navigation, "/safety");
    expect(trail.map((item) => item.id)).toEqual(["safety", "safety-overview"]);
    expect(findNavTrail(navigation, "/safety/incidents/dashboard").at(-1)?.id).toBe(
      "safety-incidents-dashboard",
    );
  });

  it("keeps Safety a top-level module alongside Quality", () => {
    expect(moduleItems.map((item) => item.id)).toContain("safety");
  });

  it("keeps Document Control as a top-level module with foundation routes", () => {
    const ids = moduleItems.map((item) => item.id);
    expect(ids).toContain("document-control");
    const documents = moduleItems.find((item) => item.id === "document-control");
    expect(
      documents?.children
        ?.filter((child) => child.href)
        .map((child) => [child.label, child.href]),
    ).toEqual([
      ["Overview", "/documents"],
      ["Reports", "/documents/reports"],
    ]);
    const production = documents?.children?.find(
      (child) => child.id === "document-control-production",
    );
    expect(production?.children?.map((child) => [child.label, child.href])).toEqual([
      ["Overview", "/documents/production/overview"],
      ["SOP Register", "/documents/production"],
      ["Review Planning", "/documents/production/planning"],
      ["Review Assignments", "/documents/production/reviews"],
      ["Review History", "/documents/production/history"],
    ]);
    const deptDocs = documents?.children?.find(
      (child) => child.id === "document-control-department-docs",
    );
    expect(deptDocs?.label).toBe("Quality Management System");
    expect(deptDocs?.children?.map((child) => [child.label, child.href])).toEqual([
      ["Overview", "/documents/departments/overview"],
      ["Document Register", "/documents/departments/register"],
      ["Document Reviews", "/documents/departments/reviews"],
      ["Review History", "/documents/departments/history"],
    ]);
    const admin = documents?.children?.find((child) => child.id === "document-control-administration");
    expect(admin?.children?.map((child) => [child.label, child.href, child.requires?.all])).toEqual([
      ["Departments", "/documents/departments", ["documentControl.admin"]],
      ["Classifications", "/documents/classifications", ["documentControl.admin"]],
      ["Review Packet Templates", "/documents/admin/review-packets", ["documentControl.admin"]],
      ["Review Groups", "/documents/review-groups", ["documentControl.manageGroups"]],
      ["Employee Roster", "/documents/employee-roster", ["documentControl.manageRoster"]],
      ["Import Review", "/documents/import", ["documentControl.import"]],
    ]);
    expect(
      documents?.children?.find((child) => child.id === "document-control-reports")?.requires?.all,
    ).toContain("documentControl.export");
  });

  it("keeps Quality and Mechanical Integrity as top-level modules", () => {
    const ids = moduleItems.map((item) => item.id);
    expect(ids).toContain("quality");
    expect(ids).toContain("mechanical-integrity");
  });

  it("nests Email Management under Administration", () => {
    const trail = findNavTrail(navigation, "/admin/email/templates");
    expect(trail.map((item) => item.label)).toEqual(["Email Management", "Templates"]);
  });

  it("uses unique ids", () => {
    const ids: string[] = [];
    const collect = (items: typeof moduleItems) =>
      items.forEach((item) => {
        ids.push(item.id);
        if (item.children) collect(item.children);
      });
    navigation.forEach((section) => collect(section.items));
    expect(new Set(ids).size).toBe(ids.length);
  });
});
