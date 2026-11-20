import { describe, expect, it } from "vitest";
import { moveTrigger, validTriggers, type TriggerRow } from "./ReplyTriggers";
import { displayMoney, oneDecimal } from "../sales/PriceRules";

const match: TriggerRow = {
  key: "first",
  template_code: "photo",
  kind: "review",
  media: "photo",
  brand: "SlimTeam",
  category: "",
  min_rating: 4,
  max_rating: 5,
};
const fallback: TriggerRow = { ...match, key: "second", template_code: "default", kind: "any" };

describe("MS2 rule controls", () => {
  it("keeps explicit priority and validates star ranges", () => {
    expect(moveTrigger([match, fallback], 1, -1)).toEqual([fallback, match]);
    expect(moveTrigger([match, fallback], 0, -1)).toEqual([match, fallback]);
    expect(validTriggers([match, fallback])).toBe(true);
    expect(validTriggers([{ ...match, max_rating: 3 }])).toBe(false);
    expect(validTriggers([{ ...match, template_code: "" }])).toBe(false);
  });

  it("formats monetary values to kopecks and margins to one digit", () => {
    expect(displayMoney("1234.5").replace(/\s/g, " ")).toBe("1 234,50 ₽");
    expect(displayMoney(null)).toBe("Нет данных");
    expect(oneDecimal("15.05")).toBe("15,1");
  });
});
