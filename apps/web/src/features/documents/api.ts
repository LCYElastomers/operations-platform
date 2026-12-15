import { ApiError, apiDownload, apiGet, apiSend, APP_HEADER } from "@/lib/api-client";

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
export type ClassificationActiveFilter = DepartmentActiveFilter;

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

export type ReviewFrequencyUnit = "days" | "months" | "years";

export type DocumentClassification = {
  id: number;
  code: string;
  name: string;
  description: string | null;
  active: boolean;
  displayOrder: number;
};

export type ClassificationCreateInput = {
  name: string;
  code: string;
  description?: string | null;
  displayOrder?: number;
};

export type ClassificationUpdateInput = {
  name: string;
  description?: string | null;
  displayOrder: number;
};

export type ControlledDocument = {
  id: number;
  documentNumber: string;
  title: string;
  documentType: string;
  documentTypeLabel: string;
  departmentId: number;
  departmentCode: string;
  departmentName: string;
  classificationId: number | null;
  classificationCode: string | null;
  classificationName: string | null;
  revision: string | null;
  revisionLabel: string;
  revisionEffectiveDate: string | null;
  reviewFrequencyDays: number | null;
  reviewFrequencyUnit: ReviewFrequencyUnit | string;
  reviewFrequencyLabel: string;
  dueNext: string | null;
  lastCompletedOn: string | null;
  documentOwner: string;
  sharepointUrl: string | null;
  notes: string | null;
  status: DocumentStatus | string;
  statusLabel: string;
  source: string;
  sourceId: string | null;
  metadataVerificationStatus: "verified" | "needs_verification" | string;
  metadataVerificationStatusLabel: string;
  metadataIssues: string[];
  metadataIssueLabels: string[];
  metadataVerifiedAt: string | null;
  metadataVerifiedBy: string | null;
  version: number;
  reviewCompliance: ReviewCompliance | string;
  reviewComplianceLabel: string;
  requiresSecondaryApproval: boolean;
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
  classificationId?: number | null;
  revision?: string | null;
  revisionEffectiveDate?: string | null;
  reviewFrequencyDays?: number | null;
  reviewFrequencyUnit?: ReviewFrequencyUnit;
  dueNext?: string | null;
  lastCompletedOn?: string | null;
  documentOwner: string;
  sharepointUrl?: string | null;
  notes?: string | null;
  status?: string;
  requiresSecondaryApproval?: boolean;
};

export type ControlledDocumentUpdateInput = ControlledDocumentCreateInput & {
  version: number;
  scheduleChangeReason?: string | null;
  confirmMetadataVerification?: boolean;
};

export function fetchSetup(): Promise<SetupStatus> {
  return apiGet<SetupStatus>("/api/v1/documents/setup");
}

export type DashboardKpis = {
  totalActive: number;
  current: number;
  dueSoon: number;
  overdue: number;
  unscheduled: number;
  awaitingApproval: number;
  awaitingAssignment?: number;
};

export type ComplianceSlice = {
  code: ReviewCompliance | string;
  label: string;
  count: number;
  percent: number;
};

export type MonthCount = {
  year: number;
  month: number;
  label: string;
  count: number;
};

export type DepartmentCompliance = {
  departmentId: number;
  code: string;
  name: string;
  current: number;
  dueSoon: number;
  overdue: number;
  unscheduled: number;
  total: number;
};

export type DashboardDocumentItem = {
  documentId: number;
  documentNumber: string;
  title: string;
  documentType: string;
  departmentId: number;
  departmentCode: string;
  departmentName: string;
  classificationId?: number | null;
  reviewFrequencyDays: number;
  dueNext: string | null;
  lastCompletedOn: string | null;
  reviewCompliance: ReviewCompliance | string;
  reviewComplianceLabel: string;
  daysUntilDue: number | null;
  daysOverdue: number | null;
  sharepointUrl: string | null;
  openReviewId: number | null;
  openReviewStatus: string | null;
  openReviewStatusLabel: string | null;
  assignedReviewerUserId: string | null;
  assignedReviewerName: string | null;
  reviewDueDate: string | null;
};

export type ComplianceDashboard = {
  asOf: string;
  dueSoonDays: number;
  kpis: DashboardKpis;
  compliance: ComplianceSlice[];
  upcomingByMonth: MonthCount[];
  byDepartment: DepartmentCompliance[];
  completionTrend: MonthCount[];
  items: DashboardDocumentItem[];
};

export type ComplianceDashboardQuery = {
  q?: string;
  departmentId?: string;
  /** Comma-separated department ids for QMS multiselect (client + optional server). */
  departmentIds?: string[];
  classificationId?: string;
  classificationIds?: string[];
  documentType?: string;
  documentTypes?: string[];
  reviewStatus?: ReviewCompliance | "all";
  reviewStatuses?: ReviewCompliance[];
  awaitingApproval?: boolean;
  awaitingAssignment?: boolean;
  assignedReviewerUserId?: string;
  dueMonth?: string;
  completedMonth?: string;
  departmentScope?: DepartmentScope;
};

