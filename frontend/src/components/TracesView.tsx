"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";

import { api } from "@/lib/api";
import type { TraceSpanItem, TracesResponse } from "@/types/telemetry";
import {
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
      const resp = await api.traces({
        trace_id: traceId || undefined,
        service: service || undefined,
        status: status || undefined,
        min_duration_ms: minDuration ? Number(minDuration) : undefined,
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
    void load();
  }, [load, refreshTick]);

  const waterfallSpans = useMemo<TraceSpanItem[]>(() => {
    if (!selectedTraceId || !data) return [];
    return data.items
      .filter((s) => s.trace_id === selectedTraceId)
      .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime());
  }, [selectedTraceId, data]);

  const maxDuration = useMemo(() => {
    if (waterfallSpans.length === 0) return 1;
    return Math.max(1, ...waterfallSpans.map((s) => s.duration_ms));
  }, [waterfallSpans]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-border bg-surface p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setTraceId(traceIdInput.trim());
            setPage(1);
          }}
          className="flex min-w-[240px] flex-1 items-center gap-2"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={traceIdInput}
              onChange={(e) => setTraceIdInput(e.target.value)}
              placeholder="Filter by exact trace_id…"
              className="w-full rounded-lg border border-border bg-panel py-1.5 pl-8 pr-3 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/25"
          >
            Lookup
          </button>
        </form>

        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Status
          </label>
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All</option>
            <option value="OK">OK</option>
            <option value="ERROR">ERROR</option>
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Min Duration (ms)
          </label>
          <input
            type="number"
            min={0}
            value={minDuration}
            onChange={(e) => {
              setMinDuration(e.target.value);
              setPage(1);
            }}
            placeholder="0"
            className="w-28 rounded-lg border border-border bg-panel px-3 py-1.5 text-xs font-mono text-slate-100 focus:border-sky-500 focus:outline-none"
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
            <div className="rounded-xl border border-sky-500/30 bg-surface p-5">
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-slate-100">
                    Trace Waterfall
                  </h3>
                  <p className="font-mono text-[11px] text-sky-300">
                    trace_id={selectedTraceId} ({waterfallSpans.length} span row(s) on current page)
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedTraceId(null)}
                  className="rounded border border-border px-2 py-1 text-xs text-slate-300 hover:bg-panel"
                >
                  Close
                </button>
              </div>
              <div className="space-y-2">
                {waterfallSpans.map((sp, i) => {
                  const pct = Math.max(4, Math.min(100, (sp.duration_ms / maxDuration) * 100));
                  const isRoot = !sp.parent_span_id;
                  return (
                    <div
                      key={`${sp.event_id}-${i}`}
                      className="grid grid-cols-12 items-center gap-3 text-xs"
                    >
                      <div className="col-span-4 truncate font-mono text-slate-200">
                        <span className={isRoot ? "font-semibold text-sky-300" : "pl-4 text-slate-300"}>
                          {isRoot ? "● " : "└ "}
                          {sp.service_name}
                        </span>
                        <span className="ml-2 text-slate-500">{sp.operation_name}</span>
                      </div>
                      <div className="col-span-6">
                        <div className="h-4 w-full overflow-hidden rounded bg-panel">
                          <div
                            className={`h-full rounded ${
                              sp.status === "ERROR" ? "bg-rose-500/70" : "bg-sky-500/70"
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                      <div className="col-span-2 text-right font-mono text-slate-300">
                        {sp.duration_ms.toFixed(2)} ms
                      </div>
                    </div>
                  );
                })}
              </div>
              <p className="mt-3 text-[11px] text-slate-500">
                Bar widths reflect stored <code className="text-slate-400">duration_ms</code> relative to the longest span in this view. Parent-child indentation uses stored <code className="text-slate-400">parent_span_id</code> without fabricating relationships.
              </p>
            </div>
          ) : null}

          <div className="rounded-xl border border-border bg-surface p-5">
            <div className="mb-3 flex items-center justify-between text-xs text-slate-400">
              <span>
                Showing {data.items.length} of {data.total.toLocaleString()} spans (click a row to view waterfall)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="rounded border border-border px-2 py-1 disabled:opacity-40"
                >
                  Prev
                </button>
                <span>
                  Page {data.page} / {data.total_pages}
                </span>
                <button
                  type="button"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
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
                    <th className="py-2 pr-4">Trace ID</th>
                    <th className="py-2 pr-4">Service</th>
                    <th className="py-2 pr-4">Operation</th>
                    <th className="py-2 pr-4">Parent Span</th>
                    <th className="py-2 pr-4">Duration</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {data.items.map((sp, idx) => (
                    <tr
                      key={`${sp.event_id}-${idx}`}
                      onClick={() => setSelectedTraceId(sp.trace_id)}
                      className="cursor-pointer hover:bg-panel/70"
                    >
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-slate-400">
                        {formatUtcTime(sp.timestamp)}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-sky-300">
                        {sp.trace_id.slice(0, 12)}…
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-slate-200">
                        {sp.service_name}
                      </td>
                      <td className="py-2.5 pr-4 text-slate-300">{sp.operation_name}</td>
                      <td className="py-2.5 pr-4 font-mono text-slate-500">
                        {sp.parent_span_id ? sp.parent_span_id.slice(0, 8) : "root"}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-slate-200">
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
          </div>
        </>
      )}
    </div>
  );
}
