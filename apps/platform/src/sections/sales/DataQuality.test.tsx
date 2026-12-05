import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { missingDates, SalesGaps } from "./DataQuality";

afterEach(cleanup);

it("distinguishes missing days from zero sales and offers a way to check the source", () => {
  const dates = ["2026-11-25", "2026-11-26", "2026-11-27"];
  const days = missingDates(dates, [{ values: [0, null, 20] }, { values: [10, 0, null] }]);
  expect(days).toEqual(["2026-11-26", "2026-11-27"]);
  render(<SalesGaps days={days} />);
  expect(screen.getByRole("status").textContent).toContain("Нет данных за 26.11.2026, 27.11.2026");
  expect(screen.getByRole("link").getAttribute("href")).toBe("/settings?tab=integrations");
});

it("leaves a complete period without a data warning", () => {
  const days = missingDates(["2026-11-25"], [{ values: [0] }]);
  render(<SalesGaps days={days} />);
  expect(screen.queryByRole("status")).toBeNull();
});
