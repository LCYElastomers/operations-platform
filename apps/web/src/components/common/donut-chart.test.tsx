import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { DonutChart, buildDonutOption } from "./donut-chart";

describe("buildDonutOption", () => {
  it("keeps slice codes and percentages for tooltips", () => {
    const option = buildDonutOption([
      { code: "current", name: "Current", value: 3, percent: 75 },
      { code: "overdue", name: "Overdue", value: 1, percent: 25 },
    ]);
    const series = (option.series as { data: { code: string; percent: number }[] }[])[0];
    expect(series.data.map((row) => row.code)).toEqual(["current", "overdue"]);
    expect(series.data[0].percent).toBe(75);
  });

  it("hides legend-selected slices", () => {
    const option = buildDonutOption(
      [
        { code: "current", name: "Current", value: 2 },
        { code: "overdue", name: "Overdue", value: 1 },
      ],
      { hidden: new Set(["Overdue"]) },
    );
    const series = (option.series as { data: { name: string }[] }[])[0];
    expect(series.data.map((row) => row.name)).toEqual(["Current"]);
  });

  it("escapes names in tooltips", () => {
    const option = buildDonutOption([{ code: "x", name: "<b>Current</b>", value: 1, percent: 100 }]);
    const formatter = (option.tooltip as { formatter: (p: unknown) => string }).formatter;
    const html = formatter({
      name: "<b>Current</b>",
      marker: "",
      value: 1,
      data: { code: "x", name: "<b>Current</b>", value: 1, percent: 100 },
    });
    expect(html).toContain("&lt;b&gt;Current&lt;/b&gt;");
    expect(html).toContain("100%");
  });

  it("treats non-finite percents as zero in tooltips", () => {
    const option = buildDonutOption([{ code: "x", name: "Current", value: 0, percent: Number.NaN }]);
    const formatter = (option.tooltip as { formatter: (p: unknown) => string }).formatter;
    const html = formatter({
      name: "Current",
      marker: "",
      value: 0,
      data: { code: "x", name: "Current", value: 0, percent: Number.NaN },
    });
    expect(html).toContain("0 · 0%");
  });
});

describe("DonutChart", () => {
  it("renders an empty state when every slice is zero", () => {
    const html = renderToStaticMarkup(
      <DonutChart
        title="Compliance Donut"
        slices={[
          { code: "current", name: "Current", value: 0 },
          { code: "overdue", name: "Overdue", value: 0 },
        ]}
      />,
    );
    expect(html).toContain("No data to chart");
  });
});
