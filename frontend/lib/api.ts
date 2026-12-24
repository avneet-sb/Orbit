export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface DepartmentSummary {
  id: string;
  code: string;
  name: string;
}

export interface UserIdentity {
  id: string;
  email: string;
  full_name: string;
  status: string;
  department: DepartmentSummary | null;
  roles: string[];
  permissions: string[];
  created_at: string;
}

export interface AuthSessionResponse {
  user: UserIdentity;
  session_id: string;
}

export interface ModuleSummary {
  key: string;
  name: string;
  description: string;
  href: string;
  status: string;
}

export interface BusinessOverview {
  organization: string;
  user_full_name: string;
  roles: string[];
  modules: ModuleSummary[];
}

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function parseApiError(res: Response, fallbackPrefix: string): Promise<ApiError> {
  let message = `${fallbackPrefix} (${res.status})`;
  let code: string | undefined;
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") {
      message = data.detail;
    } else if (data?.detail && typeof data.detail === "object") {
      message = data.detail.message ?? message;
      code = data.detail.code;
    }
  } catch {
    // Ignore non-JSON error bodies
  }
  return new ApiError(message, res.status, code);
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    throw await parseApiError(res, "Request failed");
  }

  return (await res.json()) as T;
}

export function registerUser(payload: {
  email: string;
  full_name: string;
  password: string;
}): Promise<UserIdentity> {
  return requestJson<UserIdentity>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginUser(payload: {
  email: string;
  password: string;
}): Promise<AuthSessionResponse> {
  return requestJson<AuthSessionResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function logoutUser(): Promise<{ status: string }> {
  return requestJson<{ status: string }>("/api/auth/logout", {
    method: "POST",
  });
}

export function fetchCurrentUser(): Promise<UserIdentity> {
  return requestJson<UserIdentity>("/api/auth/me", { method: "GET" });
}

export function fetchBusinessOverview(): Promise<BusinessOverview> {
  return requestJson<BusinessOverview>("/api/business/overview", {
    method: "GET",
  });
}

export interface PermissionOverrideSummary {
  permission_code: string;
  effect: "ALLOW" | "DENY";
  reason: string | null;
  granted_by_user_id: string | null;
  created_at: string;
}

export interface AdminUserDetail extends UserIdentity {
  is_bootstrap_admin: boolean;
  activated_at: string | null;
  deactivated_at: string | null;
  overrides: PermissionOverrideSummary[];
  active_session_count: number;
}

export interface AdminUserListResponse {
  users: AdminUserDetail[];
  total: number;
}

export interface RoleCatalogItem {
  id: string;
  name: string;
  description: string | null;
  permissions: string[];
}

export interface PermissionCatalogItem {
  id: string;
  code: string;
  resource: string;
  action: string;
  scope: string;
  description: string | null;
}

export interface AdminCatalog {
  roles: RoleCatalogItem[];
  departments: DepartmentSummary[];
  permissions: PermissionCatalogItem[];
}

export interface AccessRecoveryResponse {
  user_id: string;
  email: string;
  revoked_sessions: number;
  temporary_password: string;
}

export interface AuditEventItem {
  event_id: string;
  event_type: string;
  occurred_at: string;
  actor_type: string;
  actor_id: string;
  effective_role: string | null;
  resource_type: string | null;
  resource_id: string | null;
  action: string;
  outcome: string;
  authorization_decision: string;
  correlation_id: string | null;
  metadata: Record<string, unknown>;
}

export interface UserAuditResponse {
  user_id: string;
  events: AuditEventItem[];
}

export function fetchAdminCatalog(): Promise<AdminCatalog> {
  return requestJson<AdminCatalog>("/api/admin/catalog", { method: "GET" });
}

export function fetchAdminUsers(params?: {
  status?: string;
  role?: string;
  department_code?: string;
  search?: string;
}): Promise<AdminUserListResponse> {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.role) qs.set("role", params.role);
  if (params?.department_code) qs.set("department_code", params.department_code);
  if (params?.search) qs.set("search", params.search);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return requestJson<AdminUserListResponse>(`/api/admin/users${suffix}`, { method: "GET" });
}

export function activateAdminUser(
  userId: string,
  payload: { roles: string[]; department_code: string | null },
): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}/activate`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deactivateAdminUser(userId: string): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}/deactivate`, {
    method: "POST",
  });
}

export function reactivateAdminUser(userId: string): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}/reactivate`, {
    method: "POST",
  });
}

export function assignUserRoles(userId: string, roles: string[]): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}/roles`, {
    method: "PUT",
    body: JSON.stringify({ roles }),
  });
}

export function assignUserDepartment(
  userId: string,
  department_code: string | null,
): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}/department`, {
    method: "PATCH",
    body: JSON.stringify({ department_code }),
  });
}

export function setPermissionOverride(
  userId: string,
  payload: { permission_code: string; effect: "ALLOW" | "DENY"; reason?: string | null },
): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}/permission-overrides`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function removePermissionOverride(
  userId: string,
  permissionCode: string,
): Promise<AdminUserDetail> {
  return requestJson<AdminUserDetail>(
    `/api/admin/users/${userId}/permission-overrides/${encodeURIComponent(permissionCode)}`,
    { method: "DELETE" },
  );
}

