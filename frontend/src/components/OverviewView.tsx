"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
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
  Layers,
  Server,
} from "lucide-react";

import { api } from "@/lib/api";
import type {
  ErrorsAnalyticsResponse,
  LogItem,
  OverviewResponse,
  ServicesAnalyticsResponse,
  TimeseriesResponse,
} from "@/types/telemetry";
import {
  EmptyState,
  ErrorBanner,
  formatShortTime,
  formatUtcTime,
  KpiCard,
  LoadingBlock,
  StatusBadge,
} from "./ui";

const DIST_COLORS = ["#38bdf8", "#818cf8", "#34d399"];

export function OverviewView({
  service,
  startTime,
  endTime,
  refreshTick,
}: {
  service: string;
  startTime?: string;
  endTime?: string;
  refreshTick: number;
}) {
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

  const distData = [
    { name: "Logs", value: overview.total_logs },
    { name: "Metrics", value: overview.total_metrics },
    { name: "Traces", value: overview.total_traces },
  ].filter((d) => d.value > 0);

  const tsData = (timeseries?.points ?? []).map((p) => ({
    time: formatShortTime(p.bucket),
    logs: p.logs,
    metrics: p.metrics,
    traces: p.traces,
    total: p.total,
    errors: p.errors,
  }));

  const topServices = (services?.items ?? []).slice(0, 8).map((s) => ({
    name: s.service_name.replace("-service", ""),
    events: s.total_events,
    errors: s.error_count,
  }));

  const errTrend = (errors?.trend ?? []).map((t) => ({
    time: formatShortTime(t.bucket),
    errors: t.error_count,
    rate: Number((t.error_rate * 100).toFixed(2)),
  }));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
        <KpiCard
          label="Total Events"
          value={overview.total_events.toLocaleString()}
          sublabel="Raw rows stored"
          accent="sky"
          icon={<Layers className="h-4 w-4" />}
        />
        <KpiCard
          label="Logs"
          value={overview.total_logs.toLocaleString()}
          sublabel={`${overview.unique_logs} unique IDs`}
          accent="sky"
          icon={<FileText className="h-4 w-4" />}
        />
        <KpiCard
          label="Metrics"
          value={overview.total_metrics.toLocaleString()}
          sublabel={`${overview.unique_metrics} unique IDs`}
          accent="violet"
          icon={<Gauge className="h-4 w-4" />}
        />
        <KpiCard
          label="Traces"
          value={overview.total_traces.toLocaleString()}
          sublabel={`${overview.unique_traces} unique IDs`}
          accent="emerald"
          icon={<GitBranch className="h-4 w-4" />}
        />
        <KpiCard
          label="Error Rate"
          value={`${(overview.error_rate * 100).toFixed(2)}%`}
          sublabel={`${overview.error_count} error events`}
          accent={overview.error_rate > 0.1 ? "rose" : "amber"}
          icon={<AlertCircle className="h-4 w-4" />}
        />
        <KpiCard
          label="Active Services"
          value={overview.active_services}
          sublabel="Observed in range"
          accent="emerald"
          icon={<Server className="h-4 w-4" />}
        />
        <KpiCard
          label="Throughput"
          value={`${overview.events_per_second.toFixed(3)}/s`}
          sublabel="Avg across span"
          accent="slate"
          icon={<Activity className="h-4 w-4" />}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="rounded-xl border border-border bg-surface p-5 xl:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">Events Over Time</h3>
              <p className="text-xs text-slate-400">5-minute buckets across logs, metrics, and traces</p>
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              {overview.time_range.latest ? `Latest: ${formatUtcTime(overview.time_range.latest)}` : ""}
            </span>
          </div>
          {tsData.length === 0 ? (
            <EmptyState title="No timeseries buckets" />
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={tsData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f131b",
                      border: "1px solid #222b3a",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Area type="monotone" dataKey="logs" stackId="1" stroke="#38bdf8" fill="#38bdf8" fillOpacity={0.25} />
                  <Area type="monotone" dataKey="metrics" stackId="1" stroke="#818cf8" fill="#818cf8" fillOpacity={0.25} />
                  <Area type="monotone" dataKey="traces" stackId="1" stroke="#34d399" fill="#34d399" fillOpacity={0.25} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-border bg-surface p-5">
          <h3 className="text-sm font-semibold text-slate-100">Event Distribution</h3>
          <p className="mb-4 text-xs text-slate-400">Share by telemetry signal</p>
          {distData.length === 0 ? (
            <EmptyState title="No events" />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={distData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={82}
                    paddingAngle={3}
                  >
                    {distData.map((_, idx) => (
                      <Cell key={idx} fill={DIST_COLORS[idx % DIST_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f131b",
                      border: "1px solid #222b3a",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="mt-2 flex justify-center gap-4 text-xs text-slate-300">
            {distData.map((item, idx) => (
              <div key={item.name} className="flex items-center gap-1.5">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: DIST_COLORS[idx % DIST_COLORS.length] }}
                />
                <span>{item.name}:</span>
                <span className="font-mono text-slate-100">{item.value}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <div className="rounded-xl border border-border bg-surface p-5">
          <h3 className="text-sm font-semibold text-slate-100">Error Trends</h3>
          <p className="mb-4 text-xs text-slate-400">ERROR / CRITICAL log events per 5-minute bucket</p>
          {errTrend.length === 0 ? (
            <EmptyState title="No log trend data" />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={errTrend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f131b",
                      border: "1px solid #222b3a",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="errors" fill="#f43f5e" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-border bg-surface p-5">
          <h3 className="text-sm font-semibold text-slate-100">Top Service Activity</h3>
          <p className="mb-4 text-xs text-slate-400">Total observed events per microservice</p>
          {topServices.length === 0 ? (
            <EmptyState title="No service activity" />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={topServices} layout="vertical" margin={{ left: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" stroke="#64748b" fontSize={11} />
                  <YAxis type="category" dataKey="name" stroke="#94a3b8" fontSize={11} width={110} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f131b",
                      border: "1px solid #222b3a",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="events" fill="#38bdf8" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-100">Recent Log Events</h3>
          <span className="text-xs text-slate-400">Latest {recentLogs.length} from ClickHouse</span>
        </div>
        {recentLogs.length === 0 ? (
          <EmptyState title="No recent log events" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Timestamp</th>
                  <th className="py-2 pr-4">Level</th>
                  <th className="py-2 pr-4">Service</th>
                  <th className="py-2">Message</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {recentLogs.map((log, i) => (
                  <tr key={`${log.event_id}-${i}`} className="hover:bg-panel/60">
                    <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-slate-400">
                      {formatUtcTime(log.timestamp)}
                    </td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge status={log.level} />
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-sky-300">
                      {log.service_name}
                    </td>
                    <td className="py-2.5 text-slate-200">{log.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
