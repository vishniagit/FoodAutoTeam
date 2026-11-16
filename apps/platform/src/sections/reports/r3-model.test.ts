import { describe, expect, it } from "vitest";
import { resolvePeriod, rulePeriod, type Rule } from "./period-model";
import { stepSummary } from "./builder-model";
import { widgetsToLayout, layoutToWidgets } from "./dashboard-model";
import { moveBlock } from "../../experience/model";
import type { Catalog, Query, Widget } from "./model";
const now = new Date("2026-11-15T22:00:00Z"); // Already November 16 in Moscow.
describe("R3 period rules", () => {
  it.each([
    ["yesterday", "2026-11-15", "2026-11-15"],
    ["last_7_days", "2026-11-09", "2026-11-15"],
    ["last_30_days", "2026-10-17", "2026-11-15"],
    ["last_90_days", "2026-08-18", "2026-11-15"],
    ["current_month", "2026-11-01", "2026-11-16"],
    ["previous_month", "2026-10-01", "2026-10-31"],
    ["current_quarter", "2026-10-01", "2026-11-16"],
    ["previous_quarter", "2026-07-01", "2026-09-30"],
    ["year_to_date", "2026-01-01", "2026-11-16"],
    ["previous_year", "2025-01-01", "2025-12-31"],
  ])("resolves %s on the Moscow calendar", (relative, since, until) => {
    expect(rulePeriod(relative as Rule, now)).toEqual({
      since,
      until,
      relative,
    });
  });
  it("reopens stored rules with today's dates and preserves fixed dates", () => {
    expect(
      resolvePeriod(
        { since: "2000-01-01", until: "2000-01-01", relative: "last_30_days" },
        now,
      ),
    ).toEqual(rulePeriod("last_30_days", now));
    const fixed = { since: "2024-02-01", until: "2024-02-29" };
    expect(resolvePeriod(fixed, now)).toEqual(fixed);
    expect(
      rulePeriod("previous_month", new Date("2024-03-01T10:00:00Z")),
    ).toMatchObject({ since: "2024-02-01", until: "2024-02-29" });
    expect(
      rulePeriod("previous_quarter", new Date("2026-01-01T10:00:00Z")),
    ).toMatchObject({ since: "2025-10-01", until: "2025-12-31" });
  });
});
it("summarizes all three steps using catalog labels and the stored rule", () => {
  const query: Query = {
    source: "system",
    metrics: ["revenue", "units"],
    dimensions: ["provider"],
    period: rulePeriod("last_30_days", now),
    compare: "previous_period",
    limit: 50,
  };
  const catalog = {
    metrics: [
      { key: "revenue", name: "Выручка" },
      { key: "units", name: "Штуки" },
    ],
    dimensions: [{ key: "provider", name: "площадкам" }],
  } as Catalog;
  expect(stepSummary(query, catalog, "pivot")).toEqual([
    "Выручка, Штуки",
    "по площадкам · 30 дней · к прошлому периоду",
    "Сводная · 50 строк",
  ]);
});
describe("R3 ScreenLayout coordinates", () => {
  const widgets: Widget[] = [
    { report_id: "kpi", x: 0, y: 0, width: 12, height: 2 },
    { report_id: "line", x: 0, y: 2, width: 8, height: 5 },
    { report_id: "bar", x: 8, y: 2, width: 4, height: 5 },
  ];
  it("round-trips starter widths and grid positions", () => {
    expect(layoutToWidgets(widgets, widgetsToLayout(widgets))).toEqual(widgets);
  });
  it("persists reorder and resize, wraps a row and never overlaps", () => {
    const blocks = moveBlock(widgetsToLayout(widgets), "widget:2", 0).map(
      (b) => (b.id === "widget:2" ? { ...b, width: "half" as const } : b),
    );
    const saved = layoutToWidgets(widgets, blocks);
    expect(saved.map((w) => w.report_id)).toEqual(["bar", "kpi", "line"]);
    expect(saved.map((w) => [w.x, w.y, w.width])).toEqual([
      [0, 0, 6],
      [0, 5, 12],
      [0, 7, 8],
    ]);
    expect(layoutToWidgets(saved, widgetsToLayout(saved))).toEqual(saved);
  });
});
