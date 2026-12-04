import { describe, expect, it } from "vitest";
import {
  canClose,
  eligibleCodes,
  exactAmount,
  number,
  previousMonths,
  rowState,
  totalHint,
  totalValue,
  validMonths,
  type PnlTotal,
} from "./model";
import { f } from "./copy";
describe("финансовые границы отображения", () => {
  const total = {
    amount: null,
    draft_amount: "1143283.67",
    complete: false,
    known_count: 10,
    row_codes: Array.from({ length: 13 }, (_, i) => String(i)),
  } as PnlTotal;
  it("показывает известный предварительный результат и полноту, но не выдаёт его за финальный", () => {
    expect(totalValue(total)).toBe("1143283.67");
    expect(totalHint(total)).toBe("Предварительно · суммы есть по 10 из 13 статей");
    expect(
      totalValue({ ...total, known_count: 0, draft_amount: "0.00" }),
    ).toBeNull();
    expect(totalValue({ ...total, amount: "0.00", known_count: 13 })).toBe(
      "0.00",
    );
  });
  it("сохраняет подтверждённый ноль, пропуски и документальные блокеры", () => {
    const row = {
      complete: false,
      amount: null,
      issues: [],
      manual_stale: false,
    };
    expect(rowState(row).label).toBe(f.missing);
    expect(rowState({ ...row, complete: true, amount: "0.00" }).label).toBe(
      f.confirmed,
    );
    expect(rowState({ ...row, amount: "5.00", manual_stale: true }).label).toBe(
      f.documents,
    );
    expect(rowState({ ...row, amount: "5.00" }).label).toBe(f.preliminary);
    expect(number(null)).toBeNull();
    expect(number("")).toBeNull();
    expect(number(false)).toBeNull();
    expect(number("0.00")).toBe(0);
  });
  it("сохраняет ввод в копейках строкой и отклоняет лишнюю точность", () => {
    expect(exactAmount("1 234,01")).toBe("1234.01");
    expect(exactAmount("-0,02")).toBe("-0.02");
    for (const value of ["1.001", "Infinity", "1e3", "", "12 руб", "1,2,3"])
      expect(exactAmount(value)).toBeNull();
  });
  it("сравнивает до двенадцати разных месяцев, включая переход года", () => {
    expect(previousMonths("2026-01", 3)).toEqual([
      "2025-11",
      "2025-12",
      "2026-01",
    ]);
    expect(validMonths(["2026-10", "2026-09"])).toBe(true);
    for (const values of [
      [],
      ["2026-13"],
      ["2026-10", "2026-10"],
      Array.from(
        { length: 13 },
        (_, i) => `2026-${String(i + 1).padStart(2, "0")}`,
      ),
    ])
      expect(validMonths(values)).toBe(false);
  });
  it("не даёт закрыть месяц без head или разрешения сервера", () => {
    expect(canClose({ roles: ["head"] }, { can_close: false })).toBe(false);
    expect(canClose({ roles: ["finance"] }, { can_close: true })).toBe(false);
    expect(canClose({ roles: ["admin"] }, { can_close: true })).toBe(false);
    expect(canClose({ roles: ["head"] }, { can_close: true })).toBe(true);
  });
  it("выбирает для применения только новые и изменённые подтверждённые строки из items", () => {
    expect(
      eligibleCodes([
        { code: "a", state: "new" },
        { code: "b", state: "changed" },
        { code: "c", state: "same" },
        { code: "d", state: "unmatched" },
        { code: "a", state: "new" },
        { code: "e", state: "conflict" },
      ]),
    ).toEqual(["a", "b"]);
  });
});
