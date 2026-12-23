"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Info } from "lucide-react";

import { api } from "@/lib/api";
import type { ServicesAnalyticsResponse } from "@/types/telemetry";
import { ChartCard, EmptyState, ErrorBanner, formatUtcTime, LoadingBlock } from "./ui";

export function ServicesView({
  startTime,
  endTime,
  refreshTick,
  isDemoMode = false,
}: {
  startTime?: string;
  endTime?: string;
  refreshTick: number;
  isDemoMode?: boolean;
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

  const sourceLabel = isDemoMode ? "static demo snapshot" : "ClickHouse";

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-blue-brand/30 bg-blue-brand/10 p-3.5 text-xs text-ink">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-brand" />
        <span>
          This view summarizes <strong>observed telemetry activity</strong> from {sourceLabel}, not live service liveness probes. Receiving events does not guarantee a service is currently online or healthy.
        </span>
      </div>

      <ChartCard
        title={`Observed Microservices (${data.total_services})`}
        description={`Event volume, error rates, and span latency percentiles computed from ${sourceLabel}.`}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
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
            <tbody className="divide-y divide-border/70">
              {data.items.map((svc) => (
                <tr key={svc.service_name} className="transition-colors hover:bg-panel/80">
                  <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-teal-brand">
                    {svc.service_name}
                  </td>
                  <td className="py-2.5 pr-4 text-muted">{svc.region}</td>
                  <td className="py-2.5 pr-4 text-right font-mono font-medium text-ink">
                    {svc.total_events.toLocaleString()}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-muted">
                    {svc.log_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-muted">
                    {svc.metric_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-muted">
                    {svc.trace_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-red-600 dark:text-[#F87171]">
                    {svc.error_count}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-ink">
                    {(svc.error_rate * 100).toFixed(2)}%
                  </td>
                  <td className="whitespace-nowrap py-2.5 pr-4 text-right font-mono text-ink">
                    {svc.avg_latency_ms !== null
                      ? `${svc.avg_latency_ms.toFixed(1)} / ${(svc.p95_latency_ms ?? 0).toFixed(1)} ms`
                      : "—"}
                  </td>
                  <td className="whitespace-nowrap py-2.5 font-mono text-muted">
                    {formatUtcTime(svc.latest_event_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </div>
  );
}
