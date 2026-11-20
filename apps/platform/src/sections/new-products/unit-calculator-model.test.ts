import { expect, it } from "vitest";
import { calculatorInputs, decimalInput, type CalculatorInputs } from "./unit-calculator-model";

const draft: CalculatorInputs = {
  price: " 601,02 ", discount: "10", discount_kind: "seller", cost: "200",
  packaging: "0", scheme: "fbs", commission: "10", logistics: "20", storage: "0",
  turnover_days: "30", buyout: "0", reverse_logistics: "10", ads: "6", tax: "usn6",
  vat: 7, fulfillment: "10.123456", target_margin: "",
};
it("sends exact strings and preserves zero buyout for the server calculation", () => {
  expect(calculatorInputs(draft)).toMatchObject({ price: "601.02", buyout: "0", fulfillment: "10.123456", target_margin: null });
  expect(calculatorInputs({ ...draft, price: "0" })?.price).toBe("0");
});

it("rejects missing values, out-of-range rates and excessive precision", () => {
  expect(calculatorInputs({ ...draft, cost: "" })).toBeNull();
  expect(calculatorInputs({ ...draft, commission: "100,01" })).toBeNull();
  expect(decimalInput("0.0000001", 100)).toBeNull();
  expect(decimalInput("1e2", 100)).toBeNull();
});
