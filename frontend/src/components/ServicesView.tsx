"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Info, Search } from "lucide-react";

import { api } from "@/lib/api";
import type { ServicesAnalyticsResponse } from "@/types/telemetry";
import { ChartCard, EmptyState, ErrorBanner, formatUtcTime, LoadingBlock } from "./ui";

type ServiceSortKey = "total_events" | "error_rate" | "p95_latency_ms" | "service_name";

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
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<ServiceSortKey>("total_events");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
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

  const filteredItems = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    const list = q
      ? data.items.filter(
          (svc) =>
            svc.service_name.toLowerCase().includes(q) ||
            svc.region.toLowerCase().includes(q),
        )
      : [...data.items];
    const dir = sortDir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      if (sortBy === "service_name") return a.service_name.localeCompare(b.service_name) * dir;
      const av = a[sortBy] ?? -1;
      const bv = b[sortBy] ?? -1;
      return (av - bv) * dir;
    });
    return list;
  }, [data, search, sortBy, sortDir]);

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

      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-muted" />
          <input
            type="text"
            aria-label="Filter services by name or region"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by service name or region…"
            className="w-full rounded-lg border border-border bg-panel py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-muted focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          />
        </div>
        <div>
          <label htmlFor="svc-sort-by" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Sort By
          </label>
          <select
            id="svc-sort-by"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as ServiceSortKey)}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="total_events">Events</option>
            <option value="error_rate">Error Rate</option>
            <option value="p95_latency_ms">P95 Latency</option>
            <option value="service_name">Service Name</option>
          </select>
        </div>
        <div>
          <label htmlFor="svc-sort-dir" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Order
          </label>
          <select
            id="svc-sort-dir"
            value={sortDir}
            onChange={(e) => setSortDir(e.target.value as "asc" | "desc")}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="desc">High / Z–A</option>
            <option value="asc">Low / A–Z</option>
          </select>
        </div>
      </div>

      <ChartCard
        title={`Observed Microservices (${filteredItems.length} of ${data.total_services})`}
        description={`Event volume, error rates, and span latency percentiles computed from ${sourceLabel}.`}
      >
        {filteredItems.length === 0 ? (
          <EmptyState title="No services match your filter" />
        ) : (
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
              {filteredItems.map((svc) => (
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
        )}
      </ChartCard>
    </div>
  );
}
