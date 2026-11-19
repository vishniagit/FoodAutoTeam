import { describe, expect, it } from "vitest";
import { count, decisionTone, host, ideaItem, isActive, lineAmount, missingKinds, pct, quotaLine, rub, type MarketReport } from "./market-model";

describe("market research model", () => {
  it("formats money, percents and counts in Russian", () => {
    expect(rub(1260)).toBe("1\u00a0260\u00a0₽");
    expect(rub(119.8)).toBe("120\u00a0₽");
    expect(rub(19.8)).toBe("19,8\u00a0₽");
    expect(rub(-12)).toBe("−12\u00a0₽");
    expect(rub(null)).toBe("—");
    expect(pct(18.64)).toBe("18,6\u00a0%");
    expect(count(3400)).toBe("3\u00a0400");
  });
  it("maps the verdict to a tone and links to a host", () => {
    expect(decisionTone("go")).toBe("success");
    expect(decisionTone("check")).toBe("warning");
    expect(decisionTone("no")).toBe("danger");
    expect(host("https://www.wildberries.ru/catalog/1/detail.aspx")).toBe("wildberries.ru");
    expect(host("https://честныйзнак.рф/business/")).toBe("честныйзнак.рф");
    expect(isActive({ status: "running" })).toBe(true);
    expect(isActive({ status: "done" })).toBe(false);
  });
  it("uses server line amounts and names missing cost kinds", () => {
    const report = {
      economics: { lines: [{ kind: "commission", label: "Комиссия", percent_of_price: 18.6, basis: "our_data" }], assumptions: [] },
      totals: { line_rub: [91] },
    } as unknown as MarketReport;
    expect(lineAmount(report, 0)).toBe(91);
    expect(lineAmount(report, 3)).toBeNull();
    expect(missingKinds({ raw: true, packaging: false, production: true, logistics: false, commission: true })).toEqual(["упаковка", "логистика"]);
  });
  it("builds an idea item and the quota line", () => {
    expect(ideaItem("i1", "Мармелад").kind).toBe("idea");
    const quota = { enabled: true, can_request: true, available: true, reason: null, daily_limit: 20, used_today: 3, remaining: 17, expected: "" };
    expect(quotaLine(quota)).toBe("Осталось исследований сегодня: 17 из 20");
    expect(quotaLine({ ...quota, reason: "выключено" })).toBe("выключено");
  });
});
