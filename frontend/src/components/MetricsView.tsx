"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Info } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { api } from "@/lib/api";
import type { MetricPoint, MetricsResponse } from "@/types/telemetry";
import { useTheme } from "./ThemeProvider";
import {
  ChartCard,
  EmptyState,
  ErrorBanner,
  formatChartTimestamp,
  formatUtcTime,
  LoadingBlock,
} from "./ui";

interface UnitChartPoint {
  label: string;
  bucketUtc: string;
  avg: number;
  min: number;
  max: number;
  metric: string;
  service: string;
  unit: string;
  samples: number;
}

interface UnitGroup {
  unit: string;
  metrics: string[];
  totalSamples: number;
  points: UnitChartPoint[];
  isSparse: boolean;
  hasDuplicateBuckets: boolean;
}

function buildUnitGroups(series: MetricPoint[]): UnitGroup[] {
  const byUnit = new Map<string, MetricPoint[]>();
  for (const pt of series) {
    const unitKey = pt.unit || "unitless";
    const list = byUnit.get(unitKey);
    if (list) list.push(pt);
    else byUnit.set(unitKey, [pt]);
  }

  return Array.from(byUnit.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([unit, rows]) => {
      const daySet = new Set(rows.map((pt) => pt.bucket.slice(0, 10)));
      const showDate = daySet.size > 1;
      const bucketCounts = new Map<string, number>();
      for (const pt of rows) {
        bucketCounts.set(pt.bucket, (bucketCounts.get(pt.bucket) ?? 0) + 1);
      }
      const hasDuplicateBuckets = Array.from(bucketCounts.values()).some((c) => c > 1);
      const metrics = Array.from(new Set(rows.map((pt) => pt.metric_name))).sort();
      const totalSamples = rows.reduce((acc, pt) => acc + pt.sample_count, 0);

      const points: UnitChartPoint[] = rows.map((pt) => {
        const baseTime = formatChartTimestamp(pt.bucket, { showDate });
        return {
          label: hasDuplicateBuckets && metrics.length > 1 ? `${baseTime} · ${pt.metric_name}` : baseTime,
          bucketUtc: formatUtcTime(pt.bucket),
          avg: pt.avg_value,
          min: pt.min_value,
          max: pt.max_value,
          metric: pt.metric_name,
          service: pt.service_name,
          unit: pt.unit,
          samples: pt.sample_count,
        };
      });

      return {
        unit,
        metrics,
        totalSamples,
        points,
        isSparse: points.length <= 3 || totalSamples <= 3,
        hasDuplicateBuckets,
      };
    });
}

