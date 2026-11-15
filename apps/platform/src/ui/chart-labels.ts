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
