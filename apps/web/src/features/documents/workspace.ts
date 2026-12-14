import type { DepartmentScope } from "./api";

/** Matches API PRODUCTION_DEPARTMENT_CODE. */
export const PRODUCTION_DEPARTMENT_CODE = "PROD";

export type DocumentsWorkspace = "production" | "departments" | "all";

export function workspaceToDepartmentScope(workspace: DocumentsWorkspace): DepartmentScope {
  if (workspace === "production") return "production";
  if (workspace === "departments") return "departments";
  return "all";
}

export function workspacePaths(workspace: DocumentsWorkspace) {
  if (workspace === "production") {
    return {
      register: "/documents/production",
      planning: "/documents/production/planning",
      assignments: "/documents/production/reviews",
      history: "/documents/production/history",
    };
  }
  if (workspace === "departments") {
    return {
      register: "/documents/departments/register",
      planning: "/documents/departments/reviews",
      assignments: "/documents/departments/reviews",
      history: "/documents/departments/history",
    };
  }
  return {
    register: "/documents/register",
    planning: "/documents/reviews",
    assignments: "/documents/reviews",
    history: "/documents/reviews",
  };
}
