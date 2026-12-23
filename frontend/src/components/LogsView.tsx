"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Search } from "lucide-react";

import { api } from "@/lib/api";
import type { LogsResponse } from "@/types/telemetry";
import {
  ChartCard,
  EmptyState,
  ErrorBanner,
  formatUtcTime,
  LoadingBlock,
  StatusBadge,
} from "./ui";

export function LogsView({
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
  const [level, setLevel] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<"timestamp" | "service_name" | "level">("timestamp");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [data, setData] = useState<LogsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await api.logs({
        service: service || undefined,
        level: level || undefined,
        search: search || undefined,
        start_time: startTime,
        end_time: endTime,
        sort_by: sortBy,
        sort_dir: sortDir,
        page,
        page_size: 25,
      });
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load logs");
    } finally {
      setLoading(false);
    }
  }, [service, level, search, startTime, endTime, sortBy, sortDir, page]);

  useEffect(() => {
    setPage(1);
  }, [service, startTime, endTime]);

  useEffect(() => {
    setExpanded(null);
  }, [service, startTime, endTime, level, search, sortBy, sortDir, page]);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(searchInput.trim());
            setPage(1);
          }}
          className="flex min-w-[220px] flex-1 items-center gap-2"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-muted" />
            <input
              type="text"
              aria-label="Search logs"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search message, service, or event_id…"
              className="w-full rounded-lg border border-border bg-panel py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-muted focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg border border-teal-brand/50 bg-teal-brand/15 px-3 py-1.5 text-xs font-medium text-teal-brand transition-colors hover:bg-teal-brand/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            Search
          </button>
        </form>

        <div>
          <label htmlFor="log-level" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Severity
          </label>
          <select
            id="log-level"
            value={level}
            onChange={(e) => {
              setLevel(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="">All levels</option>
            <option value="DEBUG">DEBUG</option>
            <option value="INFO">INFO</option>
            <option value="WARNING">WARNING</option>
            <option value="ERROR">ERROR</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>
        </div>

        <div>
          <label htmlFor="log-sort-by" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Sort By
          </label>
          <select
            id="log-sort-by"
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value as "timestamp" | "service_name" | "level");
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="timestamp">Timestamp</option>
            <option value="service_name">Service</option>
            <option value="level">Severity</option>
          </select>
        </div>

        <div>
          <label htmlFor="log-sort-dir" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
            Order
          </label>
          <select
            id="log-sort-dir"
            value={sortDir}
            onChange={(e) => {
              setSortDir(e.target.value as "asc" | "desc");
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
          >
            <option value="desc">Newest / Desc</option>
            <option value="asc">Oldest / Asc</option>
          </select>
        </div>
      </div>

      {loading ? (
        <LoadingBlock label="Querying logs…" />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No log events matched" />
      ) : (
        <ChartCard
          title={`Log Events (${data.total.toLocaleString()})`}
          description="Click a row to expand structured JSON metadata and trace correlation IDs."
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
                  <th className="w-6 py-2" />
                  <th className="py-2 pr-4">Timestamp</th>
                  <th className="py-2 pr-4">Level</th>
                  <th className="py-2 pr-4">Service</th>
                  <th className="py-2 pr-4">Region</th>
                  <th className="py-2">Message</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/70">
                {data.items.map((log, idx) => {
                  const rowKey = `${log.event_id}-${idx}`;
                  const isOpen = expanded === rowKey;
                  return (
                    <React.Fragment key={rowKey}>
                      <tr
                        tabIndex={0}
                        aria-expanded={isOpen}
                        onClick={() => setExpanded(isOpen ? null : rowKey)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setExpanded(isOpen ? null : rowKey);
                          }
                        }}
                        className="cursor-pointer transition-colors hover:bg-panel/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal-brand"
                      >
                        <td className="py-2.5 pr-1 text-muted">
                          {isOpen ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-muted">
                          {formatUtcTime(log.timestamp)}
                        </td>
                        <td className="py-2.5 pr-4">
                          <StatusBadge status={log.level} />
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-teal-brand">
                          {log.service_name}
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 text-muted">
                          {log.region}
                        </td>
                        <td className="max-w-xl break-words py-2.5 text-ink">
                          {log.message}
                        </td>
                      </tr>
                      {isOpen ? (
                        <tr className="bg-panel/50">
                          <td colSpan={6} className="p-4">
                            <div className="grid grid-cols-1 gap-3 text-xs md:grid-cols-2">
                              <div className="space-y-1 font-mono text-ink">
                                <div>
                                  <span className="text-muted">event_id: </span>
                                  {log.event_id}
                                </div>
                                <div>
                                  <span className="text-muted">service_id: </span>
                                  {log.service_id}
                                </div>
                                <div>
                                  <span className="text-muted">environment: </span>
                                  {log.environment}
                                </div>
                                <div>
                                  <span className="text-muted">trace_id: </span>
                                  {log.trace_id || "—"}
                                </div>
                                <div>
                                  <span className="text-muted">span_id: </span>
                                  {log.span_id || "—"}
                                </div>
                                <div>
                                  <span className="text-muted">source_topic: </span>
                                  {log.source_topic}
                                </div>
                              </div>
                              <div>
                                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-muted">
                                  Structured Metadata
                                </div>
                                <pre className="max-h-44 overflow-auto rounded-lg border border-border bg-obsidian p-2.5 font-mono text-[11px] text-teal-brand">
                                  {JSON.stringify(log.metadata, null, 2)}
                                </pre>
                              </div>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </ChartCard>
      )}
    </div>
  );
}
