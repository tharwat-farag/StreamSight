"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity, CloudOff } from "lucide-react";

import { api } from "@/lib/api";
import type {
  ComponentHealthItem,
  HealthResponse,
  PipelineHealthResponse,
} from "@/types/telemetry";
import { ErrorBanner, formatUtcTime, LoadingBlock, StatusBadge } from "./ui";

export type DerivedAggregateStatus = "healthy" | "partial" | "unhealthy" | "unknown";

export function isDemoModePipeline(
  data: PipelineHealthResponse,
  health?: HealthResponse | null,
): boolean {
  if (health && health.environment.toLowerCase().endsWith("-demo")) {
    return true;
  }
  return (
    data.overall_status.toLowerCase() === "unknown" &&
    data.components.length > 0 &&
    data.components.every((c) => c.status.toLowerCase() === "unknown")
  );
}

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
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [pipelineResult, healthResult] = await Promise.allSettled([
        api.pipelineHealth(),
        api.health(),
      ]);
      if (pipelineResult.status === "rejected") {
        throw pipelineResult.reason;
      }
      setData(pipelineResult.value);
      setHealth(healthResult.status === "fulfilled" ? healthResult.value : null);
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

  const demoMode = isDemoModePipeline(data, health);
  const aggregate = derivePipelineAggregateStatus(data.components);
  const headerBadge = demoMode ? "Not Connected" : aggregate.label;

  return (
    <div className="space-y-5">
      {demoMode ? (
        <div
          role="status"
          className="flex items-start gap-3 rounded-xl border border-teal-brand/40 bg-teal-brand/10 p-4 text-xs text-ink"
        >
          <CloudOff className="mt-0.5 h-4 w-4 shrink-0 text-teal-brand" />
          <div>
            <div className="font-semibold text-teal-brand">
              Demo Mode – Static Snapshot
            </div>
            <p className="mt-0.5 text-muted">
              Live infrastructure monitoring is unavailable in public demo mode
              {health ? ` (environment: ${health.environment})` : ""}. The API is serving a
              read-only snapshot exported from local ClickHouse and does not probe Kafka, Schema
              Registry, Flink, Storage Ingestor, ClickHouse, MinIO, or Airflow. Underlying backend
              status remains <code>unknown</code>.
            </p>
          </div>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-4 shadow-sm">
        <div className="flex items-start gap-3">
          <Activity className="mt-0.5 h-5 w-5 shrink-0 text-teal-brand" />
          <div>
            <div className="text-sm font-semibold text-ink">
              Platform Component Status
            </div>
            <div className="mt-0.5 text-xs text-muted">
              {demoMode
                ? `0 of ${data.components.length} live probes connected (backend status: unknown)`
                : aggregate.summary}{" "}
              — checked at {formatUtcTime(data.checked_at)}. Overall status is never marked{" "}
              <code>healthy</code> while any component is unprobed or <code>unknown</code>.
            </div>
          </div>
        </div>
        <StatusBadge status={headerBadge} />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data.components.map((comp) => {
          const isDemoUnknown = demoMode && comp.status.toLowerCase() === "unknown";
          const displayStatus = isDemoUnknown ? "Not Connected" : comp.status;
          return (
            <div
              key={comp.component}
              className="rounded-xl border border-border bg-surface p-4 shadow-sm transition-colors hover:border-teal-brand/40"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-ink">
                  {comp.component}
                </span>
                <StatusBadge status={displayStatus} />
              </div>
              <div className="mt-2 text-xs text-muted">{comp.detail}</div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 font-mono text-[11px] text-muted">
                <span>
                  {isDemoUnknown
                    ? `Backend: ${comp.status}`
                    : `Latency: ${comp.latency_ms !== null ? `${comp.latency_ms.toFixed(1)} ms` : "—"}`}
                </span>
                <span>{formatUtcTime(comp.checked_at)}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
