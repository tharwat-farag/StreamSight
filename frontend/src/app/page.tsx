"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  FileText,
  Gauge,
  GitBranch,
  LayoutDashboard,
  RefreshCw,
  Server,
  ShieldCheck,
} from "lucide-react";

import { api, getApiBaseUrl } from "@/lib/api";
import { OverviewView } from "@/components/OverviewView";
import { MetricsView } from "@/components/MetricsView";
import { LogsView } from "@/components/LogsView";
import { TracesView } from "@/components/TracesView";
import { ServicesView } from "@/components/ServicesView";
import { PipelineHealthView } from "@/components/PipelineHealthView";
import { DataQualityView } from "@/components/DataQualityView";

type SectionId =
  | "overview"
  | "metrics"
  | "logs"
  | "traces"
  | "services"
  | "pipeline"
  | "quality";

const NAV_ITEMS: { id: SectionId; label: string; icon: React.ReactNode }[] = [
  { id: "overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { id: "metrics", label: "Metrics", icon: <Gauge className="h-4 w-4" /> },
  { id: "logs", label: "Logs", icon: <FileText className="h-4 w-4" /> },
  { id: "traces", label: "Traces", icon: <GitBranch className="h-4 w-4" /> },
  { id: "services", label: "Services", icon: <Server className="h-4 w-4" /> },
  { id: "pipeline", label: "Pipeline Health", icon: <Activity className="h-4 w-4" /> },
  { id: "quality", label: "Data Quality", icon: <ShieldCheck className="h-4 w-4" /> },
];

type TimePreset = "all" | "1h" | "6h" | "24h" | "7d";

function computeTimeBounds(preset: TimePreset): { startTime?: string; endTime?: string } {
  if (preset === "all") return {};
  const now = new Date();
  const msMap: Record<Exclude<TimePreset, "all">, number> = {
    "1h": 3600_000,
    "6h": 6 * 3600_000,
    "24h": 24 * 3600_000,
    "7d": 7 * 24 * 3600_000,
  };
  return {
    startTime: new Date(now.getTime() - msMap[preset]).toISOString(),
    endTime: now.toISOString(),
  };
}

export default function DashboardPage() {
  const [section, setSection] = useState<SectionId>("overview");
  const [service, setService] = useState("");
  const [serviceList, setServiceList] = useState<string[]>([]);
  const [timePreset, setTimePreset] = useState<TimePreset>("all");
  const [autoRefreshSec, setAutoRefreshSec] = useState<number>(0);
  const [refreshTick, setRefreshTick] = useState(0);

  const loadServices = useCallback(async () => {
    try {
      const resp = await api.services();
      setServiceList(resp.items.map((i) => i.service_name));
    } catch {
      // handled inside individual views
    }
  }, []);

  useEffect(() => {
    void loadServices();
  }, [loadServices, refreshTick]);

  useEffect(() => {
    if (autoRefreshSec <= 0) return;
    const id = window.setInterval(() => {
      setRefreshTick((t) => t + 1);
    }, autoRefreshSec * 1000);
    return () => window.clearInterval(id);
  }, [autoRefreshSec]);

  const { startTime, endTime } = useMemo(() => computeTimeBounds(timePreset), [timePreset]);
  const activeNav = NAV_ITEMS.find((n) => n.id === section);

  return (
    <div className="flex min-h-screen bg-obsidian text-slate-200">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-border bg-surface md:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-border px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/15 text-sky-400">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-slate-100">
              StreamSight
            </div>
            <div className="text-[10px] uppercase tracking-widest text-slate-500">
              Observability Platform
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                  active
                    ? "bg-sky-500/15 font-medium text-sky-300"
                    : "text-slate-400 hover:bg-panel hover:text-slate-200"
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-border p-4 text-[11px] text-slate-500">
          <div className="truncate font-mono text-slate-400">{getApiBaseUrl()}</div>
          <div className="mt-1">Read-only ClickHouse serving</div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface/80 px-5 py-3 backdrop-blur">
          <div className="flex items-center gap-3">
            <h1 className="text-base font-semibold text-slate-100">
              {activeNav?.label ?? "Overview"}
            </h1>
            <div className="flex gap-1 md:hidden">
              <select
                value={section}
                onChange={(e) => setSection(e.target.value as SectionId)}
                className="rounded-lg border border-border bg-panel px-2 py-1 text-xs text-slate-100"
              >
                {NAV_ITEMS.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={service}
              onChange={(e) => setService(e.target.value)}
              aria-label="Filter by service"
              className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            >
              <option value="">All services</option>
              {serviceList.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>

            <select
              value={timePreset}
              onChange={(e) => setTimePreset(e.target.value as TimePreset)}
              aria-label="Time range"
              className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            >
              <option value="all">All stored data</option>
              <option value="1h">Last 1 hour</option>
              <option value="6h">Last 6 hours</option>
              <option value="24h">Last 24 hours</option>
              <option value="7d">Last 7 days</option>
            </select>

            <select
              value={autoRefreshSec}
              onChange={(e) => setAutoRefreshSec(Number(e.target.value))}
              aria-label="Auto refresh"
              className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            >
              <option value={0}>Auto: Off</option>
              <option value={15}>Auto: 15s</option>
              <option value={30}>Auto: 30s</option>
              <option value={60}>Auto: 60s</option>
            </select>

            <button
              type="button"
              onClick={() => setRefreshTick((t) => t + 1)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-panel px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-sky-500/50 hover:text-sky-200"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-5">
          {section === "overview" ? (
            <OverviewView
              service={service}
              startTime={startTime}
              endTime={endTime}
              refreshTick={refreshTick}
            />
          ) : null}
          {section === "metrics" ? (
            <MetricsView
              service={service}
              startTime={startTime}
              endTime={endTime}
              refreshTick={refreshTick}
            />
          ) : null}
          {section === "logs" ? (
            <LogsView
              service={service}
              startTime={startTime}
              endTime={endTime}
              refreshTick={refreshTick}
            />
          ) : null}
          {section === "traces" ? (
            <TracesView
              service={service}
              startTime={startTime}
              endTime={endTime}
              refreshTick={refreshTick}
            />
          ) : null}
          {section === "services" ? (
            <ServicesView
              startTime={startTime}
              endTime={endTime}
              refreshTick={refreshTick}
            />
          ) : null}
          {section === "pipeline" ? (
            <PipelineHealthView refreshTick={refreshTick} />
          ) : null}
          {section === "quality" ? (
            <DataQualityView refreshTick={refreshTick} />
          ) : null}
        </main>
      </div>
    </div>
  );
}
