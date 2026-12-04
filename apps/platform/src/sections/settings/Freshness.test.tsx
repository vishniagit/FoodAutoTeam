import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { ProvisionalDays } from "../sales/ProvisionalDays";
import { Freshness, StreamState } from "./Freshness";

it("uses one status for a quota pause and highlights it if data is stale", () => {
  const { rerender } = render(<StreamState state="rate_limit" />);
  expect(screen.getByText("Площадка ограничила запросы").classList.contains("neutral")).toBe(true);
  expect(screen.queryByText("Данные устарели")).toBeNull();
  rerender(<StreamState state="rate_limit" stale />);
  expect(screen.getByText("Площадка ограничила запросы").classList.contains("warning")).toBe(true);
  expect(screen.queryByText("Данные устарели")).toBeNull();
});

it("uses Moscow time and gives the financial coverage date separately", () => {
  render(<Freshness data={{
    tokens: {}, limits_reason: "", write_access: {}, sources: [],
    streams: [{ provider: "wb", kind: "finance", name: "Финансы", state: "rate_limit", interval_minutes: 1440,
      stale: false, last_success_at: "2026-11-26T18:00:00Z", next_attempt_at: "2026-11-26T21:14:00Z",
      data_through: "2026-11-23", reason: "WB даёт базовому токену 2 запроса в сутки." }],
  }} />);
  const table = within(screen.getByRole("table", { name: "Свежесть данных по площадкам" }));
  expect(table.getByText(/27\.11\.2026.*00:14/)).toBeTruthy();
  expect(table.getByText("23.11.2026")).toBeTruthy();
  expect(table.getByText(/2 запроса в сутки/)).toBeTruthy();
});

it("labels each channel's actual provisional dates", () => {
  render(<ProvisionalDays points={[
    { provider: "wb", day: "2026-11-26", provisional: true },
    { provider: "wb", day: "2026-11-25", provisional: true },
    { provider: "ozon", day: "2026-11-25", provisional: false },
    { provider: "ozon", day: "2026-11-26", provisional: true },
  ]} />);
  expect(screen.getByText(/Данные дополняются/).textContent).toContain("WB · 25.11.2026 – 26.11.2026, Ozon · 26.11.2026");
});

it("shows one stale 1С state and omits the next run of disabled ads", () => {
  render(<Freshness data={{
    tokens: {}, limits_reason: "", write_access: {},
    sources: [{ provider: "onec", name: "Склад 1С", state: "stale", stale: true, reason: "Проверьте обмен в 1С." }],
    streams: [{ provider: "ozon", kind: "ads", name: "Реклама", state: "off", interval_minutes: 60,
      stale: false, last_success_at: null, next_attempt_at: "2026-11-26T21:14:00Z" }],
  }} />);
  const source = within(screen.getByRole("table", { name: "Свежесть данных склада и таблиц" }));
  expect(source.getAllByText("Данные устарели")).toHaveLength(1);
  expect(source.queryByText("Работает")).toBeNull();
  expect(screen.queryByText(/27\.11\.2026.*00:14/)).toBeNull();
});
