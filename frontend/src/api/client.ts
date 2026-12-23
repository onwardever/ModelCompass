import type {
  DraftHealthCheckRequest,
  HealthCheckList,
  HealthCheckRead,
  HealthMonitorPatch,
  HealthOverview,
  HealthProbeResult,
  HealthStatus,
  HealthSummaryRead,
  ModelProfile,
  ModelProfileCreate,
  ModelProfileList,
  ModelProfileListParams,
  ModelProfilePatch,
  ModelProfileRuntimeConfig,
  ProbeMode,
} from "./types";

const API_BASE = "/model-compass/api/v1/model-profiles";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = body as { code?: string; message?: string } | null;
    throw new ApiError(
      response.status,
      error?.code ?? "HTTP_ERROR",
      error?.message ?? `请求失败（${response.status}）`,
    );
  }
  return body as T;
}

function query(params: object): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const value = search.toString();
  return value ? `?${value}` : "";
}

export const api = {
  listModelProfiles: (params: ModelProfileListParams = {}) =>
    request<ModelProfileList>(`${API_BASE}${query(params)}`),
  getModelProfile: (id: string) => request<ModelProfile>(`${API_BASE}/${id}`),
  createModelProfile: (payload: ModelProfileCreate, idempotencyKey?: string) =>
    request<ModelProfile>(API_BASE, {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  updateModelProfile: (id: string, payload: ModelProfilePatch, revision?: number) =>
    request<ModelProfile>(`${API_BASE}/${id}`, {
      method: "PATCH",
      headers: revision === undefined ? undefined : { "If-Match": `"${revision}"` },
      body: JSON.stringify(payload),
    }),
  deleteModelProfile: (id: string, revision?: number) =>
    request<void>(`${API_BASE}/${id}`, {
      method: "DELETE",
      headers: revision === undefined ? undefined : { "If-Match": `"${revision}"` },
    }),
  getModelProfileRuntimeConfig: (id: string) =>
    request<ModelProfileRuntimeConfig>(`${API_BASE}/${id}/runtime-config`),
  testModelProfileDraft: (payload: DraftHealthCheckRequest) =>
    request<HealthProbeResult>(`${API_BASE}/health-checks`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getModelHealthOverview: () => request<HealthOverview>(`${API_BASE}/health-summary`),
  getModelProfileHealth: (id: string) => request<HealthSummaryRead>(`${API_BASE}/${id}/health`),
  updateModelHealthMonitor: (id: string, payload: HealthMonitorPatch, healthRevision: number) =>
    request<HealthSummaryRead>(`${API_BASE}/${id}/health-monitor`, {
      method: "PATCH",
      headers: { "If-Match": `"${healthRevision}"` },
      body: JSON.stringify(payload),
    }),
  runModelProfileHealthCheck: (id: string, mode: ProbeMode = "model") =>
    request<HealthCheckRead>(`${API_BASE}/${id}/health-checks`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),
  listModelProfileHealthChecks: (
    id: string,
    params: { page?: number; page_size?: number; status?: HealthStatus } = {},
  ) => request<HealthCheckList>(`${API_BASE}/${id}/health-checks${query(params)}`),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "操作失败，请重试";
}
