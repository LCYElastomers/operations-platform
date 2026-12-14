import type { DepartmentScope } from "./api";

/** Matches API PRODUCTION_DEPARTMENT_CODE. */
export const PRODUCTION_DEPARTMENT_CODE = "PROD";

export type DocumentsWorkspace = "production" | "departments" | "all";

export function workspaceToDepartmentScope(workspace: DocumentsWorkspace): DepartmentScope {
  if (workspace === "production") return "production";
  if (workspace === "departments") return "departments";
  return "all";
}

/** User-facing workspace title (full name for QMS). */
export function workspaceTitle(workspace: Exclude<DocumentsWorkspace, "all">): string {
  if (workspace === "production") return "Production SOP Management";
  return "Quality Management System";
}

export function workspacePaths(workspace: DocumentsWorkspace) {
  if (workspace === "production") {
    return {
      overview: "/documents/production/overview",
      register: "/documents/production",
      planning: "/documents/production/planning",
      assignments: "/documents/production/reviews",
      history: "/documents/production/history",
    };
  }
  if (workspace === "departments") {
    return {
      overview: "/documents/departments/overview",
      register: "/documents/departments/register",
      planning: "/documents/departments/reviews",
      assignments: "/documents/departments/reviews",
      history: "/documents/departments/history",
    };
  }
  return {
    overview: "/documents",
    register: "/documents/register",
    planning: "/documents/reviews",
    assignments: "/documents/reviews",
    history: "/documents/reviews",
  };
}
