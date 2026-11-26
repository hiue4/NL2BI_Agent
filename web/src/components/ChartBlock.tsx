/**
 * ChartBlock —— 唯一允许把 ChartSpec 变成图表的地方。
 *
 * 规则：
 *   1. 先做证据校验（verifyChartSpec），不通过就只输出一行灰字，不渲染图表；
 *   2. 只使用 spec 的字段拼 ECharts option，绝不执行模型给的 option / JS；
 *   3. bar/line 用 xAxis.category + series.data；pie 用 {name, value}；
 *      table 用原生 <table>，不走 ECharts；
 *   4. 处理空数据、窗口 resize、卸载时 dispose。
 */
import { useEffect, useMemo, useRef } from "react";
import type { ReactElement } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import type { BarSeriesOption, LineSeriesOption, PieSeriesOption } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import type {
  GridComponentOption,
  LegendComponentOption,
  TooltipComponentOption,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { verifyChartSpec } from "../lib/evidence";
import type { ChartSpec, ToolResultMap } from "../types";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

type ChartOption = echarts.ComposeOption<
  | BarSeriesOption
  | LineSeriesOption
  | PieSeriesOption
  | GridComponentOption
  | LegendComponentOption
  | TooltipComponentOption
>;

const PALETTE = ["#4f46e5", "#0ea5e9", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6"];

const NUMBER_PLACEHOLDER = "—";

function clampPrecision(precision: number): number {
  if (!Number.isFinite(precision)) return 2;
  return Math.min(4, Math.max(0, Math.trunc(precision)));
}

/** 金额/数值展示：固定 precision 位小数（C3 的展示侧约定）。 */
export function formatNumber(value: number, precision: number): string {
  if (!Number.isFinite(value)) return NUMBER_PLACEHOLDER;
  return value.toFixed(clampPrecision(precision));
}

/** tooltip 用：precision 位小数 + unit 后缀。 */
export function formatMetric(value: unknown, precision: number, unit: string): string {
  if (Array.isArray(value)) {
    return value.map((item) => formatMetric(item, precision, unit)).join(" / ");
  }
  if (value === null || value === undefined || value === "") return NUMBER_PLACEHOLDER;
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) {
    return typeof value === "string" ? value : NUMBER_PLACEHOLDER;
  }
  return `${formatNumber(numeric, precision)}${unit}`;
}

/** ChartSpec → ECharts option。table 不在这里处理。 */
export function toEChartsOption(spec: ChartSpec): ChartOption {
  const precision = clampPrecision(spec.precision);
  const unit = spec.unit ?? "";
  const labels = spec.rows.map((row) => row.label);
  const values = spec.rows.map((row) => row.value);
  const seriesName = spec.metric || "数值";

  if (spec.chart_type === "pie") {
    const series: PieSeriesOption = {
      type: "pie",
      name: seriesName,
      radius: ["38%", "64%"],
      center: ["50%", "47%"],
      data: spec.rows.map((row) => ({ name: row.label, value: row.value })),
      label: { color: "#4b5563", formatter: "{b} {d}%" },
      itemStyle: { borderColor: "#ffffff", borderWidth: 2 },
      emphasis: { scaleSize: 6 },
    };
    return {
      color: PALETTE,
      tooltip: {
        trigger: "item",
        valueFormatter: (value: unknown) => formatMetric(value, precision, unit),
      },
      legend: {
        bottom: 0,
        icon: "circle",
        textStyle: { color: "#6b7280", fontSize: 12 },
      },
      series: [series],
    };
  }

  const cartesian: ChartOption = {
    color: PALETTE,
    grid: { left: 8, right: 18, top: 28, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (value: unknown) => formatMetric(value, precision, unit),
    },
    xAxis: {
      type: "category",
      data: labels,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: "#e6e8f0" } },
      axisLabel: {
        interval: 0,
        rotate: labels.length > 6 ? 30 : 0,
        color: "#6b7280",
        fontSize: 12,
      },
    },
    yAxis: {
      type: "value",
      name: unit,
      nameTextStyle: { color: "#9aa0b4" },
      axisLabel: {
        color: "#98a0b4",
        fontSize: 12,
        formatter: (value: unknown) => formatNumber(Number(value), precision),
      },
      splitLine: { lineStyle: { color: "#eef0f7" } },
    },
  };

  if (spec.chart_type === "line") {
    const series: LineSeriesOption = {
      type: "line",
      name: seriesName,
      data: values,
      smooth: true,
      symbol: "circle",
      symbolSize: 7,
      lineStyle: { width: 2.5, color: "#4f46e5" },
      itemStyle: { color: "#4f46e5" },
      areaStyle: { color: "rgba(79, 70, 229, 0.14)" },
    };
    return { ...cartesian, series: [series] };
  }

  const series: BarSeriesOption = {
    type: "bar",
    name: seriesName,
    data: values,
    barMaxWidth: 44,
    itemStyle: { color: "#4f46e5", borderRadius: [6, 6, 0, 0] },
    emphasis: { itemStyle: { color: "#4338ca" } },
  };
  return { ...cartesian, series: [series] };
}

/* ------------------------------------------------------------------ */
/* 子组件                                                             */
/* ------------------------------------------------------------------ */

interface ChartBlockProps {
  spec: ChartSpec;
  results: ToolResultMap;
}

function EmptyState(): ReactElement {
  return <div className="chart-empty">暂无可展示的数据</div>;
}

interface SpecTableProps {
  spec: ChartSpec;
}

function SpecTable({ spec }: SpecTableProps): ReactElement {
  const precision = clampPrecision(spec.precision);
  const unit = spec.unit ?? "";
  return (
    <div className="chart-table-wrap">
      <table className="chart-table">
        <thead>
          <tr>
            <th scope="col">{spec.dimension || "维度"}</th>
            <th scope="col" className="is-number">
              {spec.metric || "指标"}
              {unit ? `（${unit}）` : ""}
            </th>
          </tr>
        </thead>
        <tbody>
          {spec.rows.map((row, index) => (
            <tr key={`${row.label}-${index}`}>
              <td>{row.label}</td>
              <td className="is-number">{formatMetric(row.value, precision, unit)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="chart-footnote">{spec.rows.length} 行 · 数据来自本轮查询结果</p>
    </div>
  );
}

interface EChartViewProps {
  spec: ChartSpec;
}

function EChartView({ spec }: EChartViewProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const option = useMemo(() => toEChartsOption(spec), [spec]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const chart = echarts.init(element, undefined, { renderer: "canvas" });
    chart.setOption(option, true);

    const handleResize = () => {
      chart.resize();
    };
    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      chart.dispose();
    };
  }, [option]);

  return <div className="chart-canvas" ref={containerRef} role="img" aria-label={spec.title} />;
}

export function ChartBlock({ spec, results }: ChartBlockProps): ReactElement {
  const verdict = verifyChartSpec(spec, results);

  if (!verdict.ok) {
    // 只降级这一块，正文与其它图表不受影响。
    return <div className="chart-rejected">数据校验未通过，已切换为文本</div>;
  }

  return (
    <figure className="chart-block">
      {spec.title ? <figcaption className="chart-title">{spec.title}</figcaption> : null}
      {spec.rows.length === 0 ? (
        <EmptyState />
      ) : spec.chart_type === "table" ? (
        <SpecTable spec={spec} />
      ) : (
        <EChartView spec={spec} />
      )}
    </figure>
  );
}
