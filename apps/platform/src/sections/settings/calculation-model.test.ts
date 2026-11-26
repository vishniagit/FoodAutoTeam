import { expect, test } from "vitest";
import { batch, formatValue, matchesCalculation, parseValue, inputValue, type CalcParameter } from "./calculation-model";

const parameter: CalcParameter = {
  key: "ads.target_cpo",
  label: "Целевой CPO нового правила",
  kind: "money",
  unit: "₽",
  default: null,
  value: null,
  minimum: "0.01",
  maximum: "1000000000",
  step: "0.01",
  options: [],
  description: "",
  screen: "",
  changed: false,
  changed_by: null,
  changed_at: null,
  uses: [],
  scopes: [],
  marketplaces: {},
};

test("accepts exact money in Russian and decimal notation and formats values", () => {
  expect(parseValue(parameter, "1 200,50")).toBe("1200.5");
  expect(parseValue(parameter, "1200.50")).toBe("1200.5");
  expect(parseValue(parameter, "")).toBeNull();
  expect(parseValue(parameter, "1,234")).toBeUndefined();
  expect(parseValue(parameter, "0")).toBeUndefined();
  expect(formatValue(parameter, "1200.50")).toBe("1 200,5 ₽");
  expect(inputValue("1200.5")).toBe("1200,5");
});

test("validates integer steps and searches case-insensitively by name", () => {
  const integer = { ...parameter, kind: "days", minimum: "2", maximum: "10", step: "2", default: 4 } as const;
  expect(parseValue(integer, "4,0")).toBe(4);
  expect(parseValue(integer, "5")).toBeUndefined();
  expect(parseValue(integer, "")).toBeUndefined();
  expect(matchesCalculation(parameter, "  цЕЛЕВОЙ cpo")).toBe(true);
  expect(matchesCalculation(parameter, "Автопилот")).toBe(false);
});

test("searches the parameter key and description", () => {
  expect(matchesCalculation({ ...parameter, description: "Начальная стоимость заказа" }, "стоимость")).toBe(true);
  expect(matchesCalculation(parameter, "ads.target")).toBe(true);
});

test("normalizes the dictionary structure for a stable preview", () => {
  const json = { ...parameter, kind: "json", default: "{}" } as const;
  expect(parseValue(json, '{ "z": 1, "a": {"d": 4,"b": 2} }')).toBe('{"a":{"b":2,"d":4},"z":1}');
  expect(parseValue(json, '[]')).toBeUndefined();
  expect(parseValue(json, '{')).toBeUndefined();
});

test("sends selected imports as one company and marketplace batch", () => {
  expect(batch(4, [
    { key: "products.lost_days", scope: "", before: 28, after: 14, reset: false, before_override: false, after_override: true },
    { key: "products.lost_days", scope: "wb", before: 7, after: 14, reset: true, before_override: true, after_override: false },
    { key: "ads.target_cpo", scope: "ozon", before: "200", after: null, reset: false, before_override: false, after_override: true },
  ], new Set(["wb/products.lost_days", "ozon/ads.target_cpo"]))).toEqual({
    version: 4,
    changes: {},
    scoped: [
      { key: "products.lost_days", scope: "wb", reset: true },
      { key: "ads.target_cpo", scope: "ozon", reset: false, value: null },
    ],
  });
});
