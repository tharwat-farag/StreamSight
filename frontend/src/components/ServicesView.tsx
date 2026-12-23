"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Info } from "lucide-react";

import { api } from "@/lib/api";
import type { ServicesAnalyticsResponse } from "@/types/telemetry";
import { EmptyState, ErrorBanner, formatUtcTime, LoadingBlock } from "./ui";

export function ServicesView({
  startTime,
  endTime,
  refreshTick,
}: {
  startTime?: string;
  endTime?: string;
  refreshTick: number;
}) {
  const [data, setData] = useState<ServicesAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await api.services({ start_time: startTime, end_time: endTime });
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load services");
    } finally {
      setLoading(false);
    }
  }, [startTime, endTime]);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  if (loading) return <LoadingBlock label="Aggregating service telemetry…" />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data || data.items.length === 0) {
    return <EmptyState title="No observed services in range" />;
  }

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-sky-500/20 bg-sky-500/5 p-3.5 text-xs text-sky-200/90">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          This view summarizes <strong>observed telemetry activity</strong> from ClickHouse, not live service liveness probes. Receiving events does not guarantee a service is currently healthy.
        </span>
      </div>

      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-100">
            Observed Microservices ({data.total_services})
          </h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="py-2 pr-4">Service</th>
                <th className="py-2 pr-4">Region</th>
                <th className="py-2 pr-4 text-right">Events</th>
                <th className="py-2 pr-4 text-right">Logs</th>
                <th className="py-2 pr-4 text-right">Metrics</th>
                <th className="py-2 pr-4 text-right">Traces</th>
                <th className="py-2 pr-4 text-right">Errors</th>
                <th className="py-2 pr-4 text-right">Error Rate</th>
                <th className="py-2 pr-4 text-right">Avg / P95 Latency</th>
                <th className="py-2">Latest Event</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {data.items.map((svc) => (
                <tr key={svc.service_name} className="hover:bg-panel/60">
                  <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-sky-300">
                    {svc.service_name}
                  </td>
                  <td className="py-2.5 pr-4 text-slate-400">{svc.region}</td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-100">
                    {svc.total_events.toLocaleString()}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-400">
                    {svc.log_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-400">
                    {svc.metric_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-400">
                    {svc.trace_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-rose-300">
                    {svc.error_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-200">
                    {(svc.error_rate * 100).toFixed(2)}%
                  </td>
                  <td className="whitespace-nowrap py-2.5 pr-4 text-right font-mono text-slate-300">
                    {svc.avg_latency_ms !== null
                      ? `${svc.avg_latency_ms.toFixed(1)} / ${(svc.p95_latency_ms ?? 0).toFixed(1)} ms`
                      : "—"}
                  </td>
                  <td className="whitespace-nowrap py-2.5 font-mono text-slate-400">
                    {formatUtcTime(svc.latest_event_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