export function MetricsView({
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
  const { chart } = useTheme();
  const [metricName, setMetricName] = useState("");
  const [interval, setInterval] = useState("5m");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<MetricsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await api.metrics({
        metric_name: metricName || undefined,
        service: service || undefined,
        start_time: startTime,
        end_time: endTime,
        interval,
        page,
        page_size: 25,
      });
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load metrics");
    } finally {
      setLoading(false);
    }
  }, [metricName, service, startTime, endTime, interval, page]);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  const unitGroups = useMemo(() => buildUnitGroups(data?.series ?? []), [data]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <div>
          <label htmlFor="metric-select" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Metric
          </label>
          <select
            id="metric-select"
            value={metricName}
            onChange={(e) => {
              setMetricName(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="">All metrics (grouped by unit)</option>
            {(data?.available_metrics ?? []).map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="metric-interval" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Interval
          </label>
          <select
            id="metric-interval"
            value={interval}
            onChange={(e) => setInterval(e.target.value)}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="1m">1 minute</option>
            <option value="5m">5 minutes</option>
            <option value="15m">15 minutes</option>
            <option value="1h">1 hour</option>
            <option value="1d">1 day</option>
          </select>
        </div>

        <div className="ml-auto font-mono text-xs text-muted">
          {data
            ? `${data.total_events.toLocaleString()} observations · ${unitGroups.length} unit group${unitGroups.length === 1 ? "" : "s"}`
            : ""}
        </div>
      </div>

      {loading ? (
        <LoadingBlock label="Loading metrics…" />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : !data || data.events.length === 0 ? (
        <EmptyState title="No metrics found" />
      ) : (
        <>
          {!metricName && unitGroups.length > 1 ? (
            <div className="flex items-start gap-2 rounded-xl border border-blue-brand/30 bg-blue-brand/10 p-3 text-xs text-ink">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-brand" />
              <span>
                Metrics are grouped into <strong>{unitGroups.length} separate charts by unit</strong>{" "}
                so incompatible scales (for example <code>percent</code>, <code>ms</code>, and{" "}
                <code>requests</code>) are never plotted on a shared Y-axis. Raw Avg / Min / Max
                values are preserved without normalization.
              </span>
            </div>
          ) : null}

          <div className={unitGroups.length > 1 ? "grid grid-cols-1 gap-5 xl:grid-cols-2" : "space-y-5"}>
            {unitGroups.map((group) => (
              <ChartCard
                key={group.unit}
                title={
                  metricName
                    ? `${metricName} (${group.unit})`
                    : `Unit: ${group.unit}`
                }
                description={`${group.metrics.join(", ")} · ${data.interval} UTC buckets${group.hasDuplicateBuckets && group.metrics.length > 1 ? " · labeled by metric" : ""}`}
                right={
                  <span className="font-mono text-[11px] text-muted">
                    {group.totalSamples} sample{group.totalSamples === 1 ? "" : "s"}
                  </span>
                }
              >
                {group.isSparse ? (
                  <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-ink">
                    <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-[#FBBF24]" />
                    <span>
                      Limited observations ({group.totalSamples} sample
                      {group.totalSamples === 1 ? "" : "s"}, {group.points.length} bucket
                      {group.points.length === 1 ? "" : "s"}). Showing actual points without
                      interpolation.
                    </span>
                  </div>
                ) : null}
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={group.points} margin={{ right: 16, left: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                      <XAxis
                        dataKey="label"
                        stroke={chart.axis}
                        fontSize={11}
                        minTickGap={28}
                        interval="preserveStartEnd"
                      />
                      <YAxis
                        stroke={chart.axis}
                        fontSize={11}
                        width={56}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: chart.tooltipBg,
                          border: `1px solid ${chart.tooltipBorder}`,
                          borderRadius: "8px",
                          fontSize: "12px",
                          color: chart.tooltipText,
                        }}
                        formatter={(value: number | string, name: string) => [
                          `${Number(value).toLocaleString()} ${group.unit}`,
                          name,
                        ]}
                        labelFormatter={(_, payload) => {
                          const row = payload?.[0]?.payload as UnitChartPoint | undefined;
                          if (!row) return "";
                          return `${row.bucketUtc} · ${row.service} · ${row.metric} (${row.samples} sample${row.samples === 1 ? "" : "s"})`;
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: "12px", color: chart.axis }} />
                      <Line
                        type="linear"
                        dataKey="avg"
                        name={`Avg (${group.unit})`}
                        stroke={chart.teal}
                        strokeWidth={group.isSparse ? 0 : 2}
                        strokeOpacity={group.isSparse ? 0 : 1}
                        dot={group.isSparse ? { r: 5, fill: chart.teal, strokeWidth: 0 } : false}
                        activeDot={{ r: 6 }}
                      />
                      <Line
                        type="linear"
                        dataKey="max"
                        name={`Max (${group.unit})`}
                        stroke={chart.blue}
                        strokeWidth={group.isSparse ? 0 : 1.5}
                        strokeDasharray="4 2"
                        dot={group.isSparse ? { r: 4, fill: chart.blue, strokeWidth: 0 } : false}
                        activeDot={{ r: 5 }}
                      />
                      <Line
                        type="linear"
                        dataKey="min"
                        name={`Min (${group.unit})`}
                        stroke={chart.success}
                        strokeWidth={group.isSparse ? 0 : 1.5}
                        strokeDasharray="4 2"
                        dot={group.isSparse ? { r: 4, fill: chart.success, strokeWidth: 0 } : false}
                        activeDot={{ r: 5 }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </ChartCard>
            ))}
          </div>

          <ChartCard
            title="Metric Observations"
            right={
              <div className="flex items-center gap-2 text-xs text-muted">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="rounded border border-border bg-panel px-2.5 py-1 text-ink disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
                >
                  Prev
                </button>
                <span className="font-mono">Page {page}</span>
                <button
                  type="button"
                  disabled={page * 25 >= data.total_events}
                  onClick={() => setPage((p) => p + 1)}
                  className="rounded border border-border bg-panel px-2.5 py-1 text-ink disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
                >
                  Next
                </button>
              </div>
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
                  <tr>
                    <th className="py-2 pr-4">Timestamp</th>
                    <th className="py-2 pr-4">Service</th>
                    <th className="py-2 pr-4">Metric</th>
                    <th className="py-2 pr-4">Type</th>
                    <th className="py-2 pr-4">Value</th>
                    <th className="py-2">Unit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {data.events.map((ev, idx) => (
                    <tr key={`${ev.event_id}-${idx}`} className="transition-colors hover:bg-panel/80">
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-muted">
                        {formatUtcTime(ev.timestamp)}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-teal-brand">
                        {ev.service_name}
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-ink">{ev.metric_name}</td>
                      <td className="py-2.5 pr-4 text-muted">{ev.metric_type}</td>
                      <td className="py-2.5 pr-4 font-mono font-medium text-blue-brand">
                        {ev.metric_value.toLocaleString()}
                      </td>
                      <td className="py-2.5 text-muted">{ev.unit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
}
