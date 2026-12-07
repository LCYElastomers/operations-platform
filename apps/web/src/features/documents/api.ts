import { apiGet } from "@/lib/api-client";

export type Department = {
  id: number;
  code: string;
  name: string;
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

export function fetchSetup(): Promise<SetupStatus> {
  return apiGet<SetupStatus>("/api/v1/documents/setup");
}

export function fetchDepartments(includeInactive = false): Promise<{ departments: Department[] }> {
  const query = includeInactive ? "?include_inactive=true" : "";
  return apiGet<{ departments: Department[] }>(`/api/v1/documents/departments${query}`);
}

export function fetchDocumentTypes(): Promise<{
  documentTypes: DocumentType[];
  defaultCode: string;
}> {
  return apiGet<{ documentTypes: DocumentType[]; defaultCode: string }>(
    "/api/v1/documents/document-types",
  );
}
