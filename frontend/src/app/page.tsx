"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  FileText,
  Gauge,
  GitBranch,
  LayoutDashboard,
  Menu,
  Moon,
  RefreshCw,
  Server,
  ShieldCheck,
  Sun,
  X,
} from "lucide-react";

import { api, getApiBaseUrl } from "@/lib/api";
import { useTheme } from "@/components/ThemeProvider";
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

interface NavItem {
  id: SectionId;
  label: string;
  description: string;
  icon: React.ReactNode;
}

const NAV_GROUPS: { heading: string; items: NavItem[] }[] = [
  {
    heading: "OBSERVABILITY",
    items: [
      {
        id: "overview",
        label: "Overview",
        description: "Real-time telemetry summary across logs, metrics, and traces.",
        icon: <LayoutDashboard className="h-4 w-4" />,
      },
      {
        id: "metrics",
        label: "Metrics Explorer",
        description: "Explore aggregated time-series metrics and raw observations.",
        icon: <Gauge className="h-4 w-4" />,
      },
      {
        id: "logs",
        label: "Logs Explorer",
        description: "Search, filter, and inspect structured application logs.",
        icon: <FileText className="h-4 w-4" />,
      },
      {
        id: "traces",
        label: "Distributed Tracing",
        description: "Lookup trace IDs and inspect stored parent/child span timelines.",
        icon: <GitBranch className="h-4 w-4" />,
      },
      {
        id: "services",
        label: "Services Monitoring",
        description: "Observed microservice telemetry activity (not live liveness checks).",
        icon: <Server className="h-4 w-4" />,
      },
    ],
  },
  {
    heading: "PLATFORM",
    items: [
      {
        id: "pipeline",
        label: "Pipeline Health",
        description: "Live probe status across Kafka, Flink, Storage, and Airflow.",
        icon: <Activity className="h-4 w-4" />,
      },
      {
        id: "quality",
        label: "Data Quality",
        description: "Read-only ClickHouse row, uniqueness, and duplicate summaries.",
        icon: <ShieldCheck className="h-4 w-4" />,
      },
    ],
  },
];

