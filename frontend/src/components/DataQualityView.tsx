"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Info, Layers, ShieldCheck } from "lucide-react";

import { api } from "@/lib/api";
import type { QualitySummaryResponse } from "@/types/telemetry";
import { ChartCard, ErrorBanner, formatUtcTime, KpiCard, LoadingBlock } from "./ui";

export function DataQualityView({ refreshTick }: { refreshTick: number }) {
  const [data, setData] = useState<QualitySummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await api.qualitySummary();
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load data quality summary");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  if (loading) return <LoadingBlock label="Checking data quality summary…" />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  const rawTables = data.tables.filter((t) => t.unique_events !== null);
  const aggregateTables = data.tables.filter((t) => t.unique_events === null);

  const totalRawRows = rawTables.reduce((acc, t) => acc + t.total_rows, 0);
  const totalUniqueEvents = rawTables.reduce((acc, t) => acc + (t.unique_events ?? 0), 0);
  const totalDuplicateRows = rawTables.reduce((acc, t) => acc + (t.duplicate_rows ?? 0), 0);
  const duplicateRatePct = totalRawRows > 0 ? (totalDuplicateRows / totalRawRows) * 100 : 0;
  const totalAggregateRows = aggregateTables.reduce((acc, t) => acc + t.total_rows, 0);
  const isDemoSnapshot = data.source.toLowerCase().includes("demo");

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Tables Monitored"
          value={data.tables.length}
          sublabel={`${rawTables.length} raw · ${aggregateTables.length} aggregate`}
          accent="teal"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Raw Event Rows"
          value={totalRawRows.toLocaleString()}
          sublabel={`${totalUniqueEvents.toLocaleString()} unique event IDs`}
          accent="blue"
        />
        <KpiCard
          label="Duplicate Event Rows"
          value={totalDuplicateRows.toLocaleString()}
          sublabel={`${duplicateRatePct.toFixed(2)}% of raw rows`}
          accent={totalDuplicateRows > 0 ? "warning" : "success"}
        />
        <KpiCard
          label="Aggregate Rows"
          value={totalAggregateRows.toLocaleString()}
          sublabel="Windowed rollup tables"
          accent="neutral"
          icon={<Layers className="h-4 w-4" />}
        />
      </div>

      <div className="flex items-start gap-2.5 rounded-xl border border-blue-brand/30 bg-blue-brand/10 p-3.5 text-xs text-ink">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-brand" />
        <span>
          Duplicates are kept visible rather than silently dropped. In StreamSight, duplicate event
          rows can be associated with <strong>AT_LEAST_ONCE</strong> delivery semantics and
          historical replays — they do not automatically represent a data quality failure.{" "}
          {isDemoSnapshot ? (
            <>
              Currently displaying a <strong>read-only static demo snapshot</strong> (
              <code>{data.source}</code>).
            </>
          ) : (
            <>
              Source: <code>{data.source}</code>.
            </>
          )}
        </span>
      </div>

      <ChartCard
        title="Raw Event Tables"
        description="Event-level tables tracked by unique event_id. Duplicate rate = duplicate rows ÷ total rows."
        right={
          <span className="font-mono text-[11px] text-muted">
            Checked: {formatUtcTime(data.checked_at)}
          </span>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
              <tr>
                <th className="py-2 pr-4">Table</th>
                <th className="py-2 pr-4 text-right">Total Rows</th>
                <th className="py-2 pr-4 text-right">Unique event_id</th>
                <th className="py-2 pr-4 text-right">Duplicate Rows</th>
                <th className="py-2 pr-4 text-right">Duplicate Rate</th>
                <th className="py-2 pr-4">Earliest</th>
                <th className="py-2">Latest</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {rawTables.map((t) => {
                const dups = t.duplicate_rows ?? 0;
                const rate = t.total_rows > 0 ? (dups / t.total_rows) * 100 : 0;
                return (
                  <tr key={t.table} className="transition-colors hover:bg-panel/80">
                    <td className="py-2.5 pr-4 font-mono text-teal-brand">{t.table}</td>
                    <td className="py-2.5 pr-4 text-right font-mono font-medium text-ink">
                      {t.total_rows.toLocaleString()}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-ink">
                      {(t.unique_events ?? 0).toLocaleString()}
                    </td>
                    <td
                      className={`py-2.5 pr-4 text-right font-mono ${
                        dups > 0 ? "text-amber-600 dark:text-[#FBBF24]" : "text-muted"
                      }`}
                    >
                      {dups.toLocaleString()}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-muted">
                      {rate.toFixed(1)}%
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-muted">
                      {formatUtcTime(t.earliest)}
                    </td>
                    <td className="whitespace-nowrap py-2.5 font-mono text-muted">
                      {formatUtcTime(t.latest)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </ChartCard>

      <ChartCard
        title="Aggregate Tables"
        description="Windowed Flink rollups do not carry an event_id column; duplicate-event counts are not applicable."
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
              <tr>
                <th className="py-2 pr-4">Table</th>
                <th className="py-2 pr-4 text-right">Total Rows</th>
                <th className="py-2 pr-4">Window Start (Earliest)</th>
                <th className="py-2">Window End (Latest)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {aggregateTables.map((t) => (
                <tr key={t.table} className="transition-colors hover:bg-panel/80">
                  <td className="py-2.5 pr-4 font-mono text-blue-brand">{t.table}</td>
                  <td className="py-2.5 pr-4 text-right font-mono font-medium text-ink">
                    {t.total_rows.toLocaleString()}
                  </td>
                  <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-muted">
                    {formatUtcTime(t.earliest)}
                  </td>
                  <td className="whitespace-nowrap py-2.5 font-mono text-muted">
                    {formatUtcTime(t.latest)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-4 rounded-lg border border-border bg-panel/70 p-3 text-xs text-muted">
          {data.note}
        </p>
      </ChartCard>
    </div>
  );
}
