export interface RawTimeseriesPoint {
  bucket: string;
  logs: number;
  metrics: number;
  traces: number;
  total: number;
  errors: number;
}

export interface RawErrorTrendPoint {
  bucket: string;
  error_count: number;
  total_logs: number;
  error_rate: number;
}

export interface ProportionalTimeseriesDatum {
  ts: number;
  bucketIso: string;
  logs: number | null;
  metrics: number | null;
  traces: number | null;
  total: number | null;
  errors: number | null;
  isGap: boolean;
}

export interface ProportionalTimeseriesResult {
  data: ProportionalTimeseriesDatum[];
  observedCount: number;
  missingBucketCount: number;
  gapCount: number;
  largestGapMinutes: number;
  showDate: boolean;
  minTs: number;
  maxTs: number;
}

export interface ProportionalErrorTrendDatum {
  ts: number;
  bucketIso: string;
  errors: number;
}

export interface ProportionalErrorTrendResult {
  data: ProportionalErrorTrendDatum[];
  observedCount: number;
  missingBucketCount: number;
  showDate: boolean;
  minTs: number;
  maxTs: number;
}

export const INTERVAL_MS: Record<string, number> = {
  "1m": 60_000,
  "5m": 5 * 60_000,
  "15m": 15 * 60_000,
  "1h": 60 * 60_000,
  "1d": 24 * 60 * 60_000,
};

/**
 * Sorts observed UTC buckets chronologically on a numeric epoch axis and inserts
 * explicit null gap markers wherever consecutive observations are separated by more
 * than one bucket interval. Never fabricates zero observations or interpolates values.
 */
export function buildProportionalTimeseries(
  points: RawTimeseriesPoint[],
  interval = "5m",
): ProportionalTimeseriesResult {
  const stepMs = INTERVAL_MS[interval] ?? INTERVAL_MS["5m"];
  const parsed = points
    .map((p) => ({ ...p, ts: Date.parse(p.bucket) }))
    .filter((p) => Number.isFinite(p.ts))
    .sort((a, b) => a.ts - b.ts);

  if (parsed.length === 0) {
    return {
      data: [],
      observedCount: 0,
      missingBucketCount: 0,
      gapCount: 0,
      largestGapMinutes: 0,
      showDate: false,
      minTs: 0,
      maxTs: 0,
    };
  }

  const daySet = new Set(parsed.map((p) => new Date(p.ts).toISOString().slice(0, 10)));
  const data: ProportionalTimeseriesDatum[] = [];
  let missingBucketCount = 0;
  let gapCount = 0;
  let largestGapMs = 0;

  for (let i = 0; i < parsed.length; i += 1) {
    const curr = parsed[i];
    if (i > 0) {
      const prev = parsed[i - 1];
      const delta = curr.ts - prev.ts;
      if (delta > stepMs * 1.01) {
        const missing = Math.max(1, Math.round(delta / stepMs) - 1);
        missingBucketCount += missing;
        gapCount += 1;
        if (delta - stepMs > largestGapMs) {
          largestGapMs = delta - stepMs;
        }
        // Single explicit null marker breaks Recharts Area/Line paths across the missing interval
        // without fabricating zero observations or bloating the dataset.
        const gapTs = prev.ts + stepMs;
        data.push({
          ts: gapTs,
          bucketIso: new Date(gapTs).toISOString(),
          logs: null,
          metrics: null,
          traces: null,
          total: null,
          errors: null,
          isGap: true,
        });
      }
    }

    data.push({
      ts: curr.ts,
      bucketIso: new Date(curr.ts).toISOString(),
      logs: curr.logs,
      metrics: curr.metrics,
      traces: curr.traces,
      total: curr.total,
      errors: curr.errors,
      isGap: false,
    });
  }

  return {
    data,
    observedCount: parsed.length,
    missingBucketCount,
    gapCount,
    largestGapMinutes: Math.round(largestGapMs / 60_000),
    showDate: daySet.size > 1,
    minTs: parsed[0].ts,
    maxTs: parsed[parsed.length - 1].ts,
  };
}

/**
 * Sorts observed error-trend buckets chronologically on a numeric UTC epoch axis.
 * Keeps missing buckets absent (never zero-filled).
 */
export function buildProportionalErrorTrend(
  points: RawErrorTrendPoint[],
  interval = "5m",
): ProportionalErrorTrendResult {
  const stepMs = INTERVAL_MS[interval] ?? INTERVAL_MS["5m"];
  const parsed = points
    .map((p) => ({
      ts: Date.parse(p.bucket),
      bucketIso: p.bucket,
      errors: p.error_count,
    }))
    .filter((p) => Number.isFinite(p.ts))
    .sort((a, b) => a.ts - b.ts);

  if (parsed.length === 0) {
    return {
      data: [],
      observedCount: 0,
      missingBucketCount: 0,
      showDate: false,
      minTs: 0,
      maxTs: 0,
    };
  }

  const daySet = new Set(parsed.map((p) => new Date(p.ts).toISOString().slice(0, 10)));
  let missingBucketCount = 0;
  for (let i = 1; i < parsed.length; i += 1) {
    const delta = parsed[i].ts - parsed[i - 1].ts;
    if (delta > stepMs * 1.01) {
      missingBucketCount += Math.max(1, Math.round(delta / stepMs) - 1);
    }
  }

  return {
    data: parsed.map((p) => ({
      ts: p.ts,
      bucketIso: new Date(p.ts).toISOString(),
      errors: p.errors,
    })),
    observedCount: parsed.length,
    missingBucketCount,
    showDate: daySet.size > 1,
    minTs: parsed[0].ts,
    maxTs: parsed[parsed.length - 1].ts,
  };
}
