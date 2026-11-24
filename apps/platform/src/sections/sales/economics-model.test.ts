import { describe, expect, it } from "vitest";
import type { components } from "../../api/schema";
import { factPeriod, freezeRequest, rateRows, rateSource } from "./economics-model";

const source = {
  kind: "sku",
  label: "Факты SKU 22.08–20.11",
  since: "2026-08-22",
  until: "2026-11-20",
} as const;
const row: components["schemas"]["ResolvedRates"] = {
  sku_id: "sku",
  name: "Мармелад",
  code: "MS7",
  provider: "ozon",
  source,
  fees_pct: { value: "12.1234", source },
  storage_per_unit: { value: "0.00", source },
  freeze_token: "a".repeat(64),
};

describe("economics rates", () => {
  it("formats the inclusive window from the API", () => {
    expect(factPeriod(["2026-08-26", "2026-11-23"])).toBe("Ставки рассчитаны за 26.08–23.11.2026 (90 дней по фактам)");
    expect(factPeriod(["2026-12-31", "2027-01-01"])).toBe("Ставки рассчитаны за 31.12.2026–01.01.2027 (2 дня по фактам)");
  });
  it("shows factual dates, monetary precision, and known zeros", () => {
    expect(rateSource(source)).toBe("Факты SKU · 22.08.2026–20.11.2026");
    const [commission, logistics, , storage] = rateRows(row);
    expect(commission.value).toMatch(/^12,1234\s%$/);
    expect(logistics.value).toBe("Нет данных");
    expect(storage.value).toMatch(/^0,00\s₽$/);
  });

  it("sends only selectable rows with their original rate token", () => {
    expect(freezeRequest([row, { ...row, provider: "wb", freeze_token: null }])).toEqual([
      { sku_id: "sku", provider: "ozon", freeze_token: row.freeze_token },
    ]);
  });
});
