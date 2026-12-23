"use client";

import React from "react";
import { AlertTriangle, Inbox } from "lucide-react";

export function formatUtcTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

export function formatShortTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(11, 16);
}

export function formatChartTimestamp(
  iso: string,
  { showDate = false, showSeconds = false }: { showDate?: boolean; showSeconds?: boolean } = {},
): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const full = d.toISOString();
  const timePart = showSeconds ? full.slice(11, 19) : full.slice(11, 16);
  return showDate ? `${full.slice(5, 10)} ${timePart}` : timePart;
}

export function KpiCard({
  label,
  value,
  sublabel,
  accent = "teal",
  icon,
}: {
  label: string;
  value: string | number;
  sublabel?: string;
  accent?: "teal" | "blue" | "success" | "warning" | "error" | "neutral";
  icon?: React.ReactNode;
}) {
  const accentColor: Record<string, string> = {
    teal: "text-teal-brand",
    blue: "text-blue-brand",
    success: "text-emerald-600 dark:text-[#34D399]",
    warning: "text-amber-600 dark:text-[#FBBF24]",
    error: "text-red-600 dark:text-[#F87171]",
    neutral: "text-muted",
  };
  const topBorder: Record<string, string> = {
    teal: "border-t-teal-brand/70",
    blue: "border-t-blue-brand/70",
    success: "border-t-emerald-500/70 dark:border-t-[#34D399]/60",
    warning: "border-t-amber-500/70 dark:border-t-[#FBBF24]/60",
    error: "border-t-red-500/70 dark:border-t-[#F87171]/60",
    neutral: "border-t-border",
  };
  return (
    <div
      className={`flex h-full flex-col justify-between rounded-xl border border-border border-t-2 ${topBorder[accent]} bg-surface p-4 shadow-sm transition-colors duration-150 hover:border-teal-brand/40`}
    >
      <div className="flex items-start justify-between gap-2 text-[11px] font-semibold uppercase leading-snug tracking-wider text-muted">
        <span className="break-words">{label}</span>
        {icon ? <span className={`mt-0.5 shrink-0 ${accentColor[accent]}`}>{icon}</span> : null}
      </div>
      <div className="mt-2.5 font-mono text-2xl font-semibold tracking-tight text-ink">
        {value}
      </div>
      {sublabel ? (
        <div className="mt-1 text-xs leading-snug text-muted">{sublabel}</div>
      ) : null}
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toUpperCase();
  let cls = "bg-panel text-muted border-border";
  if (["HEALTHY", "OK"].includes(normalized)) {
    cls = "bg-emerald-500/15 text-emerald-700 dark:text-[#34D399] border-emerald-500/30";
  } else if (["INFO"].includes(normalized)) {
    cls = "bg-blue-500/15 text-blue-700 dark:text-[#60A5FA] border-blue-500/30";
  } else if (["WARNING", "DEGRADED", "WARN", "PARTIAL", "PARTIAL / UNKNOWN"].includes(normalized)) {
    cls = "bg-amber-500/15 text-amber-700 dark:text-[#FBBF24] border-amber-500/30";
  } else if (["ERROR", "CRITICAL", "UNAVAILABLE", "FAILED", "UNHEALTHY"].includes(normalized)) {
    cls = "bg-red-500/15 text-red-700 dark:text-[#F87171] border-red-500/30";
  } else if (["DEBUG"].includes(normalized)) {
    cls = "bg-slate-500/15 text-slate-600 dark:text-slate-300 border-slate-500/30";
  } else if (["UNKNOWN"].includes(normalized)) {
    cls = "bg-slate-500/15 text-slate-600 dark:text-slate-300 border-slate-500/30";
  }
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${cls}`}
    >
      {status}
    </span>
  );
}

export function ChartCard({
  title,
  description,
  right,
  children,
  className = "",
}: {
  title: string;
  description?: string;
  right?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-xl border border-border bg-surface p-5 shadow-sm ${className}`}
    >
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          {description ? (
            <p className="mt-0.5 text-xs text-muted">{description}</p>
          ) : null}
        </div>
        {right ? <div>{right}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function LoadingBlock({ label = "Loading telemetry…" }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="space-y-4 rounded-xl border border-border bg-surface p-6"
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-20 animate-pulse rounded-lg bg-panel" />
        ))}
      </div>
      <div className="h-52 animate-pulse rounded-lg bg-panel" />
      <p className="text-center text-xs text-muted">{label}</p>
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-ink"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-red-600 dark:text-[#F87171]" />
        <div>
          <div className="font-semibold">Unable to load data</div>
          <div className="mt-0.5 text-xs text-muted">{message}</div>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-xs font-medium transition-colors hover:bg-red-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-brand"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title = "No matching records",
  description = "Adjust the time range, service filter, or search query.",
}: {
  title?: string;
  description?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-border bg-surface py-12 text-center">
      <Inbox className="h-7 w-7 text-muted" />
      <div className="mt-3 text-sm font-medium text-ink">{title}</div>
      <div className="mt-1 max-w-md text-xs text-muted">{description}</div>
    </div>
  );
}
