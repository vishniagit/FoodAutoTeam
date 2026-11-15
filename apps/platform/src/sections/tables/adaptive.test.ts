import { describe, expect, it } from "vitest";
import {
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
