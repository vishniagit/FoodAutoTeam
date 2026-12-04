import { expect, it } from "vitest";
import { barLabelLayout, valueLabelTarget } from "./chart-labels";

it("moves a bar label out of the numeric axis gutter and leaves clear labels centered", () => {
  const layout = barLabelLayout(([x, y]) => x >= 42 && x <= 360 && y >= 16 && y <= 190);
  const label = {
    seriesIndex: 0,
    dataIndex: 0,
    text: "382,06",
    align: "center",
    verticalAlign: "bottom",
    rect: { x: 43, y: 25, width: 4, height: 165 },
    labelRect: { x: 23, y: 4, width: 44, height: 16 },
  } as const;
  expect(layout(label)).toEqual({ dx: 22, hideOverlap: true, moveOverlap: "shiftY" });
  expect(layout({ ...label, labelRect: { ...label.labelRect, x: 44 } })).toEqual({
    hideOverlap: true,
    moveOverlap: "shiftY",
  });
  expect(layout({
    ...label,
    rect: { x: 42, y: 180, width: 310, height: 8 },
    labelRect: { x: 358, y: 176, width: 44, height: 16 },
  })).toEqual({ dy: -8, hideOverlap: true, moveOverlap: "shiftY" });
});

it("chooses one maximum across grouped bars and omits labels in crowded plots", () => {
  const series = [{ values: [null, 5955.98] }, { values: [6378.28, 3] }];
  expect(valueLabelTarget(series, 800)).toEqual({ series: 1, index: 0 });
  expect(valueLabelTarget(series, 100)).toBeNull();
  expect(valueLabelTarget([{ values: [5, 2, 7] }], 800, true)).toEqual({
    series: 0,
    index: 2,
  });
  expect(valueLabelTarget([{ values: [null] }], 800)).toBeNull();
});
