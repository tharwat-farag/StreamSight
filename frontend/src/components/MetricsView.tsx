"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { api } from "@/lib/api";
import type { MetricsResponse } from "@/types/telemetry";
import {
  EmptyState,
  ErrorBanner,
  formatShortTime,
  formatUtcTime,
  LoadingBlock,
} from "./ui";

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

  const chartData = (data?.series ?? []).map((pt) => ({
    time: formatShortTime(pt.bucket),
    avg: pt.avg_value,
    min: pt.min_value,
    max: pt.max_value,
    metric: pt.metric_name,
    service: pt.service_name,
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-surface p-4">
        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Metric
          </label>
          <select
            value={metricName}
            onChange={(e) => {
              setMetricName(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All metrics</option>
            {(data?.available_metrics ?? []).map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Interval
          </label>
          <select
            value={interval}
            onChange={(e) => setInterval(e.target.value)}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="1m">1 minute</option>
            <option value="5m">5 minutes</option>
            <option value="15m">15 minutes</option>
            <option value="1h">1 hour</option>
            <option value="1d">1 day</option>
          </select>
        </div>

        <div className="ml-auto text-xs text-slate-400">
          {data ? `${data.total_events.toLocaleString()} metric observations` : ""}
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
          <div className="rounded-xl border border-border bg-surface p-5">
            <h3 className="text-sm font-semibold text-slate-100">Metric Time Series</h3>
            <p className="mb-4 text-xs text-slate-400">
              Aggregated avg / min / max ({data.interval} buckets)
            </p>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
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
                  <Line type="monotone" dataKey="avg" stroke="#38bdf8" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="max" stroke="#f59e0b" strokeWidth={1.5} dot={false} strokeDasharray="4 2" />
                  <Line type="monotone" dataKey="min" stroke="#34d399" strokeWidth={1.5} dot={false} strokeDasharray="4 2" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-border bg-surface p-5">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">Metric Events</h3>
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="rounded border border-border px-2 py-1 disabled:opacity-40"
                >
                  Prev
                </button>
                <span>Page {page}</span>
                <button
                  type="button"
                  disabled={page * 25 >= data.total_events}
                  onClick={() => setPage((p) => p + 1)}
                  className="rounded border border-border px-2 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-2 pr-4">Timestamp</th>
                    <th className="py-2 pr-4">Service</th>
                    <th className="py-2 pr-4">Metric</th>
                    <th className="py-2 pr-4">Type</th>
                    <th className="py-2 pr-4">Value</th>
                    <th className="py-2">Unit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {data.events.map((ev, idx) => (
                    <tr key={`${ev.event_id}-${idx}`} className="hover:bg-panel/60">
                      <td className="whitespace-nowrap py-2 pr-4 font-mono text-slate-400">
                        {formatUtcTime(ev.timestamp)}
                      </td>
                      <td className="whitespace-nowrap py-2 pr-4 font-mono text-sky-300">
                        {ev.service_name}
                      </td>
                      <td className="py-2 pr-4 font-mono text-slate-200">{ev.metric_name}</td>
                      <td className="py-2 pr-4 text-slate-400">{ev.metric_type}</td>
                      <td className="py-2 pr-4 font-mono font-medium text-emerald-300">
                        {ev.metric_value.toLocaleString()}
                      </td>
                      <td className="py-2 text-slate-400">{ev.unit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
