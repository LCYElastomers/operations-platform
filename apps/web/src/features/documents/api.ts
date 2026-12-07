import { apiGet, apiSend } from "@/lib/api-client";

export type Department = {
  id: number;
  code: string;
  name: string;
  description: string | null;
  active: boolean;
  displayOrder: number;
};

export type DocumentType = {
  code: string;
  name: string;
  isDefault: boolean;
};

export type SetupStatus = {
  schemaReady: boolean;
  departmentCount: number;
  activeDepartmentCount: number;
  documentRegisterReady: boolean;
  reviewsReady: boolean;
  reportsReady: boolean;
  defaultDocumentType: string;
};

export type DepartmentActiveFilter = "all" | "active" | "inactive";

export type DepartmentCreateInput = {
  name: string;
  code: string;
  description?: string | null;
  displayOrder?: number;
};

export type DepartmentUpdateInput = {
  name: string;
  description?: string | null;
  displayOrder: number;
};

export function fetchSetup(): Promise<SetupStatus> {
  return apiGet<SetupStatus>("/api/v1/documents/setup");
}

export function fetchDepartmentReference(): Promise<{ departments: Department[] }> {
  return apiGet<{ departments: Department[] }>("/api/v1/documents/departments/reference");
}

export function fetchDepartments(options?: {
  includeInactive?: boolean;
  active?: DepartmentActiveFilter;
  q?: string;
}): Promise<{ departments: Department[] }> {
  const params = new URLSearchParams();
  if (options?.includeInactive) params.set("include_inactive", "true");
  if (options?.active) params.set("active", options.active);
  if (options?.q?.trim()) params.set("q", options.q.trim());
  const query = params.toString();
  return apiGet<{ departments: Department[] }>(
    `/api/v1/documents/departments${query ? `?${query}` : ""}`,
  );
}

export function createDepartment(body: DepartmentCreateInput): Promise<Department> {
  return apiSend<Department>("POST", "/api/v1/documents/departments", {
    name: body.name,
    code: body.code,
    description: body.description ?? null,
    displayOrder: body.displayOrder ?? 0,
  });
}

export function updateDepartment(id: number, body: DepartmentUpdateInput): Promise<Department> {
  return apiSend<Department>("PATCH", `/api/v1/documents/departments/${id}`, {
    name: body.name,
    description: body.description ?? null,
    displayOrder: body.displayOrder,
  });
}

export function deactivateDepartment(id: number): Promise<Department> {
  return apiSend<Department>("POST", `/api/v1/documents/departments/${id}/deactivate`);
}

export function reactivateDepartment(id: number): Promise<Department> {
  return apiSend<Department>("POST", `/api/v1/documents/departments/${id}/reactivate`);
}

export function fetchDocumentTypes(): Promise<{
  documentTypes: DocumentType[];
  defaultCode: string;
}> {
  return apiGet<{ documentTypes: DocumentType[]; defaultCode: string }>(
    "/api/v1/documents/document-types",
  );
}
