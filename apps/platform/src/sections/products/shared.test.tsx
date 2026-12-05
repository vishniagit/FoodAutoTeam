import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { LossValue } from "./LostRevenue";
import { Value } from "./shared";
afterEach(cleanup);

it("keeps unknown money as a dash with an accessible reason", () => {
  render(
    <Value
      value={{
        value: null,
        known_value: "123",
        complete: false,
        reason: "Нет полной базы",
      }}
      currency
    />,
  );
  expect(
    screen.getByRole("button", { name: "Нет полной базы" }).textContent,
  ).toBe("—");
  expect(screen.queryByText(/123/)).toBeNull();
});

it("shows a dated partial stock as a lower bound, with its caveat", () => {
  render(
    <Value
      snapshotAt="2026-11-14T00:00:00Z"
      value={{
        value: null,
        known_value: "18",
        complete: false,
        reason: "Не все кабинеты загружены",
      }}
    />,
  );
  expect(screen.getByText("≥ 18").title).toContain("14.11.2026");
  expect(screen.getByText("≥ 18").title).toContain("Не все кабинеты загружены");
});

it("preserves a confirmed zero in a saved stock snapshot", () => {
  render(
    <Value
      snapshotAt="2026-11-14T00:00:00Z"
      value={{ value: "0", known_value: "0", complete: true }}
    />,
  );
  expect(screen.getByText("0").title).toContain("14.11.2026");
});

it("shows a missing estimate instead of zero when some marketplace cards were excluded", () => {
  const zero = { value: "0.00", known_value: "0.00", complete: true, reason: null };
  render(<LossValue value={{ amount: zero, units: zero, excluded_offers: 2 }} finance />);
  expect(screen.getByRole("button", { name: "Без оценки" })).toBeDefined();
  expect(screen.queryByText(/0,00/)).toBeNull();
});
