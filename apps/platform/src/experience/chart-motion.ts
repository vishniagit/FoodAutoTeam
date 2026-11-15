import { getInstanceByDom, registerPreprocessor } from "echarts/core";
let reduced = false;
// Public ECharts extension point: P19 retains ownership of chart options,
// series, colours and interactions. Only the personal motion policy is applied.
registerPreprocessor((option) => {
  if (!reduced) return;
  option.animation = false;
  option.animationDuration = 0;
  option.animationDurationUpdate = 0;
  const series = option.series;
  for (const item of Array.isArray(series) ? series : series ? [series] : []) {
    item.animation = false;
    item.animationDuration = 0;
    item.animationDurationUpdate = 0;
  }
});
export function setChartMotionPolicy(disabled: boolean) {
  if (reduced === disabled) return;
  reduced = disabled;
  for (const node of document.querySelectorAll<HTMLElement>(
    "[_echarts_instance_]",
  )) {
    const chart = getInstanceByDom(node);
    if (!chart || chart.isDisposed()) continue;
    if (disabled)
      for (const shape of chart.getZr().storage.getDisplayList())
        shape.stopAnimation(undefined, true);
    const series = chart.getOption().series;
    chart.setOption({
      animation: !disabled,
      animationDuration: disabled ? 0 : 180,
      animationDurationUpdate: disabled ? 0 : 180,
      series: (Array.isArray(series) ? series : []).map((s) => ({
        id: (s as { id?: string }).id,
        animation: !disabled,
        animationDuration: disabled ? 0 : 180,
        animationDurationUpdate: disabled ? 0 : 180,
      })),
    });
  }
}
