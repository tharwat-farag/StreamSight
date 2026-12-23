export interface HealthResponse {
  status: "ok" | "degraded";
  api_status: "ok";
  clickhouse_status: "healthy" | "unavailable";
  version: string;
  environment: string;
  checked_at: string;
}

export interface TimeRangeInfo {
  earliest: string | null;
  latest: string | null;
}

export interface OverviewResponse {
  total_events: number;
  total_logs: number;
  total_metrics: number;
  total_traces: number;
  error_count: number;
  error_rate: number;
  active_services: number;
  events_per_second: number;
  time_range: TimeRangeInfo;
  unique_logs: number;
  unique_metrics: number;
  unique_traces: number;
}

export interface LogItem {
  event_id: string;
  timestamp: string;
  service_name: string;
  service_id: string;
  environment: string;
  region: string;
  service_version: string;
  level: string;
  message: string;
  trace_id: string | null;
  span_id: string | null;
  metadata: Record<string, unknown>;
  source_topic: string;
}

export interface LogsResponse {
  items: LogItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface MetricPoint {
  bucket: string;
  service_name: string;
  metric_name: string;
  metric_type: string;
  unit: string;
  avg_value: number;
  min_value: number;
  max_value: number;
  sample_count: number;
}

export interface MetricEventItem {
  event_id: string;
  timestamp: string;
  service_name: string;
  environment: string;
  region: string;
  metric_name: string;
  metric_type: string;
  metric_value: number;
  unit: string;
  labels: Record<string, unknown>;
}

export interface MetricsResponse {
  series: MetricPoint[];
  events: MetricEventItem[];
  available_metrics: string[];
  total_events: number;
  page: number;
  page_size: number;
  interval: string;
}

export interface TraceSpanItem {
  event_id: string;
  timestamp: string;
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  service_name: string;
  environment: string;
  region: string;
  operation_name: string;
  duration_ms: number;
  status: string;
  attributes: Record<string, unknown>;
}

export interface TracesResponse {
  items: TraceSpanItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  waterfall_supported: boolean;
}

export interface ServiceSummaryItem {
  service_name: string;
  environment: string;
  region: string;
  total_events: number;
  log_count: number;
  metric_count: number;
  trace_count: number;
  error_count: number;
  error_rate: number;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  latest_event_at: string | null;
  status_note: string;
}

export interface ServicesAnalyticsResponse {
  items: ServiceSummaryItem[];
  total_services: number;
}

export interface ErrorBreakdownItem {
  service_name: string;
  level: string;
  error_count: number;
}

export interface ErrorTrendPoint {
  bucket: string;
  error_count: number;
  total_logs: number;
  error_rate: number;
}

export interface ErrorsAnalyticsResponse {
  total_errors: number;
  by_service_and_level: ErrorBreakdownItem[];
  trend: ErrorTrendPoint[];
  interval: string;
}

export interface LatencyServiceItem {
  service_name: string;
  span_count: number;
  avg_duration_ms: number;
  p50_duration_ms: number;
  p95_duration_ms: number;
  max_duration_ms: number;
  error_span_count: number;
}

export interface LatencyAnalyticsResponse {
  items: LatencyServiceItem[];
}

export interface TimeseriesPoint {
  bucket: string;
  logs: number;
  metrics: number;
  traces: number;
  total: number;
  errors: number;
}

export interface TimeseriesResponse {
  points: TimeseriesPoint[];
  interval: string;
}

export interface ComponentHealthItem {
  component: string;
  status: "healthy" | "degraded" | "unavailable" | "unknown";
  detail: string;
  latency_ms: number | null;
  checked_at: string;
}

export interface PipelineHealthResponse {
  overall_status: "healthy" | "degraded" | "unknown";
  components: ComponentHealthItem[];
  checked_at: string;
}

export interface TableQualitySummary {
  table: string;
  total_rows: number;
  unique_events: number | null;
  duplicate_rows: number | null;
  earliest: string | null;
  latest: string | null;
}

export interface QualitySummaryResponse {
  source: string;
  tables: TableQualitySummary[];
  total_duplicate_rows: number;
  note: string;
  checked_at: string;
}
