"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertCircle,
  FileText,
  Gauge,
  GitBranch,
  Info,
  Layers,
  Server,
} from "lucide-react";

import { api } from "@/lib/api";
import {
  buildProportionalErrorTrend,
  buildProportionalTimeseries,
  type ProportionalTimeseriesDatum,
} from "@/lib/timeseries";
import type {
  ErrorsAnalyticsResponse,
  LogItem,
  OverviewResponse,
  ServicesAnalyticsResponse,
  TimeseriesResponse,
} from "@/types/telemetry";
import { useTheme } from "./ThemeProvider";
import {
  ChartCard,
  EmptyState,
  ErrorBanner,
  formatChartTimestamp,
  formatUtcTime,
  KpiCard,
  LoadingBlock,
  StatusBadge,
} from "./ui";

export function OverviewView({
  service,
  startTime,
  endTime,
  refreshTick,
  isDemoMode = false,
}: {
  service: string;
  startTime?: string;
  endTime?: string;
  refreshTick: number;
  isDemoMode?: boolean;
}) {
  const { chart } = useTheme();
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [timeseries, setTimeseries] = useState<TimeseriesResponse | null>(null);
  const [errors, setErrors] = useState<ErrorsAnalyticsResponse | null>(null);
  const [services, setServices] = useState<ServicesAnalyticsResponse | null>(null);
  const [recentLogs, setRecentLogs] = useState<LogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const common = {
        service: service || undefined,
        start_time: startTime,
        end_time: endTime,
      };
      const [ov, ts, er, sv, lg] = await Promise.all([
        api.overview(common),
        api.timeseries({ ...common, interval: "5m" }),
        api.errors({ ...common, interval: "5m" }),
        api.services({ start_time: startTime, end_time: endTime }),
        api.logs({ ...common, page: 1, page_size: 8 }),
      ]);
      setOverview(ov);
      setTimeseries(ts);
      setErrors(er);
      setServices(sv);
      setRecentLogs(lg.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load overview");
    } finally {
      setLoading(false);
    }
  }, [service, startTime, endTime]);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  if (loading) return <LoadingBlock label="Loading overview telemetry…" />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!overview) return <EmptyState title="No overview data available" />;

  const tooltipStyle = {
    backgroundColor: chart.tooltipBg,
    border: `1px solid ${chart.tooltipBorder}`,
    borderRadius: "8px",
    fontSize: "12px",
    color: chart.tooltipText,
  };

  const distColors = [chart.blue, chart.teal, chart.success];
  const distData = [
    { name: "Logs", value: overview.total_logs },
    { name: "Metrics", value: overview.total_metrics },
    { name: "Traces", value: overview.total_traces },
  ].filter((d) => d.value > 0);

  const tsResult = buildProportionalTimeseries(timeseries?.points ?? [], timeseries?.interval ?? "5m");

  const topServices = (services?.items ?? []).slice(0, 8).map((s) => ({
    name: s.service_name.replace("-service", ""),
    events: s.total_events,
    errors: s.error_count,
  }));

  const errResult = buildProportionalErrorTrend(errors?.trend ?? [], errors?.interval ?? "5m");
  const errPadMs = errResult.observedCount > 0 ? 5 * 60_000 : 0;
  const formatGapDuration = (mins: number) =>
    mins >= 60 ? `${(mins / 60).toFixed(1)}h` : `${mins}m`;

  const spanHours = (() => {
    if (!overview.time_range.earliest || !overview.time_range.latest) return null;
    const ms =
      new Date(overview.time_range.latest).getTime() -
      new Date(overview.time_range.earliest).getTime();
    if (!Number.isFinite(ms) || ms <= 0) return null;
    return ms / 3600_000;
  })();
  const spanLabel =
    spanHours !== null
      ? spanHours >= 1
        ? `${spanHours.toFixed(1)}h span`
        : `${Math.max(1, Math.round(spanHours * 60))}m span`
      : "selected span";

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4">
        <KpiCard
          label="Total Events"
          value={overview.total_events.toLocaleString()}
          sublabel="Stored rows"
          accent="teal"
          icon={<Layers className="h-4 w-4" />}
        />
        <KpiCard
          label="Logs"
          value={overview.total_logs.toLocaleString()}
          sublabel={`${overview.unique_logs} unique`}
          accent="blue"
          icon={<FileText className="h-4 w-4" />}
        />
        <KpiCard
          label="Metrics"
          value={overview.total_metrics.toLocaleString()}
          sublabel={`${overview.unique_metrics} unique`}
          accent="teal"
          icon={<Gauge className="h-4 w-4" />}
        />
        <KpiCard
          label="Traces"
          value={overview.total_traces.toLocaleString()}
          sublabel={`${overview.unique_traces} unique`}
          accent="success"
          icon={<GitBranch className="h-4 w-4" />}
        />
        <KpiCard
          label="Error Rate"
          value={`${(overview.error_rate * 100).toFixed(2)}%`}
          sublabel={`${overview.error_count} error logs & spans`}
          accent={overview.error_rate > 0.1 ? "error" : "warning"}
          icon={<AlertCircle className="h-4 w-4" />}
        />
        <KpiCard
          label="Active Services"
          value={overview.active_services}
          sublabel={isDemoMode ? "Observed in snapshot" : "Observed in range"}
          accent="blue"
          icon={<Server className="h-4 w-4" />}
        />
        <KpiCard
          label="Avg Event Rate"
          value={`${overview.events_per_second.toFixed(4)}/s`}
          sublabel={isDemoMode ? `Avg over ${spanLabel} (snapshot)` : `Avg over ${spanLabel}`}
          accent="neutral"
          icon={<Activity className="h-4 w-4" />}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <ChartCard
          title="Events Over Time"
          description={`${tsResult.observedCount} observed 5-minute UTC bucket${tsResult.observedCount === 1 ? "" : "s"} plotted on a proportional time axis`}
          className="xl:col-span-2"
          right={
            overview.time_range.latest ? (
              <span className="font-mono text-[11px] text-muted">
                Latest: {formatUtcTime(overview.time_range.latest)}
              </span>
            ) : null
          }
        >
          {tsResult.observedCount === 0 ? (
            <EmptyState title="No timeseries buckets" />
          ) : (
            <>
              {tsResult.gapCount > 0 ? (
                <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-ink">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-[#FBBF24]" />
                  <span>
                    Sparse timeline: <strong>{tsResult.missingBucketCount} missing 5m bucket{tsResult.missingBucketCount === 1 ? "" : "s"}</strong>{" "}
                    across {tsResult.gapCount} gap{tsResult.gapCount === 1 ? "" : "s"} (largest:{" "}
                    {formatGapDuration(tsResult.largestGapMinutes)}). Gaps are plotted proportionally and
                    left broken (<code>null</code>, never zero-filled or interpolated).
                  </span>
                </div>
              ) : null}
              <div className="h-64 w-full min-w-0" style={{ height: 256 }}>
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <AreaChart data={tsResult.data} margin={{ right: 16, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                    <XAxis
                      dataKey="ts"
                      type="number"
                      scale="time"
                      domain={[tsResult.minTs, tsResult.maxTs]}
                      tickFormatter={(v: number) =>
                        formatChartTimestamp(new Date(v).toISOString(), { showDate: tsResult.showDate })
                      }
                      stroke={chart.axis}
                      fontSize={11}
                      minTickGap={36}
                    />
                    <YAxis stroke={chart.axis} fontSize={11} />
                    <Tooltip
                      contentStyle={tooltipStyle}
                      labelFormatter={(label) => {
                        const ms = Number(label);
                        return Number.isFinite(ms) ? formatUtcTime(new Date(ms).toISOString()) : String(label);
                      }}
                      formatter={(value, name, item) => {
                        const row = item?.payload as ProportionalTimeseriesDatum | undefined;
                        if (row?.isGap || value === null || value === undefined) {
                          return ["No observation", name];
                        }
                        return [Number(value).toLocaleString(), name];
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px", color: chart.axis }} />
                    <Area
                      type="linear"
                      dataKey="logs"
                      name="Logs"
                      stackId="1"
                      stroke={chart.blue}
                      fill={chart.blue}
                      fillOpacity={0.22}
                      connectNulls={false}
                      isAnimationActive={false}
                      dot={{ r: 2.5, fill: chart.blue, strokeWidth: 0 }}
                    />
                    <Area
                      type="linear"
                      dataKey="metrics"
                      name="Metrics"
                      stackId="1"
                      stroke={chart.teal}
                      fill={chart.teal}
                      fillOpacity={0.22}
                      connectNulls={false}
                      isAnimationActive={false}
                      dot={{ r: 2.5, fill: chart.teal, strokeWidth: 0 }}
                    />
                    <Area
                      type="linear"
                      dataKey="traces"
                      name="Traces"
                      stackId="1"
                      stroke={chart.success}
                      fill={chart.success}
                      fillOpacity={0.22}
                      connectNulls={false}
                      isAnimationActive={false}
                      dot={{ r: 2.5, fill: chart.success, strokeWidth: 0 }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </>
          )}
        </ChartCard>

        <ChartCard title="Event Distribution" description="Share by telemetry signal">
          {distData.length === 0 ? (
            <EmptyState title="No events" />
          ) : (
            <>
              <div className="h-52 w-full min-w-0" style={{ height: 208 }}>
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <PieChart>
                    <Pie
                      data={distData}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={50}
                      outerRadius={80}
                      paddingAngle={3}
                      isAnimationActive={false}
                    >
                      {distData.map((_, idx) => (
                        <Cell key={idx} fill={distColors[idx % distColors.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={tooltipStyle} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-3 flex flex-wrap justify-center gap-4 text-xs text-muted">
                {distData.map((item, idx) => (
                  <div key={item.name} className="flex items-center gap-1.5">
                    <span
                      className="inline-block h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: distColors[idx % distColors.length] }}
                    />
                    <span>{item.name}:</span>
                    <span className="font-mono font-medium text-ink">
                      {item.value.toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </ChartCard>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <ChartCard
          title="Error Trends"
          description="ERROR / CRITICAL log events per 5-minute UTC bucket (proportional time axis)"
        >
          {errResult.observedCount === 0 ? (
            <EmptyState title="No log trend data" />
          ) : (
            <div className="h-56 w-full min-w-0" style={{ height: 224 }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={errResult.data} margin={{ right: 16, left: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                  <XAxis
                    dataKey="ts"
                    type="number"
                    scale="time"
                    domain={[errResult.minTs - errPadMs, errResult.maxTs + errPadMs]}
                    tickFormatter={(v: number) =>
                      formatChartTimestamp(new Date(v).toISOString(), { showDate: errResult.showDate })
                    }
                    stroke={chart.axis}
                    fontSize={11}
                    minTickGap={36}
                  />
                  <YAxis stroke={chart.axis} fontSize={11} allowDecimals={false} />
                  <Tooltip
                    contentStyle={tooltipStyle}
                    labelFormatter={(label) => {
                      const ms = Number(label);
                      return Number.isFinite(ms) ? formatUtcTime(new Date(ms).toISOString()) : String(label);
                    }}
                  />
                  <Bar
                    dataKey="errors"
                    name="Errors"
                    fill={chart.error}
                    barSize={12}
                    radius={[3, 3, 0, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>

        <ChartCard
          title="Service Activity Summary"
          description={
            service
              ? "Top observed microservices (all services in range)"
              : "Top observed microservices by event volume"
          }
        >
          {topServices.length === 0 ? (
            <EmptyState title="No service activity" />
          ) : (
            <div className="h-56 w-full min-w-0" style={{ height: 224 }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={topServices} layout="vertical" margin={{ left: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                  <XAxis type="number" stroke={chart.axis} fontSize={11} />
                  <YAxis type="category" dataKey="name" stroke={chart.axis} fontSize={11} width={110} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Bar
                    dataKey="events"
                    name="Events"
                    fill={chart.teal}
                    radius={[0, 4, 4, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>
      </div>

      <ChartCard
        title="Recent Log Events"
        right={
          <span className="text-xs text-muted">
            Latest {recentLogs.length} from {isDemoMode ? "static demo snapshot" : "ClickHouse"}
          </span>
        }
      >
        {recentLogs.length === 0 ? (
          <EmptyState title="No recent log events" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="py-2 pr-4">Timestamp</th>
                  <th className="py-2 pr-4">Level</th>
                  <th className="py-2 pr-4">Service</th>
                  <th className="py-2">Message</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/70">
                {recentLogs.map((log, i) => (
                  <tr key={`${log.event_id}-${i}`} className="transition-colors hover:bg-panel/80">
                    <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-muted">
                      {formatUtcTime(log.timestamp)}
                    </td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge status={log.level} />
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-teal-brand">
                      {log.service_name}
                    </td>
                    <td className="max-w-xl break-words py-2.5 text-ink">{log.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </ChartCard>
    </div>
  );
}
