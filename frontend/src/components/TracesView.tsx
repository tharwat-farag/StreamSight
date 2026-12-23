"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";

import { api } from "@/lib/api";
import type { TraceSpanItem, TracesResponse } from "@/types/telemetry";
import {
  ChartCard,
  EmptyState,
  ErrorBanner,
  formatUtcTime,
  LoadingBlock,
  StatusBadge,
} from "./ui";

export function TracesView({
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
  const [traceIdInput, setTraceIdInput] = useState("");
  const [traceId, setTraceId] = useState("");
  const [status, setStatus] = useState("");
  const [minDuration, setMinDuration] = useState("");
  const [page, setPage] = useState(1);
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(null);
  const [data, setData] = useState<TracesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const parsedMinDuration = minDuration.trim() === "" ? undefined : Number(minDuration);
      const safeMinDuration =
        parsedMinDuration !== undefined && Number.isFinite(parsedMinDuration) && parsedMinDuration >= 0
          ? parsedMinDuration
          : undefined;
      const resp = await api.traces({
        trace_id: traceId || undefined,
        service: service || undefined,
        status: status || undefined,
        min_duration_ms: safeMinDuration,
        start_time: startTime,
        end_time: endTime,
        page,
        page_size: 40,
      });
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load traces");
    } finally {
      setLoading(false);
    }
  }, [traceId, service, status, minDuration, startTime, endTime, page]);

  useEffect(() => {
    setPage(1);
  }, [service, startTime, endTime]);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  const waterfallSpans = useMemo<TraceSpanItem[]>(() => {
    if (!selectedTraceId || !data) return [];
    return data.items
      .filter((s) => s.trace_id === selectedTraceId)
      .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime());
  }, [selectedTraceId, data]);

  useEffect(() => {
    if (selectedTraceId && data && !data.items.some((s) => s.trace_id === selectedTraceId)) {
      setSelectedTraceId(null);
    }
  }, [selectedTraceId, data]);

  const maxDuration = useMemo(() => {
    if (waterfallSpans.length === 0) return 1;
    return Math.max(1, ...waterfallSpans.map((s) => s.duration_ms));
  }, [waterfallSpans]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setTraceId(traceIdInput.trim());
            setPage(1);
          }}
          className="flex min-w-[220px] flex-1 items-center gap-2"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-muted" />
            <input
              type="text"
              aria-label="Lookup exact trace ID"
              value={traceIdInput}
              onChange={(e) => setTraceIdInput(e.target.value)}
              placeholder="Filter by exact trace_id…"
              className="w-full rounded-lg border border-border bg-panel py-1.5 pl-8 pr-3 text-xs font-mono text-ink placeholder:text-muted focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg border border-teal-brand/50 bg-teal-brand/15 px-3 py-1.5 text-xs font-medium text-teal-brand transition-colors hover:bg-teal-brand/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            Lookup
          </button>
        </form>

        <div>
          <label htmlFor="trace-status" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Status
          </label>
          <select
            id="trace-status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="">All</option>
            <option value="OK">OK</option>
            <option value="ERROR">ERROR</option>
          </select>
        </div>

        <div>
          <label htmlFor="trace-duration" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Min Duration (ms)
          </label>
          <input
            id="trace-duration"
            type="number"
            min={0}
            value={minDuration}
            onChange={(e) => {
              setMinDuration(e.target.value);
              setPage(1);
            }}
            placeholder="0"
            className="w-28 rounded-lg border border-border bg-panel px-3 py-1.5 text-xs font-mono text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          />
        </div>
      </div>

      {loading ? (
        <LoadingBlock label="Querying trace spans…" />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No trace spans found" />
      ) : (
        <>
          {selectedTraceId && waterfallSpans.length > 0 ? (
            <ChartCard
              title="Trace Waterfall"
              description={`trace_id=${selectedTraceId} (${waterfallSpans.length} span row(s) on current page)`}
              className="border-teal-brand/40"
              right={
                <button
                  type="button"
                  onClick={() => setSelectedTraceId(null)}
                  className="rounded border border-border bg-panel px-2.5 py-1 text-xs text-ink hover:border-teal-brand/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
                >
                  Close
                </button>
              }
            >
              <div className="space-y-2.5">
                {waterfallSpans.map((sp, i) => {
                  const pct = Math.max(4, Math.min(100, (sp.duration_ms / maxDuration) * 100));
                  const isRoot = !sp.parent_span_id;
                  return (
                    <div
                      key={`${sp.event_id}-${i}`}
                      className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-12 sm:items-center"
                    >
                      <div className="truncate font-mono sm:col-span-4">
                        <span className={isRoot ? "font-semibold text-teal-brand" : "pl-4 text-ink"}>
                          {isRoot ? "● " : "└ "}
                          {sp.service_name}
                        </span>
                        <span className="ml-2 text-muted">{sp.operation_name}</span>
                      </div>
                      <div className="sm:col-span-6">
                        <div className="h-4 w-full overflow-hidden rounded bg-panel">
                          <div
                            className={`h-full rounded ${
                              sp.status === "ERROR"
                                ? "bg-red-500 dark:bg-[#F87171]"
                                : "bg-teal-brand"
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                      <div className="font-mono text-ink sm:col-span-2 sm:text-right">
                        {sp.duration_ms.toFixed(2)} ms
                      </div>
                    </div>
                  );
                })}
              </div>
              <p className="mt-3 text-[11px] text-muted">
                Bar widths reflect stored <code>duration_ms</code> relative to the longest span shown. Indentation uses stored <code>parent_span_id</code> without fabricating relationships.
              </p>
            </ChartCard>
          ) : null}

          <ChartCard
            title={`Trace Spans (${data.total.toLocaleString()})`}
            description="Click any span row to inspect its waterfall timeline."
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
                <span className="font-mono">
                  Page {data.page} / {data.total_pages}
                </span>
                <button
                  type="button"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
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
                    <th className="py-2 pr-4">Trace ID</th>
                    <th className="py-2 pr-4">Service</th>
                    <th className="py-2 pr-4">Operation</th>
                    <th className="py-2 pr-4">Parent Span</th>
                    <th className="py-2 pr-4">Duration</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {data.items.map((sp, idx) => (
                    <tr
                      key={`${sp.event_id}-${idx}`}
                      tabIndex={0}
                      onClick={() => setSelectedTraceId(sp.trace_id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedTraceId(sp.trace_id);
                        }
                      }}
                      className="cursor-pointer transition-colors hover:bg-panel/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal-brand"
                    >
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-muted">
                        {formatUtcTime(sp.timestamp)}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-blue-brand">
                        {sp.trace_id.slice(0, 12)}…
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-teal-brand">
                        {sp.service_name}
                      </td>
                      <td className="py-2.5 pr-4 text-ink">{sp.operation_name}</td>
                      <td className="py-2.5 pr-4 font-mono text-muted">
                        {sp.parent_span_id ? sp.parent_span_id.slice(0, 8) : "root"}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-ink">
                        {sp.duration_ms.toFixed(2)} ms
                      </td>
                      <td className="py-2.5">
                        <StatusBadge status={sp.status} />
                      </td>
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
