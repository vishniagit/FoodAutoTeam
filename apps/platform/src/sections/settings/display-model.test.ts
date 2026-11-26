import { expect, test } from "vitest";
import { displayFilters } from "./display-model";
import { money, moneyWithoutKopecks } from "../../lib/format";

test("converts display choices to opening filters including the Moscow month", () => {
  expect(displayFilters({}, new Date("2026-11-30T22:00:00Z"))).toEqual({});
  expect(displayFilters({
    "display.period": "Месяц",
    "display.compare": "Выключено",
    "display.provider": "Все площадки",
  }, new Date("2026-11-30T22:00:00Z"))).toEqual({ period: "2026-12", compare: "none", provider: "all" });
});

test("rounds money for display while keeping the regular formatter", () => {
  expect(money(1234.51)).toBe("1 234,51 ₽");
  expect(moneyWithoutKopecks(1234.51)).toBe("1 235 ₽");
  expect(moneyWithoutKopecks(null)).toBe(money(null));
});
