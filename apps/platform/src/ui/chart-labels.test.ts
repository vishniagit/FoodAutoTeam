import { expect, it } from "vitest";
import { valueLabelTarget } from "./chart-labels";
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
