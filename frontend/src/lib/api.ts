import type {
  ErrorsAnalyticsResponse,
  HealthResponse,
  LatencyAnalyticsResponse,
  LogsResponse,
  MetricsResponse,
  OverviewResponse,
  PipelineHealthResponse,
  QualitySummaryResponse,
  ServicesAnalyticsResponse,
  TimeseriesResponse,
  TracesResponse,
} from "@/types/telemetry";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function fetchJson<T>(
  path: string,
  params?: Record<string, string | number | undefined | null>,
): Promise<T> {
  const url = new URL(`${API_BASE_URL}${path}`);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && String(value).trim() !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  const resp = await fetch(url.toString(), {
    cache: "no-store",
    headers: { Accept: "application/json" },
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

export const api = {
  overview: (params?: { service?: string; start_time?: string; end_time?: string }) =>
    fetchJson<OverviewResponse>("/api/v1/analytics/overview", params),
  timeseries: (params?: {
    service?: string;
    start_time?: string;
    end_time?: string;
    interval?: string;
  }) => fetchJson<TimeseriesResponse>("/api/v1/analytics/timeseries", params),
  errors: (params?: {
    service?: string;
    start_time?: string;
    end_time?: string;
    interval?: string;
  }) => fetchJson<ErrorsAnalyticsResponse>("/api/v1/analytics/errors", params),
  latency: (params?: { service?: string; start_time?: string; end_time?: string }) =>
    fetchJson<LatencyAnalyticsResponse>("/api/v1/analytics/latency", params),
  services: (params?: { start_time?: string; end_time?: string }) =>
    fetchJson<ServicesAnalyticsResponse>("/api/v1/analytics/services", params),
  logs: (params?: {
    service?: string;
    level?: string;
    search?: string;
    start_time?: string;
    end_time?: string;
    sort_by?: string;
    sort_dir?: string;
    page?: number;
    page_size?: number;
  }) => fetchJson<LogsResponse>("/api/v1/logs", params),
  metrics: (params?: {
    metric_name?: string;
    service?: string;
    start_time?: string;
    end_time?: string;
    interval?: string;
    page?: number;
    page_size?: number;
  }) => fetchJson<MetricsResponse>("/api/v1/metrics", params),
  traces: (params?: {
    trace_id?: string;
    service?: string;
    status?: string;
    min_duration_ms?: number;
    max_duration_ms?: number;
    start_time?: string;
    end_time?: string;
    sort_by?: string;
    sort_dir?: string;
    page?: number;
    page_size?: number;
  }) => fetchJson<TracesResponse>("/api/v1/traces", params),
  health: () => fetchJson<HealthResponse>("/health"),
  pipelineHealth: () => fetchJson<PipelineHealthResponse>("/api/v1/pipeline/health"),
  qualitySummary: () => fetchJson<QualitySummaryResponse>("/api/v1/quality/summary"),
};
