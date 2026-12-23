"use client";

import React from "react";
import { AlertTriangle, Inbox, Loader2 } from "lucide-react";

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

export function KpiCard({
  label,
  value,
  sublabel,
  accent = "sky",
  icon,
}: {
  label: string;
  value: string | number;
  sublabel?: string;
  accent?: "sky" | "emerald" | "amber" | "rose" | "violet" | "slate";
  icon?: React.ReactNode;
}) {
  const ringMap: Record<string, string> = {
    sky: "border-sky-500/20",
    emerald: "border-emerald-500/20",
    amber: "border-amber-500/20",
    rose: "border-rose-500/20",
    violet: "border-violet-500/20",
    slate: "border-border",
  };
  const iconColor: Record<string, string> = {
    sky: "text-sky-400",
    emerald: "text-emerald-400",
    amber: "text-amber-400",
    rose: "text-rose-400",
    violet: "text-violet-400",
    slate: "text-slate-400",
  };
  return (
    <div
      className={`rounded-xl border ${ringMap[accent]} bg-surface p-4 shadow-sm transition-colors hover:border-slate-600/60`}
    >
      <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-400">
        <span>{label}</span>
        {icon ? <span className={iconColor[accent]}>{icon}</span> : null}
      </div>
      <div className="mt-2 font-mono text-2xl font-semibold tracking-tight text-slate-100">
        {value}
      </div>
      {sublabel ? (
        <div className="mt-1 text-xs text-slate-400">{sublabel}</div>
      ) : null}
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toUpperCase();
  let cls = "bg-slate-800 text-slate-300 border-slate-700";
  if (["HEALTHY", "OK", "INFO"].includes(normalized)) {
    cls = "bg-emerald-500/10 text-emerald-300 border-emerald-500/30";
  } else if (["WARNING", "DEGRADED", "WARN"].includes(normalized)) {
    cls = "bg-amber-500/10 text-amber-300 border-amber-500/30";
  } else if (["ERROR", "CRITICAL", "UNAVAILABLE", "FAILED"].includes(normalized)) {
    cls = "bg-rose-500/10 text-rose-300 border-rose-500/30";
  } else if (["DEBUG"].includes(normalized)) {
    cls = "bg-sky-500/10 text-sky-300 border-sky-500/30";
  } else if (["UNKNOWN"].includes(normalized)) {
    cls = "bg-slate-700/40 text-slate-300 border-slate-600/60";
  }
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${cls}`}
    >
      {status}
    </span>
  );
}

export function LoadingBlock({ label = "Loading telemetry…" }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-border bg-surface py-16 text-slate-400">
      <Loader2 className="h-6 w-6 animate-spin text-sky-400" />
      <span className="mt-3 text-sm">{label}</span>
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
    <div className="flex items-start justify-between gap-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
        <div>
          <div className="font-medium text-rose-100">Unable to load data</div>
          <div className="mt-0.5 text-rose-200/90">{message}</div>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 rounded-lg border border-rose-400/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-100 hover:bg-rose-500/20"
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
    <div className="flex flex-col items-center justify-center rounded-xl border border-border bg-surface py-14 text-center">
      <Inbox className="h-7 w-7 text-slate-500" />
      <div className="mt-3 text-sm font-medium text-slate-200">{title}</div>
      <div className="mt-1 max-w-md text-xs text-slate-400">{description}</div>
    </div>
  );
}
