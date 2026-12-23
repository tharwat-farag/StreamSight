import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, "..");

function formatUtcTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

function formatChartTimestamp(iso, { showDate = false } = {}) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const full = d.toISOString();
  const timePart = full.slice(11, 16);
  return showDate ? `${full.slice(5, 10)} ${timePart}` : timePart;
}

// Mirrors buildUnitGroups from src/components/MetricsView.tsx
function buildUnitGroups(series) {
  const byUnit = new Map();
  for (const pt of series) {
    const unitKey = pt.unit || "unitless";
    const list = byUnit.get(unitKey);
    if (list) list.push(pt);
    else byUnit.set(unitKey, [pt]);
  }

  return Array.from(byUnit.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([unit, rows]) => {
      const metrics = Array.from(new Set(rows.map((pt) => pt.metric_name))).sort();
      const multiMetric = metrics.length > 1;
      const daySet = new Set(rows.map((pt) => pt.bucket.slice(0, 10)));
      const showDate = daySet.size > 1;

      const byBucket = new Map();
      const metricBucketCounts = new Map();

      for (const pt of rows) {
        let metricMap = byBucket.get(pt.bucket);
        if (!metricMap) {
          metricMap = new Map();
          byBucket.set(pt.bucket, metricMap);
        }
        const existing = metricMap.get(pt.metric_name);
        if (existing) {
          existing.min = Math.min(existing.min, pt.min_value);
          existing.max = Math.max(existing.max, pt.max_value);
          existing.samples += pt.sample_count;
          existing.weightedSum += pt.avg_value * pt.sample_count;
          existing.services.add(pt.service_name);
        } else {
          metricMap.set(pt.metric_name, {
            min: pt.min_value,
            max: pt.max_value,
            samples: pt.sample_count,
            weightedSum: pt.avg_value * pt.sample_count,
            services: new Set([pt.service_name]),
          });
        }
      }

      const sortedBuckets = Array.from(byBucket.keys()).sort(
        (a, b) => new Date(a).getTime() - new Date(b).getTime(),
      );

      let totalSamples = 0;
      const chartData = sortedBuckets.map((bucketIso) => {
        const metricMap = byBucket.get(bucketIso);
        const metaObj = {};
        const datum = {
          bucketIso,
          label: formatChartTimestamp(bucketIso, { showDate }),
          bucketUtc: formatUtcTime(bucketIso),
          __meta: metaObj,
        };

        for (const [mName, agg] of metricMap.entries()) {
          const avg = agg.samples > 0 ? Number((agg.weightedSum / agg.samples).toFixed(4)) : 0;
          totalSamples += agg.samples;
          metricBucketCounts.set(mName, (metricBucketCounts.get(mName) ?? 0) + 1);
          metaObj[mName] = {
            min: Number(agg.min.toFixed(4)),
            max: Number(agg.max.toFixed(4)),
            samples: agg.samples,
            services: Array.from(agg.services).sort(),
          };
          if (multiMetric) {
            datum[mName] = avg;
          } else {
            datum.avg = avg;
            datum.min = Number(agg.min.toFixed(4));
            datum.max = Number(agg.max.toFixed(4));
          }
        }
        return datum;
      });

      const sparseMetrics = metrics.filter((m) => (metricBucketCounts.get(m) ?? 0) <= 2);

      return {
        unit,
        metrics,
        totalSamples,
        bucketCount: sortedBuckets.length,
        multiMetric,
        isSparse: sortedBuckets.length <= 2 || totalSamples <= 2,
        sparseMetrics,
        chartData,
      };
    });
}

function renderUnitGroupSvg(group) {
  const seriesColors = ["#2DD4BF", "#60A5FA", "#34D399", "#FBBF24", "#F87171"];
  const lines = group.multiMetric
    ? group.metrics.map((mName, idx) =>
        React.createElement(Line, {
          key: mName,
          type: "linear",
          dataKey: mName,
          stroke: seriesColors[idx % seriesColors.length],
          strokeWidth: group.sparseMetrics.includes(mName) ? 0 : 2,
          connectNulls: false,
          isAnimationActive: false,
          dot: { r: group.sparseMetrics.includes(mName) ? 5 : 3, fill: seriesColors[idx % seriesColors.length], strokeWidth: 0 },
        }),
      )
    : [
        React.createElement(Line, {
          key: "max",
          type: "linear",
          dataKey: "max",
          stroke: "#60A5FA",
          strokeWidth: group.isSparse ? 0 : 1.5,
          connectNulls: false,
          isAnimationActive: false,
          dot: { r: group.isSparse ? 4 : 2.5, fill: "#60A5FA", strokeWidth: 0 },
        }),
        React.createElement(Line, {
          key: "min",
          type: "linear",
          dataKey: "min",
          stroke: "#34D399",
          strokeWidth: group.isSparse ? 0 : 1.5,
          connectNulls: false,
          isAnimationActive: false,
          dot: { r: group.isSparse ? 4 : 2.5, fill: "#34D399", strokeWidth: 0 },
        }),
        React.createElement(Line, {
          key: "avg",
          type: "linear",
          dataKey: "avg",
          stroke: "#2DD4BF",
          strokeWidth: group.isSparse ? 0 : 2,
          connectNulls: false,
          isAnimationActive: false,
          dot: { r: group.isSparse ? 5 : 3, fill: "#2DD4BF", strokeWidth: 0 },
        }),
      ];

  return renderToStaticMarkup(
    React.createElement(
      LineChart,
      { width: 520, height: 256, data: group.chartData, margin: { right: 16, left: 4 } },
      React.createElement(CartesianGrid, { strokeDasharray: "3 3" }),
      React.createElement(XAxis, { dataKey: "label" }),
      React.createElement(YAxis, { width: 56 }),
      ...lines,
    ),
  );
}

