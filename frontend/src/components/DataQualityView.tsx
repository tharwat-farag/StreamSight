"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";

import { api } from "@/lib/api";
import type { QualitySummaryResponse } from "@/types/telemetry";
import { ErrorBanner, formatUtcTime, KpiCard, LoadingBlock } from "./ui";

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

  if (loading) return <LoadingBlock label="Checking ClickHouse data quality…" />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  const totalRows = data.tables.reduce((acc, t) => acc + t.total_rows, 0);

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard
          label="Tables Monitored"
          value={data.tables.length}
          sublabel={`Source: ${data.source}`}
          accent="sky"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Total Stored Rows"
          value={totalRows.toLocaleString()}
          sublabel="Raw + aggregate tables"
          accent="emerald"
        />
        <KpiCard
          label="Duplicate Event Rows"
          value={data.total_duplicate_rows.toLocaleString()}
          sublabel="Historical AT_LEAST_ONCE replays"
          accent={data.total_duplicate_rows > 0 ? "amber" : "emerald"}
        />
      </div>

      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-100">
            ClickHouse Table Quality Summary
          </h3>
          <span className="font-mono text-[11px] text-slate-400">
            Checked: {formatUtcTime(data.checked_at)}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="py-2 pr-4">Table</th>
                <th className="py-2 pr-4 text-right">Total Rows</th>
                <th className="py-2 pr-4 text-right">Unique event_id</th>
                <th className="py-2 pr-4 text-right">Duplicate Rows</th>
                <th className="py-2 pr-4">Earliest</th>
                <th className="py-2">Latest</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {data.tables.map((t) => (
                <tr key={t.table} className="hover:bg-panel/60">
                  <td className="py-2.5 pr-4 font-mono text-sky-300">{t.table}</td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-100">
                    {t.total_rows.toLocaleString()}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-300">
                    {t.unique_events !== null ? t.unique_events.toLocaleString() : "—"}
                  </td>
                  <td
                    className={`py-2.5 pr-4 text-right font-mono ${
                      (t.duplicate_rows ?? 0) > 0 ? "text-amber-300" : "text-slate-400"
                    }`}
                  >
                    {t.duplicate_rows !== null ? t.duplicate_rows.toLocaleString() : "—"}
                  </td>
                  <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-slate-400">
                    {formatUtcTime(t.earliest)}
                  </td>
                  <td className="whitespace-nowrap py-2.5 font-mono text-slate-400">
                    {formatUtcTime(t.latest)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-4 rounded-lg border border-border bg-panel/70 p-3 text-xs text-slate-400">
          {data.note}
        </p>
      </div>
    </div>
  );
}
