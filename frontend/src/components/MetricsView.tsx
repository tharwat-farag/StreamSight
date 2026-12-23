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

interface BucketMeta {
  min: number;
  max: number;
  samples: number;
  weightedSum: number;
  services: Set<string>;
}

interface ChartDatum {
  bucketIso: string;
  label: string;
  bucketUtc: string;
  [seriesKey: string]: string | number | Record<string, { min: number; max: number; samples: number; services: string[] }>;
}

interface UnitGroup {
  unit: string;
  metrics: string[];
  totalSamples: number;
  bucketCount: number;
  multiMetric: boolean;
  isSparse: boolean;
  sparseMetrics: string[];
  chartData: ChartDatum[];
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
      const metrics = Array.from(new Set(rows.map((pt) => pt.metric_name))).sort();
      const multiMetric = metrics.length > 1;
      const daySet = new Set(rows.map((pt) => pt.bucket.slice(0, 10)));
      const showDate = daySet.size > 1;

      // Aggregate per (bucket, metric_name) so duplicate service rows share one chronological point.
      const byBucket = new Map<string, Map<string, BucketMeta>>();
      const metricBucketCounts = new Map<string, number>();

      for (const pt of rows) {
        let metricMap = byBucket.get(pt.bucket);
        if (!metricMap) {
          metricMap = new Map<string, BucketMeta>();
          byBucket.set(pt.bucket, metricMap);
        }
        const existing = metricMap.get(pt.metric_name);
        if (existing) {
          existing.min = Math.min(existing.min, pt.min_value);
          existing.max = Math.max(existing.max, pt.max_value);
          existing.samples += pt.sample_count;
          existing.weightedSum += pt.avg_value * pt.sample_count;
          existing.services.add(pt.service_name);
        } else {
          metricMap.set(pt.metric_name, {
            min: pt.min_value,
            max: pt.max_value,
            samples: pt.sample_count,
            weightedSum: pt.avg_value * pt.sample_count,
            services: new Set([pt.service_name]),
          });
        }
      }

      const sortedBuckets = Array.from(byBucket.keys()).sort(
        (a, b) => new Date(a).getTime() - new Date(b).getTime(),
      );

      let totalSamples = 0;
      const chartData: ChartDatum[] = sortedBuckets.map((bucketIso) => {
        const metricMap = byBucket.get(bucketIso)!;
        const metaObj: Record<string, { min: number; max: number; samples: number; services: string[] }> = {};
        const datum: ChartDatum = {
          bucketIso,
          label: formatChartTimestamp(bucketIso, { showDate }),
          bucketUtc: formatUtcTime(bucketIso),
          __meta: metaObj,
        };

        for (const [mName, agg] of metricMap.entries()) {
          const avg = agg.samples > 0 ? Number((agg.weightedSum / agg.samples).toFixed(4)) : 0;
          totalSamples += agg.samples;
          metricBucketCounts.set(mName, (metricBucketCounts.get(mName) ?? 0) + 1);
          metaObj[mName] = {
            min: Number(agg.min.toFixed(4)),
            max: Number(agg.max.toFixed(4)),
            samples: agg.samples,
            services: Array.from(agg.services).sort(),
          };
          if (multiMetric) {
            datum[mName] = avg;
          } else {
            datum.avg = avg;
            datum.min = Number(agg.min.toFixed(4));
            datum.max = Number(agg.max.toFixed(4));
          }
        }
        return datum;
      });

      const sparseMetrics = metrics.filter((m) => (metricBucketCounts.get(m) ?? 0) <= 2);

