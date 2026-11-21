import { expect, test } from "vitest";
import { formatValue, matchesCalculation, parseValue, inputValue, type CalcParameter } from "./calculation-model";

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