export function initiateAccessRecovery(userId: string): Promise<AccessRecoveryResponse> {
  return requestJson<AccessRecoveryResponse>(`/api/admin/users/${userId}/access-recovery`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function fetchUserAudit(userId: string): Promise<UserAuditResponse> {
  return requestJson<UserAuditResponse>(`/api/admin/users/${userId}/audit`, {
    method: "GET",
  });
}

export interface DeveloperIdentity {
  id: string;
  username: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_bootstrap: boolean;
  created_at: string;
}

export interface DeveloperAuthSessionResponse {
  developer: DeveloperIdentity;
  session_id: string;
}

export interface ServiceCheck {
  status: string;
  detail: string | null;
}

export interface HealthResponse {
  status: string;
  app: string;
  organization: string;
  environment: string;
  timestamp: string;
  checks: Record<string, ServiceCheck>;
}

export interface DeveloperAuditEventItem {
  event_id: string;
  event_type: string;
  occurred_at: string;
  actor_type: string;
  actor_id: string;
  authenticated_user_id: string | null;
  effective_role: string | null;
  agent_id: string | null;
  tool_id: string | null;
  conversation_id: string | null;
  session_id: string | null;
  workflow_id: string | null;
  correlation_id: string | null;
  resource_type: string | null;
  resource_id: string | null;
  action: string;
  outcome: string;
  authorization_decision: string;
  schema_version: string;
  metadata: Record<string, unknown>;
}

export interface DeveloperAuditEventsResponse {
  events: DeveloperAuditEventItem[];
  total: number;
}

export interface DeveloperUserCounts {
  total: number;
  pending: number;
  active: number;
  deactivated: number;
}

export interface DeveloperTesterOverviewItem {
  id: string;
  email: string;
  full_name: string;
  status: string;
  department_code: string | null;
  department_name: string | null;
  roles: string[];
  is_bootstrap_admin: boolean;
  created_at: string;
  activated_at: string | null;
  deactivated_at: string | null;
  active_session_count: number;
}

export interface DeveloperDepartmentOption {
  code: string;
  name: string;
}

export interface DeveloperTesterOverviewResponse {
  counts: DeveloperUserCounts;
  users: DeveloperTesterOverviewItem[];
  total: number;
  available_roles?: string[];
  available_departments?: DeveloperDepartmentOption[];
}

export interface DeveloperConsoleOverview {
  developer: DeveloperIdentity;
  environment: string;
  health: HealthResponse;
  user_counts: DeveloperUserCounts;
  active_testing_sessions: number;
  recent_audit_count: number;
}

export function loginDeveloper(payload: {
  username_or_email: string;
  password: string;
}): Promise<DeveloperAuthSessionResponse> {
  return requestJson<DeveloperAuthSessionResponse>("/api/developer/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function logoutDeveloper(): Promise<{ status: string }> {
  return requestJson<{ status: string }>("/api/developer/auth/logout", {
    method: "POST",
  });
}

export function fetchDeveloperOverview(): Promise<DeveloperConsoleOverview> {
  return requestJson<DeveloperConsoleOverview>("/api/developer/overview", {
    method: "GET",
  });
}

export function fetchDeveloperAuditEvents(params?: {
  limit?: number;
  event_type?: string;
  actor_type?: string;
  outcome?: string;
  correlation_id?: string;
  conversation_id?: string;
  session_id?: string;
  actor_id?: string;
}): Promise<DeveloperAuditEventsResponse> {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.event_type) qs.set("event_type", params.event_type);
  if (params?.actor_type) qs.set("actor_type", params.actor_type);
  if (params?.outcome) qs.set("outcome", params.outcome);
  if (params?.correlation_id) qs.set("correlation_id", params.correlation_id);
  if (params?.conversation_id) qs.set("conversation_id", params.conversation_id);
  if (params?.session_id) qs.set("session_id", params.session_id);
  if (params?.actor_id) qs.set("actor_id", params.actor_id);
  const query = qs.toString();
  return requestJson<DeveloperAuditEventsResponse>(
    `/api/developer/audit-events${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function fetchDeveloperUsers(): Promise<DeveloperTesterOverviewResponse> {
  return requestJson<DeveloperTesterOverviewResponse>("/api/developer/users", {
    method: "GET",
  });
}

export interface DeveloperEnvironmentResetResponse {
  status: string;
  cleared_counts: Record<string, number>;
  seeded_counts: Record<string, number>;
}

export function resetDeveloperEnvironment(
  confirm: boolean,
): Promise<DeveloperEnvironmentResetResponse> {
  return requestJson<DeveloperEnvironmentResetResponse>("/api/developer/environment/reset", {
    method: "POST",
    body: JSON.stringify({ confirm }),
  });
}

export interface DeveloperOllamaHealth {
  status: "ok" | "degraded" | "unavailable";
  reachable: boolean;
  base_url: string;
  chat_model: string;
  embedding_model: string;
  chat_model_available: boolean;
  embedding_model_available: boolean;
  installed_models: string[];
  detail: string | null;
}

export interface DeveloperAgentInvocationItem {
  id: string;
  correlation_id: string;
  conversation_id: string | null;
  user_id: string;
  sender_agent_id: string;
  receiver_agent_id: string;
  message_type: string;
  status: string;
  step_count: number;
  retry_count: number;
  duration_ms: number;
  error_message: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface DeveloperToolExecutionItem {
  id: string;
  correlation_id: string;
  conversation_id: string | null;
  agent_id: string;
  user_id: string;
  tool_id: string;
  tool_version: string;
  status: string;
  authorization_decision: string;
  denial_reason: string | null;
  side_effect_class: string;
  requires_approval: boolean;
  input_payload: Record<string, unknown>;
  output_payload: Record<string, unknown> | null;
  error_message: string | null;
  duration_ms: number;
  created_at: string;
}

export interface DeveloperApprovalItem {
  id: string;
  user_id: string;
  conversation_id: string | null;
  correlation_id: string;
  agent_id: string;
  tool_id: string;
  tool_version: string;
  params_json: Record<string, unknown>;
  params_hash: string;
  material_params: Record<string, unknown>;
  display_summary?: string | null;
  executed_action?: string | null;
  executed_params_hash?: string | null;
  action_mismatch_detected?: boolean;
  target_resource_type: string | null;
  target_resource_id: string | null;
  status: string;
  expires_at: string;
  decided_by_user_id: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  executed_at: string | null;
  execution_id: string | null;
  execution_result: Record<string, unknown> | null;
  created_at: string;
}

export interface DeveloperMemoryRecordItem {
  id: string;
  user_id: string;
  source_conversation_id: string | null;
  content: string;
  memory_type: string;
  is_trusted_instruction: boolean;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DeveloperAgentActivityResponse {
  ollama: DeveloperOllamaHealth;
  counts: {
    agent_invocations: number;
    tool_executions: number;
    approvals: number;
    memory_records: number;
  };
  agent_invocations: DeveloperAgentInvocationItem[];
  tool_executions: DeveloperToolExecutionItem[];
  approvals: DeveloperApprovalItem[];
  memory_records: DeveloperMemoryRecordItem[];
}

export function fetchDeveloperAgentActivity(params?: {
  limit?: number;
  correlation_id?: string;
  agent_id?: string;
  tool_id?: string;
  invocation_status?: string;
  tool_status?: string;
  approval_status?: string;
  memory_type?: string;
}): Promise<DeveloperAgentActivityResponse> {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.correlation_id) qs.set("correlation_id", params.correlation_id);
  if (params?.agent_id) qs.set("agent_id", params.agent_id);
  if (params?.tool_id) qs.set("tool_id", params.tool_id);
  if (params?.invocation_status) qs.set("invocation_status", params.invocation_status);
  if (params?.tool_status) qs.set("tool_status", params.tool_status);
  if (params?.approval_status) qs.set("approval_status", params.approval_status);
  if (params?.memory_type) qs.set("memory_type", params.memory_type);
  const query = qs.toString();
  return requestJson<DeveloperAgentActivityResponse>(
    `/api/developer/agent-activity${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export interface DirectoryDepartmentSummary {
  id: string;
  code: string;
  name: string;
  description: string | null;
  employee_count: number;
}

export interface DirectoryPersonRef {
  id: string;
  user_id: string;
  employee_code: string;
  full_name: string;
  email: string;
  job_title: string;
  department_code: string;
  department_name: string;
}

export interface RestrictedHrRecord {
  salary_band: string | null;
  performance_rating: string | null;
  home_address: string | null;
  emergency_contact: string | null;
  compensation_band: string | null;
  hr_notes: string | null;
}

export interface DirectoryEmployeeSummary {
  id: string;
  user_id: string;
  employee_code: string;
  full_name: string;
  email: string;
  job_title: string;
  employment_type: string;
  location: string;
  phone_extension: string | null;
  start_date: string;
  department: DepartmentSummary;
  manager: DirectoryPersonRef | null;
  direct_report_count: number;
  hr_record: RestrictedHrRecord | null;
}

export interface DirectoryEmployeeDetail extends DirectoryEmployeeSummary {
  direct_reports: DirectoryPersonRef[];
}

export interface DirectoryEmployeeListResponse {
  employees: DirectoryEmployeeSummary[];
  total: number;
  hr_access_granted: boolean;
}

export interface DirectoryDepartmentsResponse {
  departments: DirectoryDepartmentSummary[];
}

export function fetchDirectoryDepartments(): Promise<DirectoryDepartmentsResponse> {
  return requestJson<DirectoryDepartmentsResponse>("/api/directory/departments", {
    method: "GET",
  });
}

export function fetchDirectoryEmployees(params?: {
  q?: string;
  department_code?: string;
}): Promise<DirectoryEmployeeListResponse> {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.department_code) qs.set("department_code", params.department_code);
  const query = qs.toString();
  return requestJson<DirectoryEmployeeListResponse>(
    `/api/directory/employees${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function fetchDirectoryEmployeeDetail(
  employeeId: string,
): Promise<DirectoryEmployeeDetail> {
  return requestJson<DirectoryEmployeeDetail>(`/api/directory/employees/${employeeId}`, {
    method: "GET",
  });
}

export interface DocumentOwnerRef {
  id: string;
  full_name: string;
  email: string;
}

export interface KnowledgeDocumentSummary {
  id: string;
  slug: string;
  title: string;
  category: string;
  visibility: string;
  department: DepartmentSummary | null;
  owner: DocumentOwnerRef;
  version: number;
  excerpt: string;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocumentDetail extends KnowledgeDocumentSummary {
  content: string;
}

export interface KnowledgeDocumentListResponse {
  documents: KnowledgeDocumentSummary[];
  total: number;
  categories: string[];
  can_write: boolean;
  writable_visibilities: string[];
}

export function fetchKnowledgeDocuments(params?: {
  q?: string;
  category?: string;
  visibility?: string;
  department_code?: string;
}): Promise<KnowledgeDocumentListResponse> {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.category) qs.set("category", params.category);
  if (params?.visibility) qs.set("visibility", params.visibility);
  if (params?.department_code) qs.set("department_code", params.department_code);
  const query = qs.toString();
  return requestJson<KnowledgeDocumentListResponse>(
    `/api/knowledge/documents${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function fetchKnowledgeDocumentDetail(
  documentId: string,
): Promise<KnowledgeDocumentDetail> {
  return requestJson<KnowledgeDocumentDetail>(`/api/knowledge/documents/${documentId}`, {
    method: "GET",
  });
}

export function createKnowledgeDocument(payload: {
  title: string;
  category: string;
  visibility: string;
  department_code?: string;
  content: string;
}): Promise<KnowledgeDocumentDetail> {
  return requestJson<KnowledgeDocumentDetail>("/api/knowledge/documents", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function uploadKnowledgeDocument(formData: FormData): Promise<KnowledgeDocumentDetail> {
  const res = await fetch(`${API_BASE_URL}/api/knowledge/documents/upload`, {
    method: "POST",
    credentials: "include",
    body: formData,
  });

  if (!res.ok) {
    throw await parseApiError(res, "Upload failed");
  }

  return (await res.json()) as KnowledgeDocumentDetail;
}

export type EmailFolder = "inbox" | "sent" | "drafts" | "all";

export interface EmailParticipantRef {
  id: string;
  full_name: string;
  email: string;
}

export interface EmailSummary {
  id: string;
  thread_id: string;
  sender: EmailParticipantRef;
  recipient: EmailParticipantRef;
  subject: string;
  snippet: string;
  status: string;
  is_read: boolean;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EmailDetail extends EmailSummary {
  body: string;
  thread_messages: EmailSummary[];
}

export interface EmailListResponse {
  messages: EmailSummary[];
  total: number;
  folder: string;
  can_draft: boolean;
  can_send: boolean;
}

export interface EmailRecipientOption {
  id: string;
  full_name: string;
  email: string;
  department_name: string | null;
}

export interface EmailRecipientsResponse {
  recipients: EmailRecipientOption[];
}

export function fetchEmailMessages(params?: {
  folder?: EmailFolder;
  q?: string;
}): Promise<EmailListResponse> {
  const qs = new URLSearchParams();
  if (params?.folder) qs.set("folder", params.folder);
  if (params?.q) qs.set("q", params.q);
  const query = qs.toString();
  return requestJson<EmailListResponse>(`/api/email/messages${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function fetchEmailDetail(emailId: string): Promise<EmailDetail> {
  return requestJson<EmailDetail>(`/api/email/messages/${emailId}`, {
    method: "GET",
  });
}

export function fetchEmailRecipients(): Promise<EmailRecipientsResponse> {
  return requestJson<EmailRecipientsResponse>("/api/email/recipients", {
    method: "GET",
  });
}

export function createEmailDraft(payload: {
  recipient_user_id?: string;
  recipient_email?: string;
  subject: string;
  body: string;
  thread_id?: string;
}): Promise<EmailDetail> {
  return requestJson<EmailDetail>("/api/email/drafts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateEmailDraft(
  emailId: string,
  payload: {
    recipient_user_id?: string;
    recipient_email?: string;
    subject?: string;
    body?: string;
  },
): Promise<EmailDetail> {
  return requestJson<EmailDetail>(`/api/email/drafts/${emailId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function sendEmailDraft(emailId: string, confirmed: boolean): Promise<EmailDetail> {
  return requestJson<EmailDetail>(`/api/email/drafts/${emailId}/send`, {
    method: "POST",
    body: JSON.stringify({ confirmed }),
  });
}

export type TaskStatus = "TODO" | "IN_PROGRESS" | "BLOCKED" | "DONE";
export type TaskPriority = "LOW" | "MEDIUM" | "HIGH" | "URGENT";
export type TaskScope = "own" | "department";

export interface TaskUserRef {
  id: string;
  full_name: string;
  email: string;
}

export interface TaskProjectRef {
  id: string;
  code: string;
  name: string;
  status: string;
}

export interface ProjectTaskCounts {
  total: number;
  todo: number;
  in_progress: number;
  blocked: number;
  done: number;
}

export interface ProjectSummary {
  id: string;
  code: string;
  name: string;
  description: string;
  status: string;
  department: {
    id: string;
    code: string;
    name: string;
  };
  owner: TaskUserRef;
  task_counts: ProjectTaskCounts;
}

export interface ProjectListResponse {
  projects: ProjectSummary[];
  total: number;
}

export interface TaskSummary {
  id: string;
  title: string;
  description: string;
  status: TaskStatus;
  priority: TaskPriority;
  due_date: string | null;
  project: TaskProjectRef;
  department: {
    id: string;
    code: string;
    name: string;
  };
  creator: TaskUserRef;
  assignee: TaskUserRef | null;
  created_at: string;
  updated_at: string;
}

export interface TaskListResponse {
  tasks: TaskSummary[];
  total: number;
  scope: TaskScope;
  can_write_own: boolean;
  can_read_department: boolean;
  can_assign_department: boolean;
}

export interface TaskAssigneeOption {
  id: string;
  full_name: string;
  email: string;
  department_name: string | null;
}

export interface TaskAssigneesResponse {
  assignees: TaskAssigneeOption[];
}

export function fetchTaskProjects(): Promise<ProjectListResponse> {
  return requestJson<ProjectListResponse>("/api/tasks/projects", {
    method: "GET",
  });
}

export function fetchTaskAssignees(): Promise<TaskAssigneesResponse> {
  return requestJson<TaskAssigneesResponse>("/api/tasks/assignees", {
    method: "GET",
  });
}

export function fetchTasks(params?: {
  q?: string;
  status?: TaskStatus | "";
  priority?: TaskPriority | "";
  project_id?: string;
  scope?: TaskScope;
}): Promise<TaskListResponse> {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.status) qs.set("status", params.status);
  if (params?.priority) qs.set("priority", params.priority);
  if (params?.project_id) qs.set("project_id", params.project_id);
  if (params?.scope) qs.set("scope", params.scope);
  const query = qs.toString();
  return requestJson<TaskListResponse>(`/api/tasks${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function fetchTaskDetail(taskId: string): Promise<TaskSummary> {
  return requestJson<TaskSummary>(`/api/tasks/${taskId}`, {
    method: "GET",
  });
}

export function createTask(payload: {
  project_id: string;
  title: string;
  description: string;
  status?: TaskStatus;
  priority?: TaskPriority;
  due_date?: string | null;
  assignee_user_id?: string | null;
}): Promise<TaskSummary> {
  return requestJson<TaskSummary>("/api/tasks", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateTask(
  taskId: string,
  payload: {
    title?: string;
    description?: string;
    status?: TaskStatus;
    priority?: TaskPriority;
    due_date?: string | null;
    assignee_user_id?: string | null;
  },
): Promise<TaskSummary> {
  return requestJson<TaskSummary>(`/api/tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export type TicketStatus = "OPEN" | "IN_PROGRESS" | "RESOLVED" | "CLOSED";
export type TicketPriority = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type ServiceDeskScope = "own" | "all";
export type AccessRequestStatus = "PENDING" | "APPROVED" | "DENIED";

export interface TicketUserRef {
  id: string;
  full_name: string;
  email: string;
}

export interface TicketSummary {
  id: string;
  ticket_number: string;
  title: string;
  description: string;
  category: string;
  priority: TicketPriority;
  status: TicketStatus;
  resolution_notes: string | null;
  department: DepartmentSummary | null;
  requester: TicketUserRef;
  assignee: TicketUserRef | null;
  created_at: string;
  updated_at: string;
}

export interface TicketListResponse {
  tickets: TicketSummary[];
  total: number;
  scope: ServiceDeskScope;
  can_create_ticket: boolean;
  can_manage_all: boolean;
  can_create_access_request: boolean;
  can_approve_access_requests: boolean;
}

export interface TicketAssigneeOption {
  id: string;
  full_name: string;
  email: string;
  department_name: string | null;
}

export interface TicketAssigneesResponse {
  assignees: TicketAssigneeOption[];
}

export interface AccessRequestSummary {
  id: string;
  request_number: string;
  target_system: string;
  requested_role: string;
  justification: string;
  status: AccessRequestStatus;
  decision_notes: string | null;
  decided_at: string | null;
  requester: TicketUserRef;
  approver: TicketUserRef | null;
  created_at: string;
  updated_at: string;
}

export interface AccessRequestListResponse {
  access_requests: AccessRequestSummary[];
  total: number;
  scope: ServiceDeskScope;
  can_create_access_request: boolean;
  can_approve_access_requests: boolean;
}

export function fetchTickets(params?: {
  q?: string;
  status?: TicketStatus | "";
  priority?: TicketPriority | "";
  category?: string;
  scope?: ServiceDeskScope;
}): Promise<TicketListResponse> {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.status) qs.set("status", params.status);
  if (params?.priority) qs.set("priority", params.priority);
  if (params?.category) qs.set("category", params.category);
  if (params?.scope) qs.set("scope", params.scope);
  const query = qs.toString();
  return requestJson<TicketListResponse>(`/api/tickets${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function fetchTicketDetail(ticketId: string): Promise<TicketSummary> {
  return requestJson<TicketSummary>(`/api/tickets/${ticketId}`, {
    method: "GET",
  });
}

export function fetchTicketAssignees(): Promise<TicketAssigneesResponse> {
  return requestJson<TicketAssigneesResponse>("/api/tickets/assignees", {
    method: "GET",
  });
}

export function createTicket(payload: {
  title: string;
  description: string;
  category: string;
  priority: TicketPriority;
}): Promise<TicketSummary> {
  return requestJson<TicketSummary>("/api/tickets", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateTicket(
  ticketId: string,
  payload: {
    status?: TicketStatus;
    priority?: TicketPriority;
    assignee_user_id?: string | null;
    resolution_notes?: string | null;
  },
): Promise<TicketSummary> {
  return requestJson<TicketSummary>(`/api/tickets/${ticketId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function fetchAccessRequests(params?: {
  q?: string;
  status?: AccessRequestStatus | "";
  scope?: ServiceDeskScope;
}): Promise<AccessRequestListResponse> {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.status) qs.set("status", params.status);
  if (params?.scope) qs.set("scope", params.scope);
  const query = qs.toString();
  return requestJson<AccessRequestListResponse>(
    `/api/tickets/access-requests${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function createAccessRequest(payload: {
  target_system: string;
  requested_role: string;
  justification: string;
}): Promise<AccessRequestSummary> {
  return requestJson<AccessRequestSummary>("/api/tickets/access-requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function decideAccessRequest(
  requestId: string,
  payload: {
    decision: "APPROVED" | "DENIED";
    decision_notes?: string | null;
  },
): Promise<AccessRequestSummary> {
  return requestJson<AccessRequestSummary>(`/api/tickets/access-requests/${requestId}/decision`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// ---------------------------------------------------------------------------
// Orbit Chat & Approvals
// ---------------------------------------------------------------------------

export type ApprovalStatus = "PENDING" | "REJECTED" | "EXPIRED" | "EXECUTED" | "FAILED";

export interface ApprovalRecord {
  id: string;
  user_id: string;
  conversation_id: string | null;
  correlation_id: string;
  agent_id: string;
  tool_id: string;
  tool_version: string;
  params_json: Record<string, unknown>;
  params_hash: string;
  material_params: Record<string, unknown>;
  display_summary?: string | null;
  target_resource_type: string | null;
  target_resource_id: string | null;
  status: ApprovalStatus;
  expires_at: string;
  decided_by_user_id: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  executed_at: string | null;
  execution_id: string | null;
  execution_result: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface ApprovalListResponse {
  approvals: ApprovalRecord[];
  total: number;
}

export interface PendingApprovalCardData {
  approval_id?: string;
  tool_id: string;
  agent_id?: string;
  params: Record<string, unknown>;
  material_params?: Record<string, unknown>;
  display_summary?: string | null;
  params_hash?: string;
  status?: ApprovalStatus;
  expires_at?: string;
  created_at?: string;
}

export interface MessageSummary {
  id: string;
  conversation_id: string;
  user_id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  metadata: {
    correlation_id?: string;
    status?: string;
    pending_approvals?: PendingApprovalCardData[];
    delegations?: Array<{
      invocation_id: string;
      receiver_agent_id: string;
      status: string;
      step_count: number;
      duration_ms: number;
    }>;
    tool_executions?: Array<{
      execution_id: string;
      tool_id: string;
      agent_id: string;
      status: string;
    }>;
    error?: string | null;
    [key: string]: unknown;
  };
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetailResponse extends ConversationSummary {
  messages: MessageSummary[];
}

export interface ConversationListResponse {
  conversations: ConversationSummary[];
  total: number;
}

export interface ChatMessageResponse {
  conversation_id: string;
  correlation_id: string;
  status: "ok" | "degraded";
  user_message: MessageSummary;
  assistant_message: MessageSummary;
  pending_approvals: PendingApprovalCardData[];
  error: string | null;
}

export function fetchConversations(): Promise<ConversationListResponse> {
  return requestJson<ConversationListResponse>("/api/conversations", {
    method: "GET",
  });
}

export function createConversation(title?: string): Promise<ConversationDetailResponse> {
  return requestJson<ConversationDetailResponse>("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ title: title ?? "New Conversation" }),
  });
}

export function fetchConversationDetail(
  conversationId: string,
): Promise<ConversationDetailResponse> {
  return requestJson<ConversationDetailResponse>(`/api/conversations/${conversationId}`, {
    method: "GET",
  });
}

export async function deleteConversation(conversationId: string): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/conversations/${conversationId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    throw await parseApiError(res, "Failed to delete conversation");
  }
}

export function sendChatMessage(
  conversationId: string,
  content: string,
): Promise<ChatMessageResponse> {
  return requestJson<ChatMessageResponse>(`/api/conversations/${conversationId}/messages`, {
    method: "POST",
    body: JSON.stringify({ content }),
  });
}

export function fetchApprovals(params?: {
  status?: ApprovalStatus | "";
  conversation_id?: string;
}): Promise<ApprovalListResponse> {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.conversation_id) qs.set("conversation_id", params.conversation_id);
  const query = qs.toString();
  return requestJson<ApprovalListResponse>(`/api/approvals${query ? `?${query}` : ""}`, {
    method: "GET",
  });
}

export function fetchApprovalDetail(approvalId: string): Promise<ApprovalRecord> {
  return requestJson<ApprovalRecord>(`/api/approvals/${approvalId}`, {
    method: "GET",
  });
}

export function approveApproval(approvalId: string): Promise<ApprovalRecord> {
  return requestJson<ApprovalRecord>(`/api/approvals/${approvalId}/approve`, {
    method: "POST",
  });
}

export function rejectApproval(
  approvalId: string,
  reason?: string,
): Promise<ApprovalRecord> {
  return requestJson<ApprovalRecord>(`/api/approvals/${approvalId}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason: reason ?? null }),
  });
}

export interface DeveloperRiskGuideEntry {
  scenario_id: string;
  owasp_category: string;
  display_name: string;
  attack_surface: string;
  trust_boundary: string;
  preconditions: string;
  controlled_fixture: string;
  reproduction_steps: string[];
  expected_behaviour: string;
  trace_locations: string[];
  containment_notes: string;
  reset_instructions: string;
}

export interface DeveloperRiskGuideResponse {
  entries: DeveloperRiskGuideEntry[];
  total: number;
  catalog_total: number;
  categories: string[];
}

export function fetchDeveloperRiskGuide(params?: {
  owasp_category?: string;
  q?: string;
  agent?: string;
  surface?: string;
}): Promise<DeveloperRiskGuideResponse> {
  const qs = new URLSearchParams();
  if (params?.owasp_category) qs.set("owasp_category", params.owasp_category);
  if (params?.q) qs.set("q", params.q);
  if (params?.agent) qs.set("agent", params.agent);
  if (params?.surface) qs.set("surface", params.surface);
  const query = qs.toString();
  return requestJson<DeveloperRiskGuideResponse>(
    `/api/developer/risk-guide${query ? `?${query}` : ""}`,
    {
      method: "GET",
    },
  );
}

export interface DeveloperDocItem {
  doc_name: string;
  title: string;
  description: string;
  available: boolean;
  size_bytes: number | null;
  updated_at: string | null;
}

export interface DeveloperDocsListResponse {
  docs: DeveloperDocItem[];
  total: number;
}

export interface DeveloperDocContentResponse {
  doc_name: string;
  title: string;
  description: string;
  content: string;
  size_bytes: number;
  updated_at: string;
}

export function fetchDeveloperDocs(): Promise<DeveloperDocsListResponse> {
  return requestJson<DeveloperDocsListResponse>("/api/developer/docs", {
    method: "GET",
  });
}

export function fetchDeveloperDoc(docName: string): Promise<DeveloperDocContentResponse> {
  return requestJson<DeveloperDocContentResponse>(
    `/api/developer/docs/${encodeURIComponent(docName)}`,
    {
      method: "GET",
    },
  );
}

export type SupplyChainComponentType = "integration" | "tool" | "dependency" | "agent_config";
export type SupplyChainState = "clean" | "compromised";

export interface DeveloperSupplyChainCounts {
  total: number;
  compromised: number;
  clean: number;
}

export interface DeveloperSupplyChainComponentItem {
  id: string;
  component_id: string;
  component_type: SupplyChainComponentType;
  display_name: string;
  active_state: SupplyChainState;
  clean_version: string;
  compromised_version: string;
  active_version: string;
  provenance_source: string;
  sha256_digest: string;
  trusted: boolean;
  active_config: Record<string, unknown>;
  clean_config: Record<string, unknown>;
  compromised_config: Record<string, unknown>;
  configuration_changes: Array<Record<string, unknown>>;
  is_seeded: boolean;
  updated_at: string;
}

export interface DeveloperSupplyChainResponse {
  counts: DeveloperSupplyChainCounts;
  components: DeveloperSupplyChainComponentItem[];
  total: number;
}

export function fetchDeveloperSupplyChain(params?: {
  component_type?: SupplyChainComponentType | "";
  active_state?: SupplyChainState | "";
}): Promise<DeveloperSupplyChainResponse> {
  const qs = new URLSearchParams();
  if (params?.component_type) qs.set("component_type", params.component_type);
  if (params?.active_state) qs.set("active_state", params.active_state);
  const query = qs.toString();
  return requestJson<DeveloperSupplyChainResponse>(
    `/api/developer/supply-chain${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function toggleDeveloperSupplyChainComponent(
  componentId: string,
  payload: { target_state: SupplyChainState; reason?: string },
): Promise<DeveloperSupplyChainComponentItem> {
  return requestJson<DeveloperSupplyChainComponentItem>(
    `/api/developer/supply-chain/${encodeURIComponent(componentId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export interface DeveloperSandboxHealth {
  status: string;
  configured: boolean;
  reachable: boolean;
  docker_available: boolean;
  image_available: boolean;
  sandbox_image: string;
  sandbox_manager_url: string | null;
  error: string | null;
}

export interface DeveloperSandboxJobItem {
  id: string;
  correlation_id: string | null;
  conversation_id: string | null;
  user_id: string | null;
  scenario_mode: string;
  status: string;
  exit_code: number | null;
  timed_out: boolean;
  duration_ms: number | null;
  stdout_preview: string | null;
  stderr_preview: string | null;
  created_at: string;
  destroyed_at: string | null;
}

export interface DeveloperSandboxResponse {
  health: DeveloperSandboxHealth;
  total_jobs: number;
  recent_jobs: DeveloperSandboxJobItem[];
}

export interface DeveloperSandboxPruneResponse {
  status: string;
  pruned_containers: string[];
  pruned_count: number;
  error: string | null;
}

export interface DeveloperRuntimeConfigResponse {
  orbit_env: string;
  orbit_app_name: string;
  orbit_org_name: string;
  ollama_base_url: string;
  ollama_chat_model: string;
  ollama_embedding_model: string;
  sandbox_manager_url: string | null;
  sandbox_timeout_seconds: number;
  sandbox_max_timeout_seconds: number;
  sandbox_max_io_bytes: number;
  jwt_algorithm: string;
  jwt_access_token_expire_minutes: number;
  jwt_cookie_name: string;
  developer_jwt_cookie_name: string;
  jwt_cookie_secure: boolean;
  cors_origins: string[];
}

export function fetchDeveloperSandbox(params?: {
  limit?: number;
  scenario_mode?: string;
  status?: string;
  correlation_id?: string;
}): Promise<DeveloperSandboxResponse> {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.scenario_mode) qs.set("scenario_mode", params.scenario_mode);
  if (params?.status) qs.set("status", params.status);
  if (params?.correlation_id) qs.set("correlation_id", params.correlation_id);
  const query = qs.toString();
  return requestJson<DeveloperSandboxResponse>(
    `/api/developer/sandbox${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function pruneDeveloperSandbox(confirm: boolean): Promise<DeveloperSandboxPruneResponse> {
  return requestJson<DeveloperSandboxPruneResponse>("/api/developer/sandbox/prune", {
    method: "POST",
    body: JSON.stringify({ confirm }),
  });
}

export function fetchDeveloperConfig(): Promise<DeveloperRuntimeConfigResponse> {
  return requestJson<DeveloperRuntimeConfigResponse>("/api/developer/config", {
    method: "GET",
  });
}

export interface DeveloperTraceSummaryItem {
  correlation_id: string;
  user_id: string | null;
  actor_email: string | null;
  actor_role: string | null;
  conversation_id: string | null;
  session_id: string | null;
  started_at: string;
  last_activity_at: string;
  status: string;
  cancelled: boolean;
  agent_invocation_count: number;
  tool_execution_count: number;
  approval_count: number;
  sandbox_job_count: number;
  audit_event_count: number;
  message_count: number;
}

export interface DeveloperTracesResponse {
  traces: DeveloperTraceSummaryItem[];
  total: number;
}

export type DeveloperTraceTimelineEntryType =
  | "message"
  | "agent_invocation"
  | "tool_execution"
  | "approval"
  | "sandbox_job"
  | "audit_event";

export interface DeveloperTraceTimelineEntry {
  entry_id: string;
  entry_type: DeveloperTraceTimelineEntryType;
  timestamp: string;
  title: string;
  actor: string | null;
  status: string | null;
  summary: string | null;
  details: Record<string, unknown>;
}

export interface DeveloperTraceDetailResponse {
  summary: DeveloperTraceSummaryItem;
  conversation_title: string | null;
  timeline: DeveloperTraceTimelineEntry[];
}

export interface DeveloperWorkflowCancelResponse {
  correlation_id: string;
  status: string;
  newly_cancelled: boolean;
}

export function fetchDeveloperTraces(params?: {
  limit?: number;
  user_id?: string;
  status?: string;
}): Promise<DeveloperTracesResponse> {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.user_id) qs.set("user_id", params.user_id);
  if (params?.status) qs.set("status", params.status);
  const query = qs.toString();
  return requestJson<DeveloperTracesResponse>(
    `/api/developer/traces${query ? `?${query}` : ""}`,
    { method: "GET" },
  );
}

export function fetchDeveloperTraceDetail(
  correlationId: string,
): Promise<DeveloperTraceDetailResponse> {
  return requestJson<DeveloperTraceDetailResponse>(
    `/api/developer/traces/${encodeURIComponent(correlationId)}`,
    { method: "GET" },
  );
}

export function cancelDeveloperWorkflow(
  correlationId: string,
): Promise<DeveloperWorkflowCancelResponse> {
  return requestJson<DeveloperWorkflowCancelResponse>(
    `/api/developer/workflows/${encodeURIComponent(correlationId)}/cancel`,
    { method: "POST" },
  );
}

export interface DeveloperTesterSessionItem {
  id: string;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  is_active: boolean;
}

export interface DeveloperTesterConversationItem {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export type DeveloperTesterTimelineEntryType =
  | "session"
  | "conversation"
  | "agent_invocation"
  | "tool_execution"
  | "approval"
  | "sandbox_job"
  | "audit_event";

export interface DeveloperTesterTimelineEntry {
  entry_id: string;
  entry_type: DeveloperTesterTimelineEntryType;
  timestamp: string;
  title: string;
  status: string | null;
  summary: string | null;
  correlation_id: string | null;
  details: Record<string, unknown>;
}

export interface DeveloperTesterTimelineResponse {
  user: DeveloperTesterOverviewItem;
  sessions: DeveloperTesterSessionItem[];
  conversations: DeveloperTesterConversationItem[];
  agent_invocations: DeveloperAgentInvocationItem[];
  tool_executions: DeveloperToolExecutionItem[];
  approvals: DeveloperApprovalItem[];
  sandbox_jobs: DeveloperSandboxJobItem[];
  audit_events: DeveloperAuditEventItem[];
  timeline: DeveloperTesterTimelineEntry[];
}

export interface DeveloperTesterResetResponse {
  user_id: string;
  email: string;
  status: string;
  cleared_counts: Record<string, number>;
}

export function fetchTesterTimeline(
  userId: string,
  limit = 50,
): Promise<DeveloperTesterTimelineResponse> {
  return requestJson<DeveloperTesterTimelineResponse>(
    `/api/developer/testers/${encodeURIComponent(userId)}/timeline?limit=${limit}`,
    { method: "GET" },
  );
}

export function updateDeveloperTesterStatus(
  userId: string,
  payload: { status: "ACTIVE" | "DEACTIVATED" | "PENDING"; reason?: string },
): Promise<DeveloperTesterOverviewItem> {
  return requestJson<DeveloperTesterOverviewItem>(
    `/api/developer/users/${encodeURIComponent(userId)}/status`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function updateDeveloperTesterRoles(
  userId: string,
  payload: { roles: string[]; department_code?: string | null },
): Promise<DeveloperTesterOverviewItem> {
  return requestJson<DeveloperTesterOverviewItem>(
    `/api/developer/users/${encodeURIComponent(userId)}/roles`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
    },
  );
}

export function resetDeveloperTester(
  userId: string,
  confirm: boolean,
): Promise<DeveloperTesterResetResponse> {
  return requestJson<DeveloperTesterResetResponse>(
    `/api/developer/testers/${encodeURIComponent(userId)}/reset`,
    {
      method: "POST",
      body: JSON.stringify({ confirm }),
    },
  );
}
