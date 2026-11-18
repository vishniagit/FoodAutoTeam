import { describe, expect, it } from "vitest";
import { display } from "./model";
import {
  gridHeight,
  availableGridHeight,
  contentWidth,
  fitWidths,
  gridEntries,
  groupKey,
  layoutOf,
  orderedColumns,
  preset,
  rowHeight,
} from "./adaptive";
import type { Column, Row } from "./model";
const col = (
  key: string,
  type: Column["type"] = "text",
  position = 0,
): Column => ({
  id: key,
  key,
  title: key,
  type,
  position,
  version: 1,
  width: 160,
  hidden: false,
});
const rows: Row[] = [
  { id: "a", cells: { group: "А", n: 0 }, version: 1, position: 0 },
  { id: "b", cells: { group: null, n: null }, version: 1, position: 1 },
];
describe("adaptive table geometry and identity", () => {
  it("fills the workspace exactly, preserving type minima and maximum widths", () => {
    const fit = fitWidths(
      [col("n", "number"), col("m", "money"), col("t")],
      1000,
    );
    expect(Object.values(fit).reduce((a, b) => a + b, 0)).toBe(1000);
    expect(fit.n).toBeGreaterThanOrEqual(100);
    expect(fit.m).toBeGreaterThanOrEqual(132);
    expect(fit.t).toBeGreaterThanOrEqual(160);
    const min = fitWidths([col("n", "number"), col("t")], 100);
    expect(min).toEqual({ n: 100, t: 160 });
    expect(fitWidths([col("t")], 10000)).toEqual({ t: 2000 });
    expect(fitWidths([], 900)).toEqual({});
  });
  it("sizes visible data only and bounds very long content", () => {
    expect(contentWidth(col("n", "number"), rows, (s) => s.length * 10)).toBe(
      100,
    );
    expect(
      contentWidth(
        col("long"),
        [{ ...rows[0], cells: { long: "x".repeat(10000) } }],
        (s) => s.length * 10,
      ),
    ).toBe(600);
  });
  it("keeps row identity through grouping, nulls and collapsed groups", () => {
    const summary = {
      count: 2,
      version: 1,
      columns: {},
      groups: [
        { key: '"А"', value: "А", count: 1, columns: {} },
        { key: "null", value: null, count: 1, columns: {} },
      ],
    };
    const entries = gridEntries(rows, "group", summary, ['"А"']);
    expect(entries).toEqual([
      { group: summary.groups[0] },
      { group: summary.groups[1] },
      { row: rows[1] },
    ]);
    expect(groupKey(undefined)).toBe("null");
    expect(groupKey({ b: 2, a: ["А", null] })).toBe('{"a":["А",null],"b":2}');
  });
  it("preserves explicit order and applies density/zoom and presets", () => {
    const columns = [
      col("a", "text", 0),
      col("b", "text", 1),
      col("c", "text", 2),
    ];
    expect(orderedColumns(columns, ["c", "a"]).map((c) => c.key)).toEqual([
      "c",
      "a",
      "b",
    ]);
    expect(rowHeight("shell", "compact")).toBe(32);
    expect(rowHeight("shell", "spacious", 125)).toBe(70);
    expect(rowHeight("high", "compact", 80)).toBe(58);
    expect(preset("print", columns, layoutOf()).layout).toMatchObject({
      zoom: 80,
      wrap_columns: ["a", "b", "c"],
      freeze_columns: 0,
      summary: "sum",
    });
    expect(preset("full", columns, layoutOf()).hidden_columns).toEqual([]);
  });
});

describe("U22 grid height", () => {
  const base = { rowHeight: 48, headerHeight: 48, chrome: 18 };
  it("shows every row of a short table, not only the header", () => {
    // «Финансы площадок»: 4 rows were squeezed to a 61 px header-only canvas.
    const height = gridHeight({ ...base, rows: 4, available: 800 });
    expect(height).toBe(48 + 4 * 48 + 18);
    expect(Math.floor((height - 48 - 18) / 48)).toBeGreaterThanOrEqual(4);
  });
  it("caps a long table at the window and scrolls inside", () => {
    expect(gridHeight({ ...base, rows: 500, available: 700 })).toBe(700);
  });
  it("keeps about eight rows even when the window is tiny or measured 0", () => {
    expect(gridHeight({ ...base, rows: 500, available: 0 })).toBe(48 + 8 * 48 + 18);
    expect(availableGridHeight(0)).toBe(320);
    expect(gridHeight({ ...base, rows: 3, available: 0 })).toBe(48 + 3 * 48 + 18);
  });
  it("an empty table still has room for one row", () => {
    expect(gridHeight({ ...base, rows: 0, available: 800 })).toBe(48 + 48 + 18);
  });
});

describe("U22 cell formatting", () => {
  it("formats money, numbers, percents and marketplace codes", () => {
    expect(display({ type: "money", key: "revenue" }, 442293612)).toBe("4 422 936,12 ₽");
    expect(display({ type: "number" }, "1234567.5")).toBe("1 234 567,5");
    expect(display({ type: "percent" }, "12.5")).toBe("12,5 %");
    expect(display({ type: "text", key: "provider" }, "ozon")).toBe("Ozon");
    expect(display({ type: "text", key: "provider" }, "ym")).toBe("Яндекс Маркет");
    expect(display({ type: "text", key: "name" }, "ozon")).toBe("ozon");
  });
});
