import { describe, expect, it } from "vitest";
import { describeAnomaly } from "./anomaly-model";

describe("U22 anomaly rows say what happened and what to do", () => {
  it("stockout: plain sentence, urgent, replenish link to the product", () => {
    const row = describeAnomaly({
      kind: "stockout",
      object: "Мармелад ассорти · wb",
      metric: "stock",
      value: "0",
      expected: "83",
      z: null,
      day: "2026-11-10",
      href: "/supply?tab=stock&sku=abc",
    }, true);
    expect(row.title).toBe("Остаток WB упал до 0 (накануне 83 шт.): Мармелад ассорти");
    expect(row.name).toBe("Мармелад ассорти");
    expect(row.event).toBe("Остаток WB упал до 0 (накануне 83 шт.)");
    expect(row.action).toContain("пополнить");
    expect(row.severity).toBe("срочно");
    expect(row.href).toBe("/supply?tab=replenishment&selected=abc");
  });
  it("sales: direction, usual level and severity by deviation", () => {
    const row = describeAnomaly({
      kind: "sales",
      object: "Гранола · ozon",
      metric: "units",
      value: "3",
      expected: "20.5",
      z: -6,
      day: "2026-11-10",
      href: "/sales?sku=g&provider=ozon",
    }, false);
    expect(row.title).toContain("Продажи Ozon упали до 3 шт.");
    expect(row.title).toContain("обычно 20,5 шт.");
    expect(row.basis).toBe("Обычно — среднее за 28 дней до этой даты");
    expect(row.severity).toBe("сильное отклонение");
  });
});
