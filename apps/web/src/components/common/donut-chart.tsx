"use client";

import { PieChart as EPieChart, type PieSeriesOption } from "echarts/charts";
import {
  LegendComponent,
  type LegendComponentOption,
  TooltipComponent,
  type TooltipComponentOption,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { ChartPie } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

import { EmptyState } from "./empty-state";
import { panelClassName } from "./panel";
import { ChartLegend, PALETTE } from "./trend-chart";

echarts.use([EPieChart, LegendComponent, TooltipComponent, CanvasRenderer]);

type ChartOption = echarts.ComposeOption<
  PieSeriesOption | LegendComponentOption | TooltipComponentOption
>;

export type DonutSlice = {
  code: string;
  name: string;
  value: number;
  percent?: number;
  color?: string;
};

type DonutChartProps = {
  title: string;
  description?: string;
  slices: DonutSlice[];
  height?: number;
  emptyState?: React.ReactNode;
  loading?: boolean;
  onSliceClick?: (slice: DonutSlice) => void;
  className?: string;
};

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function buildDonutOption(
  slices: DonutSlice[],
  { hidden = new Set() }: { hidden?: ReadonlySet<string> } = {},
): ChartOption {
  const visible = slices.filter((slice) => !hidden.has(slice.name));
  return {
    color: slices.map((slice, index) => slice.color ?? PALETTE[index % PALETTE.length]),
    animation: false,
    legend: {
      show: false,
      data: slices.map((slice) => slice.name),
      selected: Object.fromEntries(slices.map((slice) => [slice.name, !hidden.has(slice.name)])),
    },
    tooltip: {
      trigger: "item",
      confine: true,
      padding: [8, 12],
      textStyle: { fontSize: 12, color: "#0f172a" },
      formatter: (raw) => {
        const param = raw as {
          name?: string;
          marker?: unknown;
          value?: unknown;
          percent?: number;
          data?: DonutSlice;
        };
        const marker = typeof param.marker === "string" ? param.marker : "";
        const count = typeof param.value === "number" && Number.isFinite(param.value) ? param.value : 0;
        const rawPercent =
          typeof param.data?.percent === "number"
            ? param.data.percent
            : typeof param.percent === "number"
              ? Math.round(param.percent * 10) / 10
              : 0;
        const percent = Number.isFinite(rawPercent) ? rawPercent : 0;
        return `<div style="display:flex;justify-content:space-between;gap:16px;line-height:1.6">
          <span>${marker}${escapeHtml(param.name ?? "")}</span>
          <strong style="font-variant-numeric:tabular-nums">${count.toLocaleString()} · ${percent}%</strong>
        </div>`;
      },
    },
    series: [
      {
        type: "pie",
        radius: ["48%", "72%"],
        center: ["50%", "50%"],
        avoidLabelOverlap: true,
        label: { show: false },
        labelLine: { show: false },
        data: visible.map((slice) => ({
          name: slice.name,
          value: slice.value,
          code: slice.code,
          percent: slice.percent,
          itemStyle: { color: slice.color },
        })),
      },
    ],
  };
}

export function DonutChart({
  title,
  description,
  slices,
  height = 280,
  emptyState,
  loading = false,
  onSliceClick,
  className,
}: DonutChartProps) {
  const hasData = slices.some((slice) => slice.value > 0);

  return (
    <section className={cn("flex flex-col", panelClassName, className)}>
      <header className="flex items-start justify-between gap-4 border-b px-3 py-2.5">
        <div className="min-w-0">
          <h2 className="section-accent text-sm font-semibold">{title}</h2>
          {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
        </div>
      </header>
      {loading ? (
        <div style={{ height }} className="p-4" aria-busy>
          <div className="size-full animate-pulse rounded-md bg-muted/70" />
        </div>
      ) : hasData ? (
        <DonutBody title={title} slices={slices} height={height} onSliceClick={onSliceClick} />
      ) : (
        <div className="flex flex-1 items-center justify-center">
          {emptyState ?? (
            <EmptyState
              variant="plain"
              icon={ChartPie}
              title="No data to chart"
              className="py-0"
              description="Compliance shares appear once active documents are on the register."
            />
          )}
        </div>
      )}
    </section>
  );
}

function DonutBody({
  title,
  slices,
  height,
  onSliceClick,
}: {
  title: string;
  slices: DonutSlice[];
  height: number;
  onSliceClick?: (slice: DonutSlice) => void;
}) {
  const [hidden, setHidden] = useState<ReadonlySet<string>>(() => new Set());
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const slicesRef = useRef(slices);
  const onSliceClickRef = useRef(onSliceClick);

  const toggle = (name: string) =>
    setHidden((current) => {
      const next = new Set(current);
      if (!next.delete(name)) next.add(name);
      return next;
    });

  useEffect(() => {
    slicesRef.current = slices;
    onSliceClickRef.current = onSliceClick;
  }, [slices, onSliceClick]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const chart = echarts.init(element, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(element);
    chart.on("click", (params) => {
      const handler = onSliceClickRef.current;
      if (!handler) return;
      const code =
        params.data && typeof params.data === "object" && "code" in params.data
          ? String((params.data as { code?: string }).code ?? "")
          : "";
      const slice =
        slicesRef.current.find((row) => row.code === code) ??
        slicesRef.current.find((row) => row.name === params.name);
      if (slice) handler(slice);
    });
    return () => {
      observer.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption(buildDonutOption(slices, { hidden }), { notMerge: true });
  }, [slices, hidden]);

  const legend = slices.map((slice, index) => ({
    name: slice.name,
    color: slice.color ?? PALETTE[index % PALETTE.length],
  }));

  return (
    <div className="flex flex-1 flex-col gap-2 px-4 pt-3 pb-2">
      <ChartLegend series={legend} hidden={hidden} onToggle={toggle} label="Compliance status" />
      <div
        ref={containerRef}
        role="img"
        aria-label={`${title} chart`}
        style={{ height }}
        className={cn("w-full", onSliceClick && "cursor-pointer")}
      />
    </div>
  );
}