export function fetchComplianceDashboard(
  query: ComplianceDashboardQuery = {},
  signal?: AbortSignal,
): Promise<ComplianceDashboard> {
  const params = new URLSearchParams();
  if (query.q?.trim()) params.set("q", query.q.trim());
  if (query.departmentId) params.set("departmentId", query.departmentId);
  if (query.classificationId) params.set("classificationId", query.classificationId);
  if (query.documentType) params.set("documentType", query.documentType);
  if (query.reviewStatus && query.reviewStatus !== "all") {
    params.set("reviewStatus", query.reviewStatus);
  }
  if (query.awaitingApproval) params.set("awaitingApproval", "true");
  if (query.awaitingAssignment) params.set("awaitingAssignment", "true");
  if (query.assignedReviewerUserId) {
    params.set("assignedReviewerUserId", query.assignedReviewerUserId);
  }
  if (query.dueMonth) params.set("dueMonth", query.dueMonth);
  if (query.completedMonth) params.set("completedMonth", query.completedMonth);
  if (query.departmentScope && query.departmentScope !== "all") {
    params.set("departmentScope", query.departmentScope);
  }
  const qs = params.toString();
  return apiGet<ComplianceDashboard>(
    `/api/v1/documents/dashboard${qs ? `?${qs}` : ""}`,
    { signal },
  );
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

export function fetchClassificationReference(): Promise<{
  classifications: DocumentClassification[];
}> {
  return apiGet<{ classifications: DocumentClassification[] }>(
    "/api/v1/documents/classifications/reference",
  );
}

export function fetchClassifications(options?: {
  includeInactive?: boolean;
  active?: ClassificationActiveFilter;
  q?: string;
}): Promise<{ classifications: DocumentClassification[] }> {
  const params = new URLSearchParams();
  if (options?.includeInactive) params.set("include_inactive", "true");
  if (options?.active) params.set("active", options.active);
  if (options?.q?.trim()) params.set("q", options.q.trim());
  const query = params.toString();
  return apiGet<{ classifications: DocumentClassification[] }>(
    `/api/v1/documents/classifications${query ? `?${query}` : ""}`,
  );
}

export function createClassification(
  body: ClassificationCreateInput,
): Promise<DocumentClassification> {
  return apiSend<DocumentClassification>("POST", "/api/v1/documents/classifications", {
    name: body.name,
    code: body.code,
    description: body.description ?? null,
    displayOrder: body.displayOrder ?? 0,
  });
}

export function updateClassification(
  id: number,
  body: ClassificationUpdateInput,
): Promise<DocumentClassification> {
  return apiSend<DocumentClassification>("PATCH", `/api/v1/documents/classifications/${id}`, {
    name: body.name,
    description: body.description ?? null,
    displayOrder: body.displayOrder,
  });
}

export function deactivateClassification(id: number): Promise<DocumentClassification> {
  return apiSend<DocumentClassification>(
    "POST",
    `/api/v1/documents/classifications/${id}/deactivate`,
  );
}

export function reactivateClassification(id: number): Promise<DocumentClassification> {
  return apiSend<DocumentClassification>(
    "POST",
    `/api/v1/documents/classifications/${id}/reactivate`,
  );
}

export type ReviewEmployeeSource = "OPERATORHUB" | "MUNDY_MOM" | "MANUAL";
export type ReviewShift = "A" | "B" | "C" | "D";
export type ReviewGroupFunction = "FINISHING" | "REACTION" | "SUPERVISOR";
export type RosterActiveFilter = DepartmentActiveFilter;

export type ReviewEmployee = {
  id: number;
  employeeId: string;
  employeeNumber: string | null;
  fullName: string;
  firstName: string | null;
  lastName: string | null;
  originalImportedName: string | null;
  nameOrigin: string | null;
  nameOriginLabel: string | null;
  nameParseStatus: string | null;
  nameParseStatusLabel: string | null;
  employmentOrganization: string | null;
  sourceSystem: ReviewEmployeeSource | string;
  sourceSystemLabel: string;
  externalSourceId: string | null;
  active: boolean;
  shift: ReviewShift | string | null;
  functionalArea: string | null;
  email: string | null;
  emailOrigin: string | null;
  emailOriginLabel: string | null;
  emailAvailable: boolean;
  emailVerified: boolean;
  emailVerificationLabel: string;
  notificationEligible: boolean;
  createdAt: string;
  updatedAt: string;
};

export type ReviewEmployeeCreateInput = {
  firstName: string;
  lastName: string;
  employeeNumber?: string | null;
  employmentOrganization?: string | null;
  sourceSystem: string;
  externalSourceId?: string | null;
  shift?: string | null;
  functionalArea?: string | null;
  email?: string | null;
};

export type ReviewEmployeeUpdateInput = {
  firstName: string;
  lastName: string;
  employeeNumber?: string | null;
  employmentOrganization?: string | null;
  externalSourceId?: string | null;
  shift?: string | null;
  functionalArea?: string | null;
  email?: string | null;
};

export type ReviewGroup = {
  id: number;
  code: string;
  name: string;
  shift: ReviewShift | string;
  shiftLabel: string;
  function: ReviewGroupFunction | string;
  functionLabel: string;
  active: boolean;
  description: string | null;
  displayOrder: number;
  memberCount: number | null;
  createdAt: string;
  updatedAt: string;
};

export type ReviewGroupMember = {
  id: number;
  groupId: number;
  employeeId: number;
  employeePublicId: string;
  employeeNumber: string | null;
  fullName: string;
  sourceSystem: string;
  employeeActive: boolean;
  active: boolean;
  joinedAt: string;
  leftAt: string | null;
};

export type ReviewGroupDetail = ReviewGroup & {
  members: ReviewGroupMember[];
};

export type ReviewGroupCreateInput = {
  code: string;
  name: string;
  shift: string;
  function: string;
  description?: string | null;
  displayOrder?: number;
};

export type ReviewGroupUpdateInput = {
  name: string;
  shift: string;
  function: string;
  description?: string | null;
  displayOrder: number;
};

export function fetchReviewEmployees(options?: {
  active?: RosterActiveFilter;
  q?: string;
  sourceSystem?: string;
  shift?: string;
  functionalArea?: string;
}): Promise<{ employees: ReviewEmployee[] }> {
  const params = new URLSearchParams();
  if (options?.active) params.set("active", options.active);
  if (options?.q?.trim()) params.set("q", options.q.trim());
  if (options?.sourceSystem) params.set("sourceSystem", options.sourceSystem);
  if (options?.shift) params.set("shift", options.shift);
  if (options?.functionalArea?.trim()) params.set("functionalArea", options.functionalArea.trim());
  const query = params.toString();
  return apiGet<{ employees: ReviewEmployee[] }>(
    `/api/v1/documents/review-employees${query ? `?${query}` : ""}`,
  );
}

export function fetchReviewEmployeeReference(): Promise<{ employees: ReviewEmployee[] }> {
  return apiGet<{ employees: ReviewEmployee[] }>("/api/v1/documents/review-employees/reference");
}

export function fetchReviewGroupReference(): Promise<{ groups: ReviewGroup[] }> {
  return apiGet<{ groups: ReviewGroup[] }>("/api/v1/documents/review-groups/reference");
}

export function createReviewEmployee(body: ReviewEmployeeCreateInput): Promise<ReviewEmployee> {
  return apiSend<ReviewEmployee>("POST", "/api/v1/documents/review-employees", {
    firstName: body.firstName,
    lastName: body.lastName,
    employeeNumber: body.employeeNumber ?? null,
    employmentOrganization: body.employmentOrganization ?? null,
    sourceSystem: body.sourceSystem,
    externalSourceId: body.externalSourceId ?? null,
    shift: body.shift ?? null,
    functionalArea: body.functionalArea ?? null,
    email: body.email ?? null,
  });
}

export function updateReviewEmployee(
  id: number,
  body: ReviewEmployeeUpdateInput,
): Promise<ReviewEmployee> {
  return apiSend<ReviewEmployee>("PATCH", `/api/v1/documents/review-employees/${id}`, {
    firstName: body.firstName,
    lastName: body.lastName,
    employeeNumber: body.employeeNumber ?? null,
    employmentOrganization: body.employmentOrganization ?? null,
    externalSourceId: body.externalSourceId ?? null,
    shift: body.shift ?? null,
    functionalArea: body.functionalArea ?? null,
    email: body.email ?? null,
  });
}

export function deactivateReviewEmployee(id: number): Promise<ReviewEmployee> {
  return apiSend<ReviewEmployee>("POST", `/api/v1/documents/review-employees/${id}/deactivate`);
}

export function reactivateReviewEmployee(id: number): Promise<ReviewEmployee> {
  return apiSend<ReviewEmployee>("POST", `/api/v1/documents/review-employees/${id}/reactivate`);
}

export type GenerateMissingEmailsPreviewRow = {
  employeeId: number;
  employeePublicId: string;
  employeeNumber: string | null;
  fullName: string;
  firstName: string | null;
  lastName: string | null;
  existingEmail: string | null;
  existingEmailOrigin: string | null;
  existingEmailOriginLabel: string | null;
  proposedEmail: string | null;
  validationStatus: string;
  validationStatusLabel: string;
  validationReason: string | null;
  selectable: boolean;
};

export type GenerateMissingEmailsPreview = {
  totalMissing: number;
  proposableCount: number;
  ambiguousCount: number;
  conflictCount: number;
  rows: GenerateMissingEmailsPreviewRow[];
};

export type GenerateMissingEmailApplyResult = {
  employeeId: number;
  fullName: string;
  email: string | null;
  outcome: string;
  outcomeLabel: string;
  detail: string | null;
};

export type GenerateMissingEmailsApplyOut = {
  appliedCount: number;
  skippedCount: number;
  results: GenerateMissingEmailApplyResult[];
};

export function previewGenerateMissingEmails(): Promise<GenerateMissingEmailsPreview> {
  return apiGet<GenerateMissingEmailsPreview>(
    "/api/v1/documents/review-employees/actions/generate-missing-emails/preview",
  );
}

export function applyGenerateMissingEmails(
  items: { employeeId: number; email: string }[],
): Promise<GenerateMissingEmailsApplyOut> {
  return apiSend<GenerateMissingEmailsApplyOut>(
    "POST",
    "/api/v1/documents/review-employees/actions/generate-missing-emails/apply",
    { items },
  );
}

export function verifyReviewEmployeeEmail(id: number): Promise<ReviewEmployee> {
  return apiSend<ReviewEmployee>("POST", `/api/v1/documents/review-employees/${id}/verify-email`, {
    confirm: true,
  });
}

export type ReviewPacketTemplate = {
  id: number;
  code: string;
  packetTitle: string;
  reviewInstructions: string | null;
  showShift: boolean;
  showEmployeeName: boolean;
  showEmployeeNumber: boolean;
  showSignature: boolean;
  showCompletionDate: boolean;
  feedbackEntriesPerPage: number;
  defaultExtraFeedbackPages: number;
  showMocSection: boolean;
  showRfcField: boolean;
  showMocNumberField: boolean;
  showTrainingIdField: boolean;
  updatedAt: string;
  updatedBy: string;
};

export type ReviewPacketTemplateUpdateInput = {
  packetTitle: string;
  reviewInstructions?: string | null;
  showShift: boolean;
  showEmployeeName: boolean;
  showEmployeeNumber: boolean;
  showSignature: boolean;
  showCompletionDate: boolean;
  feedbackEntriesPerPage: number;
  defaultExtraFeedbackPages: number;
  showMocSection: boolean;
  showRfcField: boolean;
  showMocNumberField: boolean;
  showTrainingIdField: boolean;
};

export function fetchProductionPacketTemplate(): Promise<ReviewPacketTemplate> {
  return apiGet<ReviewPacketTemplate>(
    "/api/v1/documents/admin/review-packet-templates/production",
  );
}

export function updateProductionPacketTemplate(
  body: ReviewPacketTemplateUpdateInput,
): Promise<ReviewPacketTemplate> {
  return apiSend<ReviewPacketTemplate>(
    "PUT",
    "/api/v1/documents/admin/review-packet-templates/production",
    body,
  );
}

export function resetProductionPacketTemplate(): Promise<ReviewPacketTemplate> {
  return apiSend<ReviewPacketTemplate>(
    "POST",
    "/api/v1/documents/admin/review-packet-templates/production/reset",
    { confirm: true },
  );
}

async function fetchTemplatePreviewBlob(
  draft: ReviewPacketTemplateUpdateInput | null,
  options?: { extraFeedbackPages?: number; disposition?: "inline" | "attachment" },
): Promise<{ blob: Blob; filename: string }> {
  const params = new URLSearchParams();
  params.set("disposition", options?.disposition ?? "inline");
  const response = await fetch(
    `/api/v1/documents/admin/review-packet-templates/production/preview?${params}`,
    {
      method: "POST",
      headers: {
        Accept: "application/pdf",
        "Content-Type": "application/json",
        ...APP_HEADER,
      },
      body: JSON.stringify({
        draft,
        extraFeedbackPages: options?.extraFeedbackPages ?? null,
      }),
    },
  );
  if (!response.ok) {
    let detail: { error?: string; message?: string } | undefined;
    try {
      const body = (await response.json()) as { detail?: { error?: string; message?: string } };
      detail = body.detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(response.status, `Template preview failed: ${response.status}`, detail);
  }
  const blob = await response.blob();
  const filename =
    /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ??
    "SAMPLE-SOP-TEMPLATE-PREVIEW.pdf";
  return { blob, filename };
}

export async function previewProductionPacketTemplate(
  draft: ReviewPacketTemplateUpdateInput | null,
  options?: { extraFeedbackPages?: number },
): Promise<void> {
  const { blob } = await fetchTemplatePreviewBlob(draft, {
    ...options,
    disposition: "inline",
  });
  const url = URL.createObjectURL(blob);
  const opened = window.open(url, "_blank", "noopener,noreferrer");
  if (!opened) {
    URL.revokeObjectURL(url);
    throw new ApiError(0, "Pop-up blocked. Allow pop-ups to preview the template.");
  }
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export async function printProductionPacketTemplate(
  draft: ReviewPacketTemplateUpdateInput | null,
  options?: { extraFeedbackPages?: number },
): Promise<void> {
  const { blob } = await fetchTemplatePreviewBlob(draft, {
    ...options,
    disposition: "inline",
  });
  const url = URL.createObjectURL(blob);
  const frame = document.createElement("iframe");
  frame.title = "Review packet template print";
  frame.style.position = "fixed";
  frame.style.right = "0";
  frame.style.bottom = "0";
  frame.style.width = "0";
  frame.style.height = "0";
  frame.style.border = "0";
  frame.src = url;
  frame.onload = () => {
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
  };
  document.body.appendChild(frame);
  window.setTimeout(() => {
    frame.remove();
    URL.revokeObjectURL(url);
  }, 60_000);
}

export function fetchReviewGroups(options?: {
  active?: RosterActiveFilter;
  q?: string;
  shift?: string;
  function?: string;
}): Promise<{ groups: ReviewGroup[] }> {
  const params = new URLSearchParams();
  if (options?.active) params.set("active", options.active);
  if (options?.q?.trim()) params.set("q", options.q.trim());
  if (options?.shift) params.set("shift", options.shift);
  if (options?.function) params.set("function", options.function);
  const query = params.toString();
  return apiGet<{ groups: ReviewGroup[] }>(
    `/api/v1/documents/review-groups${query ? `?${query}` : ""}`,
  );
}

export function fetchReviewGroup(
  id: number,
  options?: { includeInactiveMembers?: boolean },
): Promise<ReviewGroupDetail> {
  const params = new URLSearchParams();
  if (options?.includeInactiveMembers) params.set("includeInactiveMembers", "true");
  const query = params.toString();
  return apiGet<ReviewGroupDetail>(
    `/api/v1/documents/review-groups/${id}${query ? `?${query}` : ""}`,
  );
}

export function createReviewGroup(body: ReviewGroupCreateInput): Promise<ReviewGroup> {
  return apiSend<ReviewGroup>("POST", "/api/v1/documents/review-groups", {
    code: body.code,
    name: body.name,
    shift: body.shift,
    function: body.function,
    description: body.description ?? null,
    displayOrder: body.displayOrder ?? 0,
  });
}

export function updateReviewGroup(id: number, body: ReviewGroupUpdateInput): Promise<ReviewGroup> {
  return apiSend<ReviewGroup>("PATCH", `/api/v1/documents/review-groups/${id}`, {
    name: body.name,
    shift: body.shift,
    function: body.function,
    description: body.description ?? null,
    displayOrder: body.displayOrder,
  });
}

export function deactivateReviewGroup(id: number): Promise<ReviewGroup> {
  return apiSend<ReviewGroup>("POST", `/api/v1/documents/review-groups/${id}/deactivate`);
}

export function reactivateReviewGroup(id: number): Promise<ReviewGroup> {
  return apiSend<ReviewGroup>("POST", `/api/v1/documents/review-groups/${id}/reactivate`);
}

export function addReviewGroupMember(
  groupId: number,
  employeeId: number,
): Promise<ReviewGroupMember> {
  return apiSend<ReviewGroupMember>("POST", `/api/v1/documents/review-groups/${groupId}/members`, {
    employeeId,
  });
}

export function removeReviewGroupMember(
  groupId: number,
  memberId: number,
): Promise<ReviewGroupMember> {
  return apiSend<ReviewGroupMember>(
    "POST",
    `/api/v1/documents/review-groups/${groupId}/members/${memberId}/remove`,
  );
}

export function fetchDocumentTypes(): Promise<{
  documentTypes: DocumentType[];
  defaultCode: string;
}> {
  return apiGet<{ documentTypes: DocumentType[]; defaultCode: string }>(
    "/api/v1/documents/document-types",
  );
}

export type DepartmentScope = "all" | "production" | "departments";

export function fetchControlledDocuments(options?: {
  q?: string;
  departmentId?: number;
  departmentScope?: DepartmentScope;
  documentType?: string;
  classificationId?: number;
  reviewStatus?: ReviewCompliance | "all";
  status?: DocumentStatus | "all";
}): Promise<{ documents: ControlledDocument[] }> {
  const params = new URLSearchParams();
  if (options?.q?.trim()) params.set("q", options.q.trim());
  if (options?.departmentId) params.set("department_id", String(options.departmentId));
  if (options?.departmentScope && options.departmentScope !== "all") {
    params.set("departmentScope", options.departmentScope);
  }
  if (options?.documentType) params.set("document_type", options.documentType);
  if (options?.classificationId) {
    params.set("classification_id", String(options.classificationId));
  }
  if (options?.reviewStatus && options.reviewStatus !== "all") {
    params.set("review_status", options.reviewStatus);
  }
  if (options?.status) params.set("status", options.status);
  const query = params.toString();
  return apiGet<{ documents: ControlledDocument[] }>(
    `/api/v1/documents/controlled-documents${query ? `?${query}` : ""}`,
  );
}

export function fetchControlledDocument(id: number): Promise<ControlledDocument> {
  return apiGet<ControlledDocument>(`/api/v1/documents/controlled-documents/${id}`);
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
    requiresSecondaryApproval: body.requiresSecondaryApproval ?? false,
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
    reviewFrequencyDays: body.reviewFrequencyDays ?? null,
    reviewFrequencyUnit: body.reviewFrequencyUnit ?? "days",
    dueNext: body.dueNext ?? null,
    lastCompletedOn: body.lastCompletedOn ?? null,
    documentOwner: body.documentOwner,
    sharepointUrl: body.sharepointUrl ?? null,
    status: body.status ?? "active",
    scheduleChangeReason: body.scheduleChangeReason ?? null,
    requiresSecondaryApproval: body.requiresSecondaryApproval ?? false,
    confirmMetadataVerification: body.confirmMetadataVerification ?? false,
  });
}

export function confirmControlledDocumentMetadata(
  id: number,
  body: { version: number },
): Promise<ControlledDocument> {
  return apiSend<ControlledDocument>(
    "POST",
    `/api/v1/documents/controlled-documents/${id}/confirm-metadata`,
    { version: body.version },
  );
}

export type ReviewStatus =
  | "scheduled"
  | "in_review"
  | "changes_required"
  | "ready_for_signoff"
  | "pending_approval"
  | "completed";

export type NextStepPrimaryAction = {
  code: string;
  label: string;
  disabled: boolean;
};

export type NextStep = {
  code: string;
  title: string;
  description: string;
  blockedReason: string | null;
  primaryAction: NextStepPrimaryAction | null;
};

export type DocumentReviewAction = {
  id: number;
  description: string;
  existingWording: string | null;
  proposedChange: string | null;
  reasonForChange: string | null;
  status: string;
  statusLabel: string;
  resolutionNotes: string | null;
  resolvedBy: string | null;
  resolvedAt: string | null;
  createdAt: string;
  updatedAt: string;
};

export type ReviewAssignmentStatus = "pending" | "completed" | "excused";

export type ReviewGroupAssignment = {
  id: number;
  reviewId: number;
  groupId: number;
  groupCode: string;
  groupName: string;
  shift: string;
  shiftLabel: string;
  function: string;
  functionLabel: string;
  active: boolean;
  assignedAt: string;
  removedAt: string | null;
  expandedMemberCount: number;
};

export type ReviewEmployeeAssignment = {
  id: number;
  reviewId: number;
  roundId?: number;
  groupAssignmentId: number | null;
  sourceGroupId: number | null;
  employeeId: number;
  employeePublicId: string;
  employeeNumber: string | null;
  fullName: string;
  employmentOrganization: string | null;
  sourceSystem: string;
  shift: string | null;
  functionalArea: string | null;
  groupCode: string | null;
  groupName: string | null;
  status: ReviewAssignmentStatus | string;
  statusLabel: string;
  excusedReason: string | null;
  completedAt: string | null;
  statusChangedAt: string;
  email: string | null;
  emailAvailable: boolean;
  emailOrigin: string | null;
  emailVerified: boolean;
  notificationEligible: boolean;
  notificationStatus: string;
  notificationStatusLabel: string;
  notifiedEmail: string | null;
  notifiedAt: string | null;
  notificationError: string | null;
};

export type AssignmentNotifyRecipient = {
  assignmentId: number;
  employeeId: number;
  fullName: string;
  email: string | null;
  shift: string | null;
  functionalArea: string | null;
  outcome: string;
  outcomeLabel: string;
  detail: string | null;
};

export type ConfirmAssignmentsNotifyOut = {
  reviewId: number;
  roundId: number;
  roundNumber: number;
  selectedCount: number;
  withEmailCount: number;
  paperDistributionCount: number;
  unverifiedGeneratedCount: number;
  queuedCount: number;
  skippedCount: number;
  sharepointUrl: string | null;
  sharepointValid: boolean;
  workflowEnabled: boolean;
  recipients: AssignmentNotifyRecipient[];
};

export type ReviewAssignmentSummary = {
  pending: number;
  completed: number;
  excused: number;
  total: number;
};

export type ReviewRoundSopCopy = {
  id: number;
  reviewId: number;
  roundId: number;
  originalFilename: string;
  contentType: string;
  fileExtension: string;
  byteSize: number;
  userConfirmedRevision: string | null;
  status: "ready" | "converting" | "failed" | string;
  errorMessage: string | null;
  uploadedAt: string;
  uploadedBy: string;
  completePacketReady: boolean;
};

export type ReviewRound = {
  id: number;
  reviewId: number;
  roundNumber: number;
  kind: "initial" | "follow_up" | string;
  kindLabel: string;
  status: "open" | "closed" | string;
  statusLabel: string;
  required: boolean;
  assignmentDate: string;
  dueDate: string;
  reusedFromRoundId: number | null;
  generalFindings: string | null;
  operatorFeedbackSummary: string | null;
  additionalNotes: string | null;
  reviewerNotes: string | null;
  closedAt: string | null;
  groupAssignments: ReviewGroupAssignment[];
  employeeAssignments: ReviewEmployeeAssignment[];
  assignmentSummary: ReviewAssignmentSummary;
  sopCopy?: ReviewRoundSopCopy | null;
};

export type DocumentReview = {
  id: number;
  documentId: number;
  documentNumber: string;
  documentTitle: string;
  documentType: string;
  departmentCode: string;
  departmentName: string;
  documentRevision: string | null;
  documentRevisionLabel: string;
  sharepointUrl: string | null;
  status: ReviewStatus | string;
  statusLabel: string;
  assignedReviewerUserId: string;
  assignedReviewerName: string;
  dueDate: string;
  startedAt: string | null;
  frequencyDaysSnapshot: number;
  outcome: string | null;
  outcomeLabel: string | null;
  generalFindings: string | null;
  operatorFeedbackSummary: string | null;
  additionalNotes: string | null;
  reviewerNotes: string | null;
  revisionAtSignOff: string | null;
  revisionVerified: boolean;
  signedOffBy: string | null;
  signedOffByName: string | null;
  signedOffAt: string | null;
  requiresSecondaryApproval: boolean;
  secondaryApprover: string | null;
  secondaryApproverName: string | null;
  secondaryApprovedAt: string | null;
  completedAt: string | null;
  openActionCount: number;
  actionCount: number;
  actions: DocumentReviewAction[];
  groupAssignments: ReviewGroupAssignment[];
  employeeAssignments: ReviewEmployeeAssignment[];
  assignmentSummary: ReviewAssignmentSummary;
  reviewRounds?: ReviewRound[];
  currentRoundId?: number | null;
  nextStep: NextStep;
  version: number;
  createdAt: string;
  updatedAt: string;
};

export type ReviewTrackerItem = {
  documentId: number;
  documentNumber: string;
  title: string;
  documentType: string;
  departmentCode: string;
  departmentName: string;
  reviewFrequencyDays: number;
  dueNext: string | null;
  lastCompletedOn: string | null;
  reviewCompliance: ReviewCompliance | string;
  reviewComplianceLabel: string;
  daysUntilDue: number | null;
  daysOverdue: number | null;
  sharepointUrl: string | null;
  openReviewId: number | null;
  openReviewStatus: string | null;
  openReviewStatusLabel: string | null;
  assignedReviewerUserId: string | null;
  assignedReviewerName: string | null;
  reviewDueDate: string | null;
};

export type EligibleReviewer = {
  id: string;
  name: string;
  email: string;
};

export function fetchEligibleReviewers(
  q = "",
  signal?: AbortSignal,
): Promise<{ reviewers: EligibleReviewer[] }> {
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();
  return apiGet<{ reviewers: EligibleReviewer[] }>(
    `/api/v1/documents/reviewers${query ? `?${query}` : ""}`,
    { signal },
  );
}

export function fetchReviewTracker(options?: {
  departmentScope?: DepartmentScope;
}): Promise<{ items: ReviewTrackerItem[] }> {
  const params = new URLSearchParams();
  if (options?.departmentScope && options.departmentScope !== "all") {
    params.set("departmentScope", options.departmentScope);
  }
  const query = params.toString();
  return apiGet<{ items: ReviewTrackerItem[] }>(
    `/api/v1/documents/reviews/tracker${query ? `?${query}` : ""}`,
  );
}

export type ReviewPlanBoardFilter =
  | "all"
  | "due_14"
  | "due_30"
  | "overdue"
  | "unplanned"
  | "draft"
  | "ready"
  | "active_reviews";

export type ReviewPlanBoardRow = {
  key: string;
  kind: "unplanned" | "plan" | "active_review";
  documentId: number;
  documentNumber: string;
  documentTitle: string;
  dueNext: string | null;
  reviewCompliance: string;
  reviewComplianceLabel: string;
  daysUntilDue: number | null;
  daysOverdue: number | null;
  sharepointUrl: string | null;
  planId: number | null;
  planStatus: string | null;
  planStatusLabel: string | null;
  tentativeAssignmentDate: string | null;
  tentativeDueDate: string | null;
  coordinatorUserId: string | null;
  coordinatorName: string | null;
  selectionLabels: string[];
  proposedReviewerCount: number | null;
  packetStatus: string;
  packetStatusLabel: string;
  openReviewId: number | null;
  openReviewStatus: string | null;
  primaryAction: string;
  primaryActionLabel: string;
};

export type ReviewPlan = {
  id: number;
  documentId: number;
  documentNumber: string;
  documentTitle: string;
  documentRevision: string | null;
  documentRevisionLabel: string;
  departmentCode: string;
  sharepointUrl: string | null;
  dueNext: string | null;
  reviewCompliance: string | null;
  reviewComplianceLabel: string | null;
  daysUntilDue: number | null;
  daysOverdue: number | null;
  coordinatorUserId: string;
  coordinatorName: string;
  tentativeAssignmentDate: string;
  tentativeDueDate: string;
  planningRemarks: string | null;
  status: "draft" | "ready" | "active" | "canceled" | string;
  statusLabel: string;
  selection: {
    groupIds: number[];
    shifts: string[];
    functions: string[];
    shiftFunctionPairs: { shift: string; function: string }[];
    employeeIds: number[];
  };
  selectionLabels: string[];
  proposedReviewerCount: number;
  emailReadyCount: number;
  missingEmailCount: number;
  openReviewId: number | null;
  openReviewWarning: boolean;
  packetStatus: string;
  packetStatusLabel: string;
  activatedAt: string | null;
  activatedReviewId: number | null;
  createdAt: string;
  updatedAt: string;
};

export function fetchReviewPlanBoard(
  filter: ReviewPlanBoardFilter = "all",
): Promise<{ rows: ReviewPlanBoardRow[]; counts: Record<string, number> }> {
  const params = new URLSearchParams();
  params.set("filter", filter);
  return apiGet(`/api/v1/documents/review-plans/board?${params.toString()}`);
}

export function fetchReviewPlan(planId: number): Promise<ReviewPlan> {
  return apiGet(`/api/v1/documents/review-plans/${planId}`);
}

export function createReviewPlan(body: {
  documentId: number;
  coordinatorUserId: string;
  tentativeAssignmentDate?: string | null;
  tentativeDueDate?: string | null;
  planningRemarks?: string | null;
  status?: "draft" | "ready";
  groupIds?: number[];
  shifts?: string[];
  functions?: string[];
  shiftFunctionPairs?: { shift: string; function: string }[];
  employeeIds?: number[];
}): Promise<ReviewPlan> {
  return apiSend("POST", "/api/v1/documents/review-plans", body);
}

export function updateReviewPlan(
  planId: number,
  body: {
    coordinatorUserId?: string | null;
    tentativeAssignmentDate?: string | null;
    tentativeDueDate?: string | null;
    planningRemarks?: string | null;
    status?: "draft" | "ready";
    groupIds?: number[];
    shifts?: string[];
    functions?: string[];
    shiftFunctionPairs?: { shift: string; function: string }[];
    employeeIds?: number[];
  },
): Promise<ReviewPlan> {
  return apiSend("PATCH", `/api/v1/documents/review-plans/${planId}`, body);
}

export function cancelReviewPlan(planId: number): Promise<ReviewPlan> {
  return apiSend("POST", `/api/v1/documents/review-plans/${planId}/cancel`, {});
}

export function activateReviewPlan(
  planId: number,
  body: { confirmed: boolean; notify?: boolean },
): Promise<DocumentReview> {
  return apiSend("POST", `/api/v1/documents/review-plans/${planId}/activate`, body);
}

export async function previewReviewPlanPdf(
  planId: number,
  options?: { extraFeedbackPages?: number },
): Promise<void> {
  const params = new URLSearchParams();
  params.set("disposition", "inline");
  if (options?.extraFeedbackPages != null) {
    params.set("extraFeedbackPages", String(options.extraFeedbackPages));
  }
  const response = await fetch(
    `/api/v1/documents/review-plans/${planId}/pdf?${params.toString()}`,
    { credentials: "include", headers: { ...APP_HEADER } },
  );
  if (!response.ok) {
    let detail: { message?: string } | undefined;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(
      response.status,
      detail?.message ?? "Planning preview failed.",
      detail,
    );
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const opened = window.open(url, "_blank", "noopener,noreferrer");
  if (!opened) {
    URL.revokeObjectURL(url);
    throw new ApiError(0, "Pop-up blocked. Allow pop-ups to preview the planning packet.");
  }
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export async function downloadReviewPlanPdf(
  planId: number,
  options?: { extraFeedbackPages?: number },
): Promise<string> {
  const params = new URLSearchParams();
  params.set("disposition", "attachment");
  if (options?.extraFeedbackPages != null) {
    params.set("extraFeedbackPages", String(options.extraFeedbackPages));
  }
  const response = await fetch(
    `/api/v1/documents/review-plans/${planId}/pdf?${params.toString()}`,
    { credentials: "include", headers: { ...APP_HEADER } },
  );
  if (!response.ok) {
    let detail: { message?: string } | undefined;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(
      response.status,
      detail?.message ?? "Planning download failed.",
      detail,
    );
  }
  const blob = await response.blob();
  const filename =
    /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ??
    `plan-${planId}-preview.pdf`;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}

export function fetchReviewHistory(options?: {
  departmentScope?: DepartmentScope;
  limit?: number;
}): Promise<{ reviews: DocumentReview[] }> {
  const params = new URLSearchParams();
  if (options?.departmentScope && options.departmentScope !== "all") {
    params.set("departmentScope", options.departmentScope);
  }
  if (options?.limit) params.set("limit", String(options.limit));
  const query = params.toString();
  return apiGet<{ reviews: DocumentReview[] }>(
    `/api/v1/documents/reviews/history${query ? `?${query}` : ""}`,
  );
}

export function fetchDocumentReviews(
  documentId: number,
): Promise<{ reviews: DocumentReview[] }> {
  return apiGet<{ reviews: DocumentReview[] }>(
    `/api/v1/documents/controlled-documents/${documentId}/reviews`,
  );
}

export function fetchReview(id: number): Promise<DocumentReview> {
  return apiGet<DocumentReview>(`/api/v1/documents/reviews/${id}`);
}

export function assignReviewGroups(
  reviewId: number,
  body: { version: number; groupIds: number[] },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${reviewId}/assignment-groups`, {
    version: body.version,
    groupIds: body.groupIds,
  });
}

export function removeReviewGroupAssignment(
  reviewId: number,
  groupAssignmentId: number,
  version: number,
): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/assignment-groups/${groupAssignmentId}/remove`,
    { version },
  );
}

export function updateReviewEmployeeAssignment(
  reviewId: number,
  assignmentId: number,
  body: {
    version: number;
    status: ReviewAssignmentStatus;
    excusedReason?: string | null;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "PATCH",
    `/api/v1/documents/reviews/${reviewId}/employee-assignments/${assignmentId}`,
    {
      version: body.version,
      status: body.status,
      excusedReason: body.excusedReason ?? null,
    },
  );
}

export function confirmReviewAssignmentsNotify(
  reviewId: number,
  body: { confirm: true; roundId?: number },
): Promise<ConfirmAssignmentsNotifyOut> {
  return apiSend<ConfirmAssignmentsNotifyOut>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/confirm-assignments-notify`,
    {
      confirm: body.confirm,
      roundId: body.roundId ?? null,
    },
  );
}

export type AssignmentSelectionPayload = {
  groupIds: number[];
  shifts: string[];
  functions: string[];
  shiftFunctionPairs?: { shift: string; function: string }[];
  employeeIds: number[];
};

export type AssignmentPreviewEmployee = {
  id: number;
  fullName: string;
  employeeNumber: string | null;
  shift: string | null;
  shiftLabel: string | null;
  functionalArea: string | null;
  email: string | null;
  emailAvailable: boolean;
  emailOrigin: string | null;
  emailVerified: boolean;
  notificationEligible: boolean;
  active: boolean;
};

export type AssignmentPreviewOut = {
  selectionLabels: string[];
  uniqueEmployeeCount: number;
  withEmailCount: number;
  withoutEmailCount: number;
  unverifiedGeneratedCount: number;
  assignmentDate: string | null;
  dueDate: string | null;
  employees: AssignmentPreviewEmployee[];
  groupIds: number[];
  shifts: string[];
  functions: string[];
  employeeIds: number[];
};

export type ConfirmReviewAssignmentsOut = {
  reviewId: number;
  roundId: number;
  roundNumber: number;
  assignedCount: number;
  selectionLabels: string[];
  notification: ConfirmAssignmentsNotifyOut | null;
};

export function previewReviewAssignmentSelection(
  body: AssignmentSelectionPayload & {
    assignmentDate?: string | null;
    dueDate?: string | null;
  },
): Promise<AssignmentPreviewOut> {
  return apiSend<AssignmentPreviewOut>("POST", "/api/v1/documents/review-assignment-preview", {
    groupIds: body.groupIds,
    shifts: body.shifts,
    functions: body.functions,
    shiftFunctionPairs: body.shiftFunctionPairs ?? [],
    employeeIds: body.employeeIds,
    assignmentDate: body.assignmentDate ?? null,
    dueDate: body.dueDate ?? null,
  });
}

export function confirmReviewAssignments(
  reviewId: number,
  body: AssignmentSelectionPayload & {
    version: number;
    confirm: true;
    assignmentDate?: string | null;
    dueDate?: string | null;
    notify?: boolean;
  },
): Promise<ConfirmReviewAssignmentsOut> {
  return apiSend<ConfirmReviewAssignmentsOut>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/confirm-review-assignments`,
    {
      version: body.version,
      confirm: body.confirm,
      assignmentDate: body.assignmentDate ?? null,
      dueDate: body.dueDate ?? null,
      groupIds: body.groupIds,
      shifts: body.shifts,
      functions: body.functions,
      shiftFunctionPairs: body.shiftFunctionPairs ?? [],
      employeeIds: body.employeeIds,
      notify: body.notify ?? true,
    },
  );
}

export function resendAssignmentNotification(
  reviewId: number,
  assignmentId: number,
): Promise<AssignmentNotifyRecipient> {
  return apiSend<AssignmentNotifyRecipient>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/employee-assignments/${assignmentId}/resend-notification`,
    {},
  );
}

export function createReviewRound(
  reviewId: number,
  body: {
    version: number;
    assignmentDate: string;
    dueDate: string;
    groupIds: number[];
    shifts?: string[];
    functions?: string[];
    shiftFunctionPairs?: { shift: string; function: string }[];
    employeeIds: number[];
    notify?: boolean;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${reviewId}/rounds`, {
    version: body.version,
    assignmentDate: body.assignmentDate,
    dueDate: body.dueDate,
    groupIds: body.groupIds,
    shifts: body.shifts ?? [],
    functions: body.functions ?? [],
    shiftFunctionPairs: body.shiftFunctionPairs ?? [],
    employeeIds: body.employeeIds,
    notify: body.notify ?? true,
  });
}

