import type { BarSeriesOption } from "echarts/charts";

/** A single maximum (or waterfall total), omitted when categories are crowded. */
export function valueLabelTarget(
  series: { values: (number | null)[] }[],
  width: number,
  waterfall = false,
) {
  const count = Math.max(0, ...series.map((s) => s.values.length));
  if (!count || width / count < 72) return null;
  if (waterfall) return { series: 0, index: count - 1 };
  let target: { series: number; index: number } | null = null;
  let maximum = -Infinity;
  series.forEach((s, i) =>
    s.values.forEach((value, index) => {
      if (value !== null && Number.isFinite(value) && value > maximum) {
        maximum = value;
        target = { series: i, index };
      }
    }),
  );
  return target;
}
type BarLabelLayout = Extract<BarSeriesOption["labelLayout"], (...args: never[]) => unknown>;

/** Keep bar labels out of the axis gutter. ECharts only compares series labels with each other. */
export function barLabelLayout(containsPlotPoint: (point: number[]) => boolean): BarLabelLayout {
  return ({ rect, labelRect }) => {
    const layout = { hideOverlap: true, moveOverlap: "shiftY" as const };
    const centerX = rect.x + rect.width / 2;
    const centerY = rect.y + rect.height / 2;
    if (!containsPlotPoint([centerX, centerY])) return layout;
    const bottom = labelRect.y + labelRect.height;
    const crossesLeft = labelRect.x < centerX && !containsPlotPoint([labelRect.x, centerY]);
    const crossesBottom = bottom > centerY && !containsPlotPoint([centerX, bottom]);
    return {
      ...layout,
      ...(crossesLeft && { dx: centerX - labelRect.x }),
      ...(crossesBottom && { dy: centerY - bottom }),
    };
  };
}
