"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Search } from "lucide-react";

import { api } from "@/lib/api";
import type { LogsResponse } from "@/types/telemetry";
import {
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
    void load();
  }, [load, refreshTick]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-border bg-surface p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(searchInput.trim());
            setPage(1);
          }}
          className="flex min-w-[240px] flex-1 items-center gap-2"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search message, service, or event_id…"
              className="w-full rounded-lg border border-border bg-panel py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/25"
          >
            Search
          </button>
        </form>

        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Severity
          </label>
          <select
            value={level}
            onChange={(e) => {
              setLevel(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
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
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Sort By
          </label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as "timestamp" | "service_name" | "level")}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="timestamp">Timestamp</option>
            <option value="service_name">Service</option>
            <option value="level">Severity</option>
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wider text-slate-400">
            Order
          </label>
          <select
            value={sortDir}
            onChange={(e) => setSortDir(e.target.value as "asc" | "desc")}
            className="rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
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
        <div className="rounded-xl border border-border bg-surface p-5">
          <div className="mb-3 flex items-center justify-between text-xs text-slate-400">
            <span>
              Showing {data.items.length} of {data.total.toLocaleString()} log rows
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
                  <th className="w-6 py-2" />
                  <th className="py-2 pr-4">Timestamp</th>
                  <th className="py-2 pr-4">Level</th>
                  <th className="py-2 pr-4">Service</th>
                  <th className="py-2 pr-4">Region</th>
                  <th className="py-2">Message</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {data.items.map((log, idx) => {
                  const rowKey = `${log.event_id}-${idx}`;
                  const isOpen = expanded === rowKey;
                  return (
                    <React.Fragment key={rowKey}>
                      <tr
                        onClick={() => setExpanded(isOpen ? null : rowKey)}
                        className="cursor-pointer hover:bg-panel/70"
                      >
                        <td className="py-2.5 pr-1 text-slate-500">
                          {isOpen ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-slate-400">
                          {formatUtcTime(log.timestamp)}
                        </td>
                        <td className="py-2.5 pr-4">
                          <StatusBadge status={log.level} />
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-sky-300">
                          {log.service_name}
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 text-slate-400">
                          {log.region}
                        </td>
                        <td className="py-2.5 text-slate-200">{log.message}</td>
                      </tr>
                      {isOpen ? (
                        <tr className="bg-obsidian/60">
                          <td colSpan={6} className="p-4">
                            <div className="grid grid-cols-1 gap-3 text-xs md:grid-cols-2">
                              <div className="space-y-1 font-mono text-slate-300">
                                <div>
                                  <span className="text-slate-500">event_id: </span>
                                  {log.event_id}
                                </div>
                                <div>
                                  <span className="text-slate-500">service_id: </span>
                                  {log.service_id}
                                </div>
                                <div>
                                  <span className="text-slate-500">environment: </span>
                                  {log.environment}
                                </div>
                                <div>
                                  <span className="text-slate-500">trace_id: </span>
                                  {log.trace_id || "—"}
                                </div>
                                <div>
                                  <span className="text-slate-500">span_id: </span>
                                  {log.span_id || "—"}
                                </div>
                                <div>
                                  <span className="text-slate-500">source_topic: </span>
                                  {log.source_topic}
                                </div>
                              </div>
                              <div>
                                <div className="mb-1 text-[11px] uppercase tracking-wider text-slate-500">
                                  Structured Metadata
                                </div>
                                <pre className="max-h-40 overflow-auto rounded-lg border border-border bg-panel p-2.5 font-mono text-[11px] text-sky-200">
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
        </div>
      )}
    </div>
  );
}
