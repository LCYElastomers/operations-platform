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

export type ReviewCompliance = "current" | "due_soon" | "overdue" | "unscheduled";
export type DocumentStatus = "draft" | "active" | "inactive" | "archived";

export type ControlledDocument = {
  id: number;
  documentNumber: string;
  title: string;
  documentType: string;
  documentTypeLabel: string;
  departmentId: number;
  departmentCode: string;
  departmentName: string;
  revision: string;
  reviewFrequencyDays: number;
  dueNext: string | null;
  lastCompletedOn: string | null;
  documentOwner: string;
  sharepointUrl: string | null;
  status: DocumentStatus | string;
  statusLabel: string;
  source: string;
  sourceId: string | null;
  version: number;
  reviewCompliance: ReviewCompliance | string;
  reviewComplianceLabel: string;
  archivedAt: string | null;
  archiveReason: string | null;
  createdAt: string;
  updatedAt: string;
};

export type ControlledDocumentCreateInput = {
  documentNumber: string;
  title: string;
  departmentId: number;
  documentType: string;
  revision: string;
  reviewFrequencyDays: number;
  dueNext?: string | null;
  lastCompletedOn?: string | null;
  documentOwner: string;
  sharepointUrl?: string | null;
  status?: string;
};

export type ControlledDocumentUpdateInput = ControlledDocumentCreateInput & {
  version: number;
  scheduleChangeReason?: string | null;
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

export function fetchControlledDocuments(options?: {
  q?: string;
  departmentId?: number;
  documentType?: string;
  reviewStatus?: ReviewCompliance | "all";
  status?: DocumentStatus | "all";
}): Promise<{ documents: ControlledDocument[] }> {
  const params = new URLSearchParams();
  if (options?.q?.trim()) params.set("q", options.q.trim());
  if (options?.departmentId) params.set("department_id", String(options.departmentId));
  if (options?.documentType) params.set("document_type", options.documentType);
  if (options?.reviewStatus && options.reviewStatus !== "all") {
    params.set("review_status", options.reviewStatus);
  }
  if (options?.status) params.set("status", options.status);
  const query = params.toString();
  return apiGet<{ documents: ControlledDocument[] }>(
    `/api/v1/documents/controlled-documents${query ? `?${query}` : ""}`,
  );
}

export function createControlledDocument(
  body: ControlledDocumentCreateInput,
): Promise<ControlledDocument> {
  return apiSend<ControlledDocument>("POST", "/api/v1/documents/controlled-documents", {
    documentNumber: body.documentNumber,
    title: body.title,
    departmentId: body.departmentId,
    documentType: body.documentType,
    revision: body.revision,
    reviewFrequencyDays: body.reviewFrequencyDays,
    dueNext: body.dueNext ?? null,
    lastCompletedOn: body.lastCompletedOn ?? null,
    documentOwner: body.documentOwner,
    sharepointUrl: body.sharepointUrl ?? null,
    status: body.status ?? "active",
  });
}

export function updateControlledDocument(
  id: number,
  body: ControlledDocumentUpdateInput,
): Promise<ControlledDocument> {
  return apiSend<ControlledDocument>("PATCH", `/api/v1/documents/controlled-documents/${id}`, {
    version: body.version,
    documentNumber: body.documentNumber,
    title: body.title,
    departmentId: body.departmentId,
    documentType: body.documentType,
    revision: body.revision,
    reviewFrequencyDays: body.reviewFrequencyDays,
    dueNext: body.dueNext ?? null,
    lastCompletedOn: body.lastCompletedOn ?? null,
    documentOwner: body.documentOwner,
    sharepointUrl: body.sharepointUrl ?? null,
    status: body.status ?? "active",
    scheduleChangeReason: body.scheduleChangeReason ?? null,
  });
}

export function archiveControlledDocument(
  id: number,
  body: { version: number; reason: string },
): Promise<ControlledDocument> {
  return apiSend<ControlledDocument>(
    "POST",
    `/api/v1/documents/controlled-documents/${id}/archive`,
    body,
  );
}

export function restoreControlledDocument(
  id: number,
  body: { version: number },
): Promise<ControlledDocument> {
  return apiSend<ControlledDocument>(
    "POST",
    `/api/v1/documents/controlled-documents/${id}/restore`,
    body,
  );
}