export function addReviewRoundAssignees(
  reviewId: number,
  body: {
    version: number;
    groupIds: number[];
    shifts?: string[];
    functions?: string[];
    shiftFunctionPairs?: { shift: string; function: string }[];
    employeeIds: number[];
    notify?: boolean;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/rounds/assignees`,
    {
      version: body.version,
      groupIds: body.groupIds,
      shifts: body.shifts ?? [],
      functions: body.functions ?? [],
      shiftFunctionPairs: body.shiftFunctionPairs ?? [],
      employeeIds: body.employeeIds,
      notify: body.notify ?? true,
    },
  );
}

export function startFollowUpReviewRound(
  reviewId: number,
  body: {
    version: number;
    assignmentDate: string;
    dueDate: string;
    reusePrevious: boolean;
    groupIds: number[];
    shifts?: string[];
    functions?: string[];
    shiftFunctionPairs?: { shift: string; function: string }[];
    employeeIds: number[];
    notify?: boolean;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/rounds/follow-up`,
    {
      version: body.version,
      assignmentDate: body.assignmentDate,
      dueDate: body.dueDate,
      reusePrevious: body.reusePrevious,
      groupIds: body.groupIds,
      shifts: body.shifts ?? [],
      functions: body.functions ?? [],
      shiftFunctionPairs: body.shiftFunctionPairs ?? [],
      employeeIds: body.employeeIds,
      notify: body.notify ?? true,
    },
  );
}