const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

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
  const { theme, toggleTheme } = useTheme();
  const [section, setSection] = useState<SectionId>("overview");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [service, setService] = useState("");
  const [serviceList, setServiceList] = useState<string[]>([]);
  const [timePreset, setTimePreset] = useState<TimePreset>("all");
  const [autoRefreshSec, setAutoRefreshSec] = useState<number>(0);
  const [refreshTick, setRefreshTick] = useState(0);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [isDemoMode, setIsDemoMode] = useState(false);

  const loadServices = useCallback(async () => {
    const [servicesResult, healthResult] = await Promise.allSettled([
      api.services(),
      api.health(),
    ]);
    if (servicesResult.status === "fulfilled") {
      setServiceList(servicesResult.value.items.map((i) => i.service_name));
      setLastUpdated(new Date().toISOString().slice(11, 19) + " UTC");
    }
    if (healthResult.status === "fulfilled") {
      setIsDemoMode(healthResult.value.environment.toLowerCase().endsWith("-demo"));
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

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const { startTime, endTime } = useMemo(() => computeTimeBounds(timePreset), [timePreset]);
  const baseNav = ALL_NAV_ITEMS.find((n) => n.id === section) ?? ALL_NAV_ITEMS[0];
  const activeDescription = useMemo(() => {
    if (!isDemoMode) return baseNav.description;
    if (baseNav.id === "overview") {
      return "Static demo snapshot summary across logs, metrics, and traces.";
    }
    if (baseNav.id === "pipeline") {
      return "Connection status across Kafka, Flink, Storage, and Airflow (not probed in demo mode).";
    }
    if (baseNav.id === "quality") {
      return "Read-only demo snapshot row, uniqueness, and duplicate summaries.";
    }
    return baseNav.description;
  }, [baseNav, isDemoMode]);

  const showServiceFilter = section === "overview" || section === "metrics" || section === "logs" || section === "traces";
  const showTimeFilter = section !== "pipeline" && section !== "quality";

  const handleSelectSection = (id: SectionId) => {
    setSection(id);
    setDrawerOpen(false);
  };

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between border-b border-border px-5">
        <div className="flex items-center gap-2.5">
          <Activity className="h-5 w-5 text-teal-brand" aria-hidden="true" />
          <div className="leading-tight">
            <div className="text-base font-bold tracking-tight text-ink">
              Stream<span className="text-teal-brand">Sight</span>
            </div>
            <div className="text-[10px] font-medium text-muted">
              Cloud Observability
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close navigation menu"
          className="rounded-lg p-1.5 text-muted hover:bg-panel hover:text-ink lg:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {NAV_GROUPS.map((group) => (
          <div key={group.heading}>
            <div className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-widest text-muted">
              {group.heading}
            </div>
            <div className="space-y-1">
              {group.items.map((item) => {
                const active = section === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelectSection(item.id)}
                    aria-current={active ? "page" : undefined}
                    className={`flex w-full items-center gap-2.5 rounded-lg border-l-2 px-3 py-2 text-left text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand ${
                      active
                        ? "border-l-teal-brand bg-teal-brand/10 font-medium text-teal-brand"
                        : "border-l-transparent text-muted hover:bg-panel hover:text-ink"
                    }`}
                  >
                    <span className="shrink-0">{item.icon}</span>
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-border p-4 text-[11px] text-muted">
        <div className="font-medium text-ink">See Your Data.</div>
        <div className="text-muted">Understand Your System.</div>
        {isDemoMode ? (
          <div className="mt-2 inline-flex items-center rounded-md border border-teal-brand/40 bg-teal-brand/10 px-2 py-0.5 font-mono text-[10px] font-medium text-teal-brand">
            Demo Mode · Static Snapshot
          </div>
        ) : null}
        <div className="mt-2 truncate font-mono text-[10px] text-muted">
          {getApiBaseUrl()}
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-obsidian text-ink">
      {/* Desktop Fixed Sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:flex lg:w-64 lg:flex-col border-r border-border bg-sidebar">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {drawerOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 flex h-full w-64 max-w-[80vw] flex-col border-r border-border bg-sidebar shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      ) : null}

      {/* Main Content Area */}
      <div className="flex min-h-screen flex-col lg:pl-64">
        <header className="sticky top-0 z-20 border-b border-border bg-sidebar/95 px-4 py-3 backdrop-blur sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label="Open navigation menu"
                className="rounded-lg border border-border bg-panel p-2 text-ink hover:border-teal-brand/50 lg:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
              >
                <Menu className="h-4 w-4" />
              </button>
              <div className="min-w-0">
                <h1 className="truncate text-base font-semibold text-ink">
                  {baseNav.label}
                </h1>
                <p className="hidden truncate text-xs text-muted sm:block">
                  {activeDescription}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {lastUpdated ? (
                <span className="hidden font-mono text-[11px] text-muted xl:inline">
                  Updated {lastUpdated}
                </span>
              ) : null}

              {showServiceFilter ? (
                <select
                  value={service}
                  onChange={(e) => setService(e.target.value)}
                  aria-label="Filter by service"
                  className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
                >
                  <option value="">All services</option>
                  {serviceList.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              ) : null}

              {showTimeFilter ? (
                <select
                  value={timePreset}
                  onChange={(e) => setTimePreset(e.target.value as TimePreset)}
                  aria-label="Time range"
                  className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
                >
                  <option value="all">All stored data</option>
                  <option value="1h">Last 1 hour</option>
                  <option value="6h">Last 6 hours</option>
                  <option value="24h">Last 24 hours</option>
                  <option value="7d">Last 7 days</option>
                </select>
              ) : null}

              <select
                value={autoRefreshSec}
                onChange={(e) => setAutoRefreshSec(Number(e.target.value))}
                aria-label="Auto refresh"
                className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-ink focus:border-teal-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
              >
                <option value={0}>Auto: Off</option>
                <option value={15}>Auto: 15s</option>
                <option value={30}>Auto: 30s</option>
                <option value={60}>Auto: 60s</option>
              </select>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
                title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
                className="inline-flex items-center justify-center rounded-lg border border-border bg-panel p-1.5 text-ink transition-colors hover:border-teal-brand/60 hover:text-teal-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
              >
                {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>

              <button
                type="button"
                onClick={() => setRefreshTick((t) => t + 1)}
                aria-label="Refresh telemetry data"
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-panel px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-teal-brand/60 hover:text-teal-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Refresh</span>
              </button>
            </div>
          </div>
        </header>

        <main className="flex-1 px-4 py-5 sm:px-6">
          {section === "overview" ? (
            <OverviewView
              service={service}
              startTime={startTime}
              endTime={endTime}
              refreshTick={refreshTick}
              isDemoMode={isDemoMode}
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
              isDemoMode={isDemoMode}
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
