"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity } from "lucide-react";

import { api } from "@/lib/api";
import type { ComponentHealthItem, PipelineHealthResponse } from "@/types/telemetry";
import { ErrorBanner, formatUtcTime, LoadingBlock, StatusBadge } from "./ui";

export type DerivedAggregateStatus = "healthy" | "partial" | "unhealthy" | "unknown";

export function derivePipelineAggregateStatus(
  components: ComponentHealthItem[],
): { status: DerivedAggregateStatus; label: string; summary: string } {
  if (components.length === 0) {
    return {
      status: "unknown",
      label: "unknown",
      summary: "No component probes returned.",
    };
  }

  let healthyCount = 0;
  let unknownCount = 0;
  let degradedCount = 0;
  let unhealthyCount = 0;

  for (const c of components) {
    const s = c.status.toLowerCase();
    if (s === "healthy") healthyCount += 1;
    else if (s === "degraded") degradedCount += 1;
    else if (s === "unavailable") unhealthyCount += 1;
    else unknownCount += 1;
  }

  const parts: string[] = [];
  if (healthyCount > 0) parts.push(`${healthyCount} healthy`);
  if (degradedCount > 0) parts.push(`${degradedCount} degraded`);
  if (unhealthyCount > 0) parts.push(`${unhealthyCount} unavailable`);
  if (unknownCount > 0) parts.push(`${unknownCount} unknown`);
  const summary = `${parts.join(", ")} of ${components.length} components`;

  if (unhealthyCount > 0 || degradedCount > 0) {
    return { status: "unhealthy", label: unhealthyCount > 0 ? "unhealthy" : "degraded", summary };
  }
  if (unknownCount > 0) {
    return { status: "partial", label: "partial / unknown", summary };
  }
  return { status: "healthy", label: "healthy", summary };
}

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

  const aggregate = derivePipelineAggregateStatus(data.components);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <div className="flex items-start gap-3">
          <Activity className="mt-0.5 h-5 w-5 shrink-0 text-teal-brand" />
          <div>
            <div className="text-sm font-semibold text-ink">
              Platform Component Status
            </div>
            <div className="mt-0.5 text-xs text-muted">
              {aggregate.summary} — checked at {formatUtcTime(data.checked_at)}. Overall status is never marked <code>healthy</code> while any component is unprobed or <code>unknown</code>.
            </div>
          </div>
        </div>
        <StatusBadge status={aggregate.label} />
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
