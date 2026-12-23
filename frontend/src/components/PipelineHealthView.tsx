"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity } from "lucide-react";

import { api } from "@/lib/api";
import type { PipelineHealthResponse } from "@/types/telemetry";
import { ErrorBanner, formatUtcTime, LoadingBlock, StatusBadge } from "./ui";

export function PipelineHealthView({ refreshTick }: { refreshTick: number }) {
  const [data, setData] = useState<PipelineHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await api.pipelineHealth();
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to probe pipeline health");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, refreshTick]);

  if (loading) return <LoadingBlock label="Probing platform components…" />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <div className="flex items-center gap-3">
          <Activity className="h-5 w-5 text-teal-brand" />
          <div>
            <div className="text-sm font-semibold text-ink">
              Platform Component Status
            </div>
            <div className="text-xs text-muted">
              Checked at {formatUtcTime(data.checked_at)} — unconfigured or unprobed components honestly report <code>unknown</code> / <code>unavailable</code>.
            </div>
          </div>
        </div>
        <StatusBadge status={data.overall_status} />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data.components.map((comp) => (
          <div
            key={comp.component}
            className="rounded-xl border border-border bg-surface p-4 shadow-sm transition-colors hover:border-teal-brand/40"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-semibold text-ink">
                {comp.component}
              </span>
              <StatusBadge status={comp.status} />
            </div>
            <div className="mt-2 text-xs text-muted">{comp.detail}</div>
            <div className="mt-3 flex items-center justify-between border-t border-border/60 pt-2.5 font-mono text-[11px] text-muted">
              <span>
                Latency: {comp.latency_ms !== null ? `${comp.latency_ms.toFixed(1)} ms` : "—"}
              </span>
              <span>{formatUtcTime(comp.checked_at)}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
