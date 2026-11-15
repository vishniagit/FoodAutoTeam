import { describe, expect, it } from "vitest";
import {
  blockEdits,
  canWrite,
  display,
  parseCell,
  photoUrl,
  type Column,
  type Row,
} from "./model";
const col = (
  type: Column["type"],
  key = "value",
  config: Record<string, unknown> = {},
): Column => ({
  id: key,
  key,
  title: key,
  type,
  config,
  version: 1,
  position: 0,
  width: 160,
  hidden: false,
});
const row: Row = { id: "row", position: 1, version: 3, cells: { value: 10 } };
describe("typed table edits", () => {
  it("accepts gallery images without executable schemes or URL credentials", () => {
    expect(photoUrl("/icon-192.png")).toBe("/icon-192.png");
    expect(photoUrl("https://images.example.test/product.webp")).toBe(
      "https://images.example.test/product.webp",
    );
    expect(photoUrl("javascript:alert(1)")).toBeNull();
    expect(photoUrl("https://name:secret@example.test/photo.png")).toBeNull();
    expect(photoUrl("//example.test/photo.png")).toBeNull();
  });
  it("keeps kopecks exact, including negative values and localized paste", () => {
    expect(parseCell(col("money"), "1 234,56 ₽")).toBe(123456);
    expect(parseCell(col("money"), "-0,01")).toBe(-1);
    expect(parseCell(col("money"), "0")).toBe(0);
    expect(() => parseCell(col("money"), "1.005")).toThrow();
    expect(() => parseCell(col("money"), "Infinity")).toThrow();
  });
  it("validates dates, choices, multi-selection and nonfinite numbers", () => {
    expect(parseCell(col("date"), "29.02.2024")).toBe("2024-02-29");
    expect(() => parseCell(col("date"), "29.02.2026")).toThrow();
    expect(parseCell(col("select", "s", { choices: ["Да"] }), "Да")).toBe("Да");
    expect(() =>
      parseCell(col("select", "s", { choices: ["Да"] }), "Нет"),
    ).toThrow();
    expect(
      parseCell(col("multiselect", "s", { choices: ["А", "Б"] }), "А, Б"),
    ).toEqual(["А", "Б"]);
    expect(parseCell(col("number"), "1,125")).toBe("1.125");
    expect(() => parseCell(col("number"), "NaN")).toThrow();
  });
  it("builds one bounded batch and skips computed or unloaded cells", () => {
    const columns = [col("money"), col("formula", "f")];
    expect(
      blockEdits(
        columns,
        [row],
        [0, 0],
        [
          ["1,23", "do not write"],
          ["9", "x"],
        ],
      ),
    ).toEqual([{ row_id: "row", key: "value", value: 123 }]);
    expect(() =>
      blockEdits(
        [col("number")],
        Array.from({ length: 2001 }, () => row),
        [0, 0],
        Array.from({ length: 2001 }, () => ["1"]),
      ),
    ).toThrow();
  });
  it("distinguishes missing data from zero and enforces system read-only", () => {
    expect(display(col("money"), null)).toBe("—");
    expect(display(col("money"), 0)).toContain("0 ₽");
    const me = { id: "owner", roles: ["head"], permissions: ["tables.write"] };
    const table = {
      id: "t",
      name: "T",
      description: "",
      owner: "owner",
      version: 1,
      acl: { read: [], write: [] },
      source_kind: "system" as const,
    };
    expect(canWrite(table, me)).toBe(false);
    expect(canWrite({ ...table, source_kind: "user" }, me)).toBe(true);
    expect(
      canWrite({ ...table, source_kind: "user", owner: "other" }, me),
    ).toBe(false);
  });
});
