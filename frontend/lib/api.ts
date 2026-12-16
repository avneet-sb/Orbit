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
    let message = `Request failed (${res.status})`;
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
    throw new ApiError(message, res.status, code);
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