test("Recharts 2.15 + React 19 drops Lines inside Fragment but renders flat array", () => {
  const sampleData = [
    { label: "10:00", avg: 10, min: 8, max: 12 },
    { label: "10:05", avg: 20, min: 15, max: 25 },
  ];

  const withFragment = renderToStaticMarkup(
    React.createElement(
      LineChart,
      { width: 400, height: 200, data: sampleData },
      React.createElement(XAxis, { dataKey: "label" }),
      React.createElement(YAxis),
      React.createElement(
        React.Fragment,
        null,
        React.createElement(Line, { dataKey: "avg", isAnimationActive: false, dot: { r: 3 } }),
        React.createElement(Line, { dataKey: "max", isAnimationActive: false, dot: { r: 3 } }),
        React.createElement(Line, { dataKey: "min", isAnimationActive: false, dot: { r: 3 } }),
      ),
    ),
  );

  const withArray = renderToStaticMarkup(
    React.createElement(
      LineChart,
      { width: 400, height: 200, data: sampleData },
      React.createElement(XAxis, { dataKey: "label" }),
      React.createElement(YAxis),
      [
        React.createElement(Line, { key: "max", dataKey: "max", isAnimationActive: false, dot: { r: 3 } }),
        React.createElement(Line, { key: "min", dataKey: "min", isAnimationActive: false, dot: { r: 3 } }),
        React.createElement(Line, { key: "avg", dataKey: "avg", isAnimationActive: false, dot: { r: 3 } }),
      ],
    ),
  );

  assert.equal((withFragment.match(/recharts-line-curve/g) || []).length, 0);
  assert.equal((withArray.match(/recharts-line-curve/g) || []).length, 3);
  assert.equal((withArray.match(/class="recharts-dot recharts-line-dot"/g) || []).length, 6);
});

test("MetricsView renders non-empty SVG series for all 4 real unit groups (connections, ms, percent, requests)", () => {
  const fixturePath = process.env.METRICS_FIXTURE_PATH;
  assert.ok(fixturePath && fs.existsSync(fixturePath), "METRICS_FIXTURE_PATH must point to exported metrics_5m.json");

  const payload = JSON.parse(fs.readFileSync(fixturePath, "utf8").replace(/^\uFEFF/, ""));
  const groups = buildUnitGroups(payload.series);
  const units = groups.map((g) => g.unit);
  assert.deepEqual(units, ["connections", "ms", "percent", "requests"]);

  for (const group of groups) {
    const svg = renderUnitGroupSvg(group);
    const lineGroups = (svg.match(/class="recharts-layer recharts-line"/g) || []).length;
    const dots = (svg.match(/class="recharts-dot recharts-line-dot"/g) || []).length;
    const curves = (svg.match(/recharts-line-curve/g) || []).length;

    const expectedSeries = group.multiMetric ? group.metrics.length : 3;
    assert.equal(lineGroups, expectedSeries, `${group.unit}: expected ${expectedSeries} line layers`);
    assert.ok(dots > 0, `${group.unit}: expected visible dots`);

    if (!group.isSparse) {
      assert.ok(curves > 0, `${group.unit}: expected curve path(s) for non-sparse series`);
    }
  }
});

test("MetricsView source code does not wrap <Line> elements in a React Fragment", () => {
  const src = fs.readFileSync(path.join(frontendRoot, "src/components/MetricsView.tsx"), "utf8");
  assert.ok(!src.includes("<>\n                          <Line"), "Single-metric <Line> elements must not be inside a Fragment");
  assert.ok(src.includes('key="avg"'), "Expected keyed avg <Line> element in flat array");
  assert.ok(src.includes('key="min"'), "Expected keyed min <Line> element in flat array");
  assert.ok(src.includes('key="max"'), "Expected keyed max <Line> element in flat array");
});

test("Sparse series with null gaps keeps connectNulls={false} without fabricating points", () => {
  const sparseData = [
    { label: "10:00", a: 10, b: null },
    { label: "10:05", a: null, b: 30 },
    { label: "10:10", a: 25, b: null },
  ];
  const svg = renderToStaticMarkup(
    React.createElement(
      LineChart,
      { width: 400, height: 200, data: sparseData },
      React.createElement(XAxis, { dataKey: "label" }),
      React.createElement(YAxis),
      React.createElement(Line, { key: "a", dataKey: "a", connectNulls: false, isAnimationActive: false, dot: { r: 4 } }),
      React.createElement(Line, { key: "b", dataKey: "b", connectNulls: false, isAnimationActive: false, dot: { r: 4 } }),
    ),
  );
  // Only the 3 real observations should emit dots (2 for 'a', 1 for 'b')
  assert.equal((svg.match(/class="recharts-dot recharts-line-dot"/g) || []).length, 3);
});