export type ReviewPdfType =
  | "review-sheet"
  | "change-form"
  | "packet"
  | "production-forms"
  | "complete-packet";

const PDF_FILENAME = /filename="([^"]+)"/;

async function fetchReviewPdfBlob(
  reviewId: number,
  options: {
    type: ReviewPdfType;
    roundId?: number;
    extraFeedbackPages?: number;
    disposition?: "attachment" | "inline";
  },
): Promise<{ blob: Blob; filename: string }> {
  const params = new URLSearchParams();
  params.set("type", options.type);
  if (options.roundId != null) params.set("roundId", String(options.roundId));
  if (options.extraFeedbackPages != null) {
    params.set("extraFeedbackPages", String(options.extraFeedbackPages));
  }
  if (options.disposition) params.set("disposition", options.disposition);
  const response = await fetch(
    `/api/v1/documents/reviews/${reviewId}/pdf?${params.toString()}`,
    { headers: { Accept: "application/pdf", ...APP_HEADER } },
  );
  if (!response.ok) {
    let detail: { error?: string; message?: string } | undefined;
    try {
      const body = (await response.json()) as { detail?: { error?: string; message?: string } };
      detail = body.detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(response.status, `GET review PDF failed: ${response.status}`, detail);
  }
  const blob = await response.blob();
  const filename =
    PDF_FILENAME.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ??
    `review-${reviewId}-${options.type}.pdf`;
  return { blob, filename };
}

/** Downloads a review PDF packet and triggers a browser save. */
export async function downloadReviewPdf(
  reviewId: number,
  type: ReviewPdfType,
  options?: { roundId?: number; extraFeedbackPages?: number },
): Promise<string> {
  const { blob, filename } = await fetchReviewPdfBlob(reviewId, {
    type,
    roundId: options?.roundId,
    extraFeedbackPages: options?.extraFeedbackPages,
    disposition: "attachment",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}

/** Opens the generated PDF in a new tab for on-screen preview. */
export async function previewReviewPdf(
  reviewId: number,
  type: ReviewPdfType,
  options?: { roundId?: number; extraFeedbackPages?: number },
): Promise<void> {
  const { blob } = await fetchReviewPdfBlob(reviewId, {
    type,
    roundId: options?.roundId,
    extraFeedbackPages: options?.extraFeedbackPages,
    disposition: "inline",
  });
  const url = URL.createObjectURL(blob);
  const opened = window.open(url, "_blank", "noopener,noreferrer");
  if (!opened) {
    URL.revokeObjectURL(url);
    throw new ApiError(0, "Pop-up blocked. Allow pop-ups to preview the review forms.");
  }
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/**
 * Opens the browser printer dialog for Production review forms.
 * The user chooses the printer. SharePoint files are not changed.
 */
export async function printReviewRoundPacket(
  reviewId: number,
  roundId: number,
  options?: { extraFeedbackPages?: number; type?: ReviewPdfType },
): Promise<void> {
  const { blob } = await fetchReviewPdfBlob(reviewId, {
    type: options?.type ?? "production-forms",
    roundId,
    extraFeedbackPages: options?.extraFeedbackPages ?? 0,
    disposition: "inline",
  });
  const url = URL.createObjectURL(blob);
  const frame = document.createElement("iframe");
  frame.title = "Review packet print";
  frame.style.position = "fixed";
  frame.style.right = "0";
  frame.style.bottom = "0";
  frame.style.width = "0";
  frame.style.height = "0";
  frame.style.border = "0";
  frame.src = url;
  frame.onload = () => {
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
  };
  document.body.appendChild(frame);
  window.setTimeout(() => {
    frame.remove();
    URL.revokeObjectURL(url);
  }, 60_000);
}

export function createDocumentReview(
  documentId: number,
  body: {
    assignedReviewerUserId: string;
    dueDate?: string | null;
    additionalNotes?: string | null;
    groupIds?: number[];
    shifts?: string[];
    functions?: string[];
    shiftFunctionPairs?: { shift: string; function: string }[];
    employeeIds?: number[];
    notify?: boolean;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "POST",
    `/api/v1/documents/controlled-documents/${documentId}/reviews`,
    {
      assignedReviewerUserId: body.assignedReviewerUserId,
      dueDate: body.dueDate ?? null,
      additionalNotes: body.additionalNotes ?? null,
      groupIds: body.groupIds ?? [],
      shifts: body.shifts ?? [],
      functions: body.functions ?? [],
      shiftFunctionPairs: body.shiftFunctionPairs ?? [],
      employeeIds: body.employeeIds ?? [],
      notify: body.notify ?? true,
    },
  );
}

export function startReview(id: number, body: { version: number }): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${id}/start`, body);
}

export function updateReviewFeedback(
  id: number,
  body: {
    version: number;
    generalFindings?: string | null;
    operatorFeedbackSummary?: string | null;
    additionalNotes?: string | null;
    reviewerNotes?: string | null;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>("PATCH", `/api/v1/documents/reviews/${id}/feedback`, body);
}

export function addReviewAction(
  id: number,
  body: {
    version: number;
    description: string;
    existingWording?: string | null;
    proposedChange?: string | null;
    reasonForChange?: string | null;
  },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${id}/actions`, body);
}

export function resolveReviewAction(
  reviewId: number,
  actionId: number,
  body: { version: number; resolutionNotes: string },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/actions/${actionId}/resolve`,
    body,
  );
}

export function prepareSignOff(id: number, body: { version: number }): Promise<DocumentReview> {
  return apiSend<DocumentReview>(
    "POST",
    `/api/v1/documents/reviews/${id}/prepare-signoff`,
    body,
  );
}

export function signOffReview(
  id: number,
  body: { version: number; revision: string; revisionAcknowledged: boolean },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${id}/sign-off`, body);
}

export function approveReview(id: number, body: { version: number }): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${id}/approve`, body);
}

export function reassignReview(
  id: number,
  body: { version: number; assignedReviewerUserId: string },
): Promise<DocumentReview> {
  return apiSend<DocumentReview>("POST", `/api/v1/documents/reviews/${id}/reassign`, body);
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

export type ImportDisposition =
  | "new_document"
  | "potential_update"
  | "duplicate_in_workbook"
  | "manual_review";

export type ImportColumnMapping = {
  department: string | null;
  documentNumber: string | null;
  revision: string | null;
  documentType: string | null;
  title: string | null;
  owner: string | null;
  effectiveDate: string | null;
  frequency: string | null;
  nextReviewDate: string | null;
  documentStatus: string | null;
  notes: string | null;
  classification: string | null;
};

export type ImportWarning = { code: string; message: string };

export type ImportCatalogChoice = {
  id: number;
  code: string;
  name: string;
  active: boolean;
};

export type ImportMappingStatus = "mapped" | "override" | "unmapped" | "conflict";

export type ImportResolutionStatus = "clear" | "unresolved" | "resolved";

export type ImportRowResolution = {
  departmentCode?: string | null;
  classificationId?: number | null;
  acknowledgeNonstandard?: boolean;
  acceptProposedMapping?: boolean;
  acceptMetadataExceptions?: boolean;
  reviewFrequencyDays?: number | null;
  reviewFrequencyUnit?: "days" | "months" | "years" | null;
  confirmFrequency?: boolean;
  dueNext?: string | null;
  confirmSchedule?: boolean;
  status?: string | null;
  reason?: string | null;
};

export type ImportPreviewRow = {
  excelRow: number;
  disposition: ImportDisposition;
  documentNumber: string | null;
  title: string | null;
  revision: string | null;
  documentType: string | null;
  documentTypeLabel: string | null;
  workbookDepartment: string | null;
  detectedPrefix: string | null;
  nonstandardDocumentNumber: boolean;
  departmentId: number | null;
  departmentCode: string | null;
  departmentName: string | null;
  departmentMapping: ImportMappingStatus;
  classificationId: number | null;
  classificationCode: string | null;
  classificationName: string | null;
  mappingStatus: ImportMappingStatus;
  owner: string | null;
  effectiveDate: string | null;
  reviewFrequencyDays: number | null;
  reviewFrequencyUnit: string | null;
  frequencyLabel: string | null;
  dueNext: string | null;
  status: string | null;
  notes: string | null;
  matchedDocumentId: number | null;
  matchedDocumentNotes: string | null;
  notesChanged: boolean;
  matchesRegister: boolean;
  duplicateInWorkbook: boolean;
  warnings: ImportWarning[];
  exceptionTypes: string[];
  metadataIssues: string[];
  needsMetadataVerification: boolean;
  resolutionStatus: ImportResolutionStatus;
  importReady: boolean;
  resolutionReason: string | null;
  resolvedFields: string[];
};

export type ImportPreview = {
  sheetName: string;
  headers: string[];
  columnMapping: ImportColumnMapping;
  notices: ImportWarning[];
  summary: {
    totalRows: number;
    validRecords: number;
    attentionRecords: number;
    potentialDuplicates: number;
    missingRequired: number;
    departmentExceptions: number;
    frequencyExceptions: number;
    mappingConflicts: number;
    unknownPrefixes: number;
    nonstandardNumbers: number;
    unresolvedExceptions: number;
    resolvedExceptions: number;
    importReadyRecords: number;
  };
  departments: ImportCatalogChoice[];
  classifications: ImportCatalogChoice[];
  rows: ImportPreviewRow[];
  persisted: boolean;
};

export type ImportUploadInput = {
  fileName: string;
  fileBase64: string;
  columnMapping?: ImportColumnMapping;
  departmentOverrides?: Record<string, string>;
  classificationOverrides?: Record<string, number>;
  rowResolutions?: Record<string, ImportRowResolution>;
};

export type ImportApprovalSummary = {
  totalRows: number;
  newDocuments: number;
  existingDocuments: number;
  potentialUpdates: number;
  excludedRecords: number;
  duplicateRecords: number;
  importReadyRecords: number;
  approvedCreates: number;
  approvedUpdates: number;
  requiresAttention: number;
};

export type ImportApproval = {
  approvalId: string;
  status: "pending" | "used" | "expired" | "invalidated";
  sourceFileName: string;
  sourceSha256: string;
  sourceWorksheet: string;
  expiresAt: string;
  approvedExcelRows: number[];
  summary: ImportApprovalSummary;
};

export type ImportApprovalInput = ImportUploadInput & {
  approvedExcelRows: number[];
};

export type ImportExecuteInput = ImportUploadInput & {
  confirm: boolean;
};

export type ImportRun = {
  runId: string;
  approvalId: string | null;
  sourceFileName: string;
  sourceWorksheet: string;
  initiatedBy: string;
  startedAt: string;
  finishedAt: string;
  status: "applied" | "failed" | "nothing_to_apply";
  analyzedCount: number;
  createdCount: number;
  updatedCount: number;
  skippedCount: number;
  rejectedCount: number;
  messages: { error?: string; message?: string }[];
};

export type ImportRunRow = {
  excelRow: number;
  disposition: string;
  outcome: "created" | "updated" | "skipped" | "rejected" | "excluded";
  documentId: number | null;
  documentNumber: string | null;
  title: string | null;
  matchedDocumentId: number | null;
  originalSourceDocumentNumber: string | null;
  message: string | null;
  lineage: Record<string, unknown>;
};

export type ImportRunDetail = ImportRun & {
  rows: ImportRunRow[];
};

export type ImportRunList = {
  items: ImportRun[];
};

export function previewDocumentImport(body: ImportUploadInput): Promise<ImportPreview> {
  return apiSend<ImportPreview>("POST", "/api/v1/documents/imports/preview", body);
}

export function createDocumentImportApproval(body: ImportApprovalInput): Promise<ImportApproval> {
  return apiSend<ImportApproval>("POST", "/api/v1/documents/imports/approvals", body);
}

export function executeDocumentImport(
  approvalId: string,
  body: ImportExecuteInput,
): Promise<ImportRunDetail> {
  return apiSend<ImportRunDetail>(
    "POST",
    `/api/v1/documents/imports/approvals/${approvalId}/execute`,
    body,
  );
}

export function listDocumentImportRuns(): Promise<ImportRunList> {
  return apiGet<ImportRunList>("/api/v1/documents/imports/runs");
}

export function getDocumentImportRun(runId: string): Promise<ImportRunDetail> {
  return apiGet<ImportRunDetail>(`/api/v1/documents/imports/runs/${runId}`);
}

export async function downloadImportExceptions(body: ImportUploadInput): Promise<void> {
  const { blob, filename } = await apiDownload(
    "/api/v1/documents/imports/preview/exceptions",
    body,
  );
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename ?? "document-import-exceptions.xlsx";
  anchor.click();
  URL.revokeObjectURL(url);
}

export async function downloadImportReviewExport(body: ImportUploadInput): Promise<void> {
  const { blob, filename } = await apiDownload(
    "/api/v1/documents/imports/preview/review-export",
    body,
  );
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename ?? "document-import-review-decisions.xlsx";
  anchor.click();
  URL.revokeObjectURL(url);
}

export type OperatorHubRowResolution = {
  title?: string | null;
  reviewFrequencyDays?: number | null;
  confirmFrequency?: boolean;
  dueNext?: string | null;
  confirmSchedule?: boolean;
  sharepointUrl?: string | null;
  status?: string | null;
  acknowledgeUnusualNumber?: boolean;
  acknowledgeNumberConflict?: boolean;
  reason?: string | null;
};

export type OperatorHubPreviewRow = {
  excelRow: number;
  sourceId: string;
  sopUuid: string;
  disposition: ImportDisposition;
  documentNumber: string | null;
  title: string | null;
  revision: string | null;
  documentType: string | null;
  departmentId: number | null;
  departmentCode: string | null;
  departmentName: string | null;
  reviewFrequencyDays: number | null;
  reviewFrequencyUnit: string | null;
  dueNext: string | null;
  sharepointUrl: string | null;
  status: string | null;
  notes: string | null;
  plantAreaCodes: string[];
  matchedDocumentId: number | null;
  matchVia: string | null;
  matchesRegister: boolean;
  warnings: ImportWarning[];
  exceptionTypes: string[];
  resolutionStatus: ImportResolutionStatus;
  importReady: boolean;
  resolutionReason: string | null;
};

export type OperatorHubPreview = {
  sourceDatabase: string;
  sourceWorksheet: string;
  sourceSha256: string;
  extractedCount: number;
  destinationDatabase: string;
  destinationHost: string | null;
  destinationUser: string | null;
  departmentCode: string;
  departmentId: number;
  departmentName: string;
  notices: ImportWarning[];
  summary: {
    totalRows: number;
    importReadyRecords: number;
    attentionRecords: number;
    newDocuments: number;
    potentialUpdates: number;
    manualReview: number;
    missingRevision: number;
    missingTitle: number;
    missingDueNext: number;
    missingSharepointUrl: number;
    unusualDocumentNumbers: number;
    duplicateConflicts: number;
  };
  rows: OperatorHubPreviewRow[];
  persisted: boolean;
};

export type OperatorHubPreviewInput = {
  rowResolutions?: Record<string, OperatorHubRowResolution>;
};

export type OperatorHubApprovalInput = OperatorHubPreviewInput & {
  approvedSourceIds: string[];
};

export type OperatorHubExecuteInput = OperatorHubPreviewInput & {
  approvedSourceIds: string[];
  confirm: boolean;
};

export function previewOperatorHubImport(
  body: OperatorHubPreviewInput = {},
): Promise<OperatorHubPreview> {
  return apiSend<OperatorHubPreview>("POST", "/api/v1/documents/imports/operatorhub/preview", body);
}

export function createOperatorHubImportApproval(
  body: OperatorHubApprovalInput,
): Promise<ImportApproval> {
  return apiSend<ImportApproval>("POST", "/api/v1/documents/imports/operatorhub/approvals", body);
}

export function executeOperatorHubImport(
  approvalId: string,
  body: OperatorHubExecuteInput,
): Promise<ImportRunDetail> {
  return apiSend<ImportRunDetail>(
    "POST",
    `/api/v1/documents/imports/operatorhub/approvals/${approvalId}/execute`,
    body,
  );
}

export function listOperatorHubImportRuns(): Promise<ImportRunList> {
  return apiGet<ImportRunList>("/api/v1/documents/imports/operatorhub/runs");
}

export function getOperatorHubImportRun(runId: string): Promise<ImportRunDetail> {
  return apiGet<ImportRunDetail>(`/api/v1/documents/imports/operatorhub/runs/${runId}`);
}

export type RosterImportDisposition =
  | "new_employee"
  | "potential_update"
  | "duplicate_in_extract"
  | "preserve_manual"
  | "manual_review";

export type OperatorHubRosterRowResolution = {
  fullName?: string | null;
  employeeNumber?: string | null;
  shift?: string | null;
  functionalArea?: string | null;
  proposedGroupCode?: string | null;
  applyGroupMembership?: boolean;
  confirmGroupChange?: boolean;
  confirmEmailOverwrite?: boolean;
  active?: boolean | null;
  reason?: string | null;
};

export type OperatorHubRosterPreviewRow = {
  excelRow: number;
  sourceId: string;
  operatorhubEmployeeUuid: string;
  disposition: RosterImportDisposition;
  employeeNumber: string | null;
  fullName: string | null;
  active: boolean;
  shift: string | null;
  functionalArea: string | null;
  email: string | null;
  currentEmail: string | null;
  currentEmailOrigin: string | null;
  emailChange: boolean;
  emailOverwriteRequiresReview: boolean;
  supervisorDesignation: boolean;
  proposedGroupCode: string | null;
  proposedGroupId: number | null;
  proposedGroupName: string | null;
  applyGroupMembership: boolean;
  currentGroupCodes: string[];
  matchedEmployeeId: number | null;
  matchVia: string | null;
  warnings: ImportWarning[];
  exceptionTypes: string[];
  resolutionStatus: ImportResolutionStatus;
  importReady: boolean;
  resolutionReason: string | null;
};

export type OperatorHubRosterPreview = {
  sourceDatabase: string;
  sourceWorksheet: string;
  sourceSha256: string;
  extractedCount: number;
  destinationDatabase: string;
  destinationHost: string | null;
  destinationUser: string | null;
  notices: ImportWarning[];
  summary: {
    totalRows: number;
    importReadyRecords: number;
    attentionRecords: number;
    newEmployees: number;
    potentialUpdates: number;
    manualReview: number;
    inactiveEmployees: number;
    missingShift: number;
    missingFunction: number;
    duplicateEmployeeNumbers: number;
    preserveManual: number;
    groupChangesRequiringReview: number;
    emailChanges: number;
    emailOverwritesRequiringReview: number;
    missingEmail: number;
  };
  rows: OperatorHubRosterPreviewRow[];
  persisted: boolean;
};

export type OperatorHubRosterPreviewInput = {
  rowResolutions?: Record<string, OperatorHubRosterRowResolution>;
};

export type OperatorHubRosterApprovalInput = OperatorHubRosterPreviewInput & {
  approvedSourceIds: string[];
};

export type OperatorHubRosterExecuteInput = OperatorHubRosterPreviewInput & {
  approvedSourceIds: string[];
  confirm: boolean;
};

export function previewOperatorHubRosterImport(
  body: OperatorHubRosterPreviewInput = {},
): Promise<OperatorHubRosterPreview> {
  return apiSend<OperatorHubRosterPreview>(
    "POST",
    "/api/v1/documents/imports/operatorhub-roster/preview",
    body,
  );
}

export function createOperatorHubRosterImportApproval(
  body: OperatorHubRosterApprovalInput,
): Promise<ImportApproval> {
  return apiSend<ImportApproval>(
    "POST",
    "/api/v1/documents/imports/operatorhub-roster/approvals",
    body,
  );
}

export function executeOperatorHubRosterImport(
  approvalId: string,
  body: OperatorHubRosterExecuteInput,
): Promise<ImportRunDetail> {
  return apiSend<ImportRunDetail>(
    "POST",
    `/api/v1/documents/imports/operatorhub-roster/approvals/${approvalId}/execute`,
    body,
  );
}

export function listOperatorHubRosterImportRuns(): Promise<ImportRunList> {
  return apiGet<ImportRunList>("/api/v1/documents/imports/operatorhub-roster/runs");
}

export function getOperatorHubRosterImportRun(runId: string): Promise<ImportRunDetail> {
  return apiGet<ImportRunDetail>(`/api/v1/documents/imports/operatorhub-roster/runs/${runId}`);
}

export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const value = typeof reader.result === "string" ? reader.result : "";
      const encoded = value.split(",")[1];
      if (!encoded) {
        reject(new Error("The file could not be read."));
        return;
      }
      resolve(encoded);
    };
    reader.onerror = () => reject(reader.error ?? new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}

export function uploadReviewRoundSopCopy(
  reviewId: number,
  roundId: number,
  body: {
    fileName: string;
    fileBase64: string;
    confirmedCurrentCopy: boolean;
    userConfirmedRevision?: string | null;
  },
): Promise<ReviewRoundSopCopy> {
  return apiSend<ReviewRoundSopCopy>(
    "POST",
    `/api/v1/documents/reviews/${reviewId}/rounds/${roundId}/sop-copy`,
    body,
  );
}

export function fetchReviewRoundSopCopy(
  reviewId: number,
  roundId: number,
): Promise<ReviewRoundSopCopy> {
  return apiGet<ReviewRoundSopCopy>(
    `/api/v1/documents/reviews/${reviewId}/rounds/${roundId}/sop-copy`,
  );
}
