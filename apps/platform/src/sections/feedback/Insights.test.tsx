import { render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Me } from "../../shell/model";

const state = vi.hoisted(() => ({
  chartLoaded: vi.fn(),
  ratingsLoaded: vi.fn(),
  data: undefined as unknown,
}));
vi.mock("@tanstack/react-query", async (original) => ({
  ...(await original<typeof import("@tanstack/react-query")>()),
  useQuery: () => ({ data: state.data, isPending: !state.data, error: null }),
}));
vi.mock("./RatingTrend", () => {
  state.ratingsLoaded();
  return { default: () => <div data-testid="loaded-ratings" /> };
});
vi.mock("../../ui/Chart", () => {
  state.chartLoaded();
  return { default: () => <div data-testid="loaded-chart" /> };
});

test("feedback loading renders before the chart module is requested", async () => {
  const { default: Insights } = await import("./Insights");
  const me = { prefs: {}, roles: ["head"] } as Me;
  const view = render(<Insights me={me} />);
  expect(state.chartLoaded).not.toHaveBeenCalled();
  expect(state.ratingsLoaded).not.toHaveBeenCalled();
  state.data = {
    providers: [
      {
        provider: "wb",
        average: "4.5",
        count: 2,
        unanswered: 1,
        unanswered_share: "50",
        rating_trend: [{ day: "2026-10-01", average: "4.5" }],
      },
    ],
    products: [],
    reason: null,
  };
  view.rerender(<Insights me={me} />);
  await waitFor(() =>
    expect(screen.getByTestId("loaded-chart")).toBeTruthy(),
  );
  expect(await screen.findByTestId("loaded-ratings")).toBeTruthy();
  expect(state.chartLoaded).toHaveBeenCalledOnce();
  expect(state.ratingsLoaded).toHaveBeenCalledOnce();
}, 30_000);