      return {
        unit,
        metrics,
        totalSamples,
        bucketCount: sortedBuckets.length,
        multiMetric,
        isSparse: sortedBuckets.length <= 2 || totalSamples <= 2,
        sparseMetrics,
        chartData,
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
    setPage(1);
  }, [service, startTime, endTime]);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  const unitGroups = useMemo(() => buildUnitGroups(data?.series ?? []), [data]);
  const seriesColors = [chart.teal, chart.blue, chart.success, chart.warning, chart.error];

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
            onChange={(e) => {
              setInterval(e.target.value);
              setPage(1);
            }}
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
                so incompatible scales are never plotted on a shared Y-axis. Within multi-metric
                groups, each metric is rendered as its own independent series (never connected to
                another metric). Raw values are preserved without normalization.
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
                description={
                  group.multiMetric
                    ? `${group.metrics.length} independent metric series (avg per ${data.interval} UTC bucket)`
                    : `${group.metrics[0]} · Avg / Min / Max per ${data.interval} UTC bucket`
                }
                right={
                  <span className="font-mono text-[11px] text-muted">
                    {group.totalSamples} sample{group.totalSamples === 1 ? "" : "s"} ·{" "}
                    {group.bucketCount} bucket{group.bucketCount === 1 ? "" : "s"}
                  </span>
                }
              >
                {group.isSparse || (group.multiMetric && group.sparseMetrics.length > 0) ? (
                  <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-ink">
                    <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-[#FBBF24]" />
                    <span>
                      {group.isSparse
                        ? `Limited observations (${group.totalSamples} sample${group.totalSamples === 1 ? "" : "s"}, ${group.bucketCount} bucket${group.bucketCount === 1 ? "" : "s"}). Points show actual values without interpolation.`
                        : `Sparse series: ${group.sparseMetrics.join(", ")} (≤2 buckets). Gaps are intentionally left unconnected.`}
                    </span>
                  </div>
                ) : null}
                <div className="h-64 w-full min-w-0" style={{ height: 256 }}>
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <LineChart data={group.chartData} margin={{ right: 16, left: 4 }}>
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
                        formatter={(
                          value: number | string,
                          name: string,
                          item: { payload?: ChartDatum; dataKey?: string | number },
                        ) => {
                          const metaMap = item?.payload?.__meta as Record<string, { min: number; max: number; samples: number; services: string[] }> | undefined;
                          const lookupKey = group.multiMetric ? String(item?.dataKey ?? "") : group.metrics[0];
                          const meta = metaMap?.[lookupKey];
                          const base = `${Number(value).toLocaleString()} ${group.unit}`;
                          if (group.multiMetric && meta) {
                            return [`${base} (min ${meta.min}, max ${meta.max}, n=${meta.samples})`, name];
                          }
                          return [base, name];
                        }}
                        labelFormatter={(_, payload) => {
                          const row = payload?.[0]?.payload as ChartDatum | undefined;
                          if (!row) return "";
                          return `${row.bucketUtc} (${group.unit})`;
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: "12px", color: chart.axis }} />
                      {group.multiMetric
                        ? group.metrics.map((mName, idx) => (
                            <Line
                              key={mName}
                              type="linear"
                              dataKey={mName}
                              name={`${mName} (${group.unit})`}
                              stroke={seriesColors[idx % seriesColors.length]}
                              strokeWidth={group.sparseMetrics.includes(mName) ? 0 : 2}
                              connectNulls={false}
                              isAnimationActive={false}
                              dot={{
                                r: group.sparseMetrics.includes(mName) ? 5 : 3,
                                fill: seriesColors[idx % seriesColors.length],
                                strokeWidth: 0,
                              }}
                              activeDot={{ r: 6 }}
                            />
                          ))
                        : [
                            // Render as a flat array (not a React Fragment) because Recharts 2.15 + React 19
                            // drops <Line> children wrapped inside <>...</>.
                            <Line
                              key="max"
                              type="linear"
                              dataKey="max"
                              name={`Max (${group.unit})`}
                              stroke={chart.blue}
                              strokeWidth={group.isSparse ? 0 : 1.5}
                              strokeDasharray="4 2"
                              connectNulls={false}
                              isAnimationActive={false}
                              dot={{ r: group.isSparse ? 4 : 2.5, fill: chart.blue, strokeWidth: 0 }}
                              activeDot={{ r: 5 }}
                            />,
                            <Line
                              key="min"
                              type="linear"
                              dataKey="min"
                              name={`Min (${group.unit})`}
                              stroke={chart.success}
                              strokeWidth={group.isSparse ? 0 : 1.5}
                              strokeDasharray="4 2"
                              connectNulls={false}
                              isAnimationActive={false}
                              dot={{ r: group.isSparse ? 4 : 2.5, fill: chart.success, strokeWidth: 0 }}
                              activeDot={{ r: 5 }}
                            />,
                            <Line
                              key="avg"
                              type="linear"
                              dataKey="avg"
                              name={`Avg (${group.unit})`}
                              stroke={chart.teal}
                              strokeWidth={group.isSparse ? 0 : 2}
                              connectNulls={false}
                              isAnimationActive={false}
                              dot={{ r: group.isSparse ? 5 : 3, fill: chart.teal, strokeWidth: 0 }}
                              activeDot={{ r: 6 }}
                            />,
                          ]}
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
