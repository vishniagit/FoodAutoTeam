import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Chart from "./Chart";
const guidance = vi.hoisted(() => vi.fn(() => ({ data: undefined })));
vi.mock("../../ui/use-chart-guidance", () => ({ useChartGuidance: guidance }));
vi.mock("../../ui/Chart", () => ({ default: () => null }));
afterEach(() => {
  cleanup();
  guidance.mockClear();
});
it("requests a provider plan when the page filters to one marketplace", () => {
  render(
    <Chart
      id="sales.daily"
      label="Выручка"
      values={[1]}
      period={["2026-10-01", "2026-10-31"]}
      reportQuery={{
        source: "system",
        metrics: ["revenue"],
        filters: { provider: ["wb"] },
        period: { since: "2026-10-01", until: "2026-10-31" },
        limit: 1000,
      }}
    />,
  );
  expect(guidance).toHaveBeenLastCalledWith(
    ["2026-10-01", "2026-10-31"],
    "revenue",
    "wb",
  );
});