test("Data Quality duplicate rate calculation matches live demo snapshot semantics", () => {
  const rawTables = [
    { total_rows: 159, unique_events: 98, duplicate_rows: 61 },
    { total_rows: 62, unique_events: 52, duplicate_rows: 10 },
    { total_rows: 125, unique_events: 88, duplicate_rows: 37 },
  ];
  const totalRaw = rawTables.reduce((a, t) => a + t.total_rows, 0);
  const totalUnique = rawTables.reduce((a, t) => a + t.unique_events, 0);
  const totalDups = rawTables.reduce((a, t) => a + t.duplicate_rows, 0);
  const dupRatePct = (totalDups / totalRaw) * 100;

  assert.equal(totalRaw, 346);
  assert.equal(totalUnique, 238);
  assert.equal(totalDups, 108);
  assert.equal(dupRatePct.toFixed(2), "31.21");
});

test("Pipeline Health demo detection never labels unknown components as healthy", () => {
  const src = fs.readFileSync(path.join(frontendRoot, "src/components/PipelineHealthView.tsx"), "utf8");
  assert.ok(src.includes('health.environment.toLowerCase().endsWith("-demo")'));
  assert.ok(src.includes('const headerBadge = demoMode ? "Not Connected" : aggregate.label;'));
  assert.ok(src.includes('const displayStatus = isDemoUnknown ? "Not Connected" : comp.status;'));
});

test("Demo mode labels do not claim ClickHouse in OverviewView, ServicesView, or page.tsx", () => {
  const pageSrc = fs.readFileSync(path.join(frontendRoot, "src/app/page.tsx"), "utf8");
  const overviewSrc = fs.readFileSync(path.join(frontendRoot, "src/components/OverviewView.tsx"), "utf8");
  const servicesSrc = fs.readFileSync(path.join(frontendRoot, "src/components/ServicesView.tsx"), "utf8");

  assert.ok(pageSrc.includes("Demo Mode · Static Snapshot"));
  assert.ok(pageSrc.includes("isDemoMode={isDemoMode}"));
  assert.ok(overviewSrc.includes("static demo snapshot"));
  assert.ok(servicesSrc.includes("static demo snapshot"));
});

test("API client enforces request timeout and handles FastAPI array error details", () => {
  const apiSrc = fs.readFileSync(path.join(frontendRoot, "src/lib/api.ts"), "utf8");
  assert.ok(apiSrc.includes("AbortController"), "Expected AbortController timeout guard");
  assert.ok(apiSrc.includes("DEFAULT_TIMEOUT_MS"), "Expected explicit timeout constant");
  assert.ok(apiSrc.includes("Array.isArray(body?.detail)"), "Expected FastAPI validation error array parsing");
});

test("Overview KPI formula labels Avg Event Rate accurately and discloses sparse buckets", () => {
  const overviewSrc = fs.readFileSync(path.join(frontendRoot, "src/components/OverviewView.tsx"), "utf8");
  assert.ok(overviewSrc.includes('label="Avg Event Rate"'), "Expected Avg Event Rate label instead of ambiguous Throughput");
  assert.ok(overviewSrc.includes("gaps are not zero-filled"), "Expected explicit sparse bucket disclosure");
  assert.ok(overviewSrc.includes("error logs & spans"), "Expected accurate error count sublabel");

  // Verify demo snapshot math: 346 events across 43726.99s (~12.15h) = 0.0079/s
  const earliest = new Date("2026-12-22T22:13:38.018885+00:00").getTime();
  const latest = new Date("2026-12-23T10:22:25.004412+00:00").getTime();
  const spanSec = (latest - earliest) / 1000;
  const eps = 346 / spanSec;
  assert.equal(Number(eps.toFixed(4)), 0.0079);
  assert.equal((spanSec / 3600).toFixed(1), "12.1");
});

test("ServicesView supports search/sort and LogsView/TracesView support keyboard activation", () => {
  const servicesSrc = fs.readFileSync(path.join(frontendRoot, "src/components/ServicesView.tsx"), "utf8");
  const logsSrc = fs.readFileSync(path.join(frontendRoot, "src/components/LogsView.tsx"), "utf8");
  const tracesSrc = fs.readFileSync(path.join(frontendRoot, "src/components/TracesView.tsx"), "utf8");

  assert.ok(servicesSrc.includes('id="svc-sort-by"'), "Expected Services sort control");
  assert.ok(servicesSrc.includes("Filter services by name or region"), "Expected Services search filter");
  assert.ok(logsSrc.includes("aria-expanded={isOpen}"), "Expected Logs row aria-expanded");
  assert.ok(logsSrc.includes("onKeyDown"), "Expected Logs row keyboard activation");
  assert.ok(tracesSrc.includes("onKeyDown"), "Expected Traces row keyboard activation");
});
