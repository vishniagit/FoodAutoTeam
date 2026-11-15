import { describe, expect, it } from "vitest";
import {
  deadlineLabel,
  defaults,
  jobReply,
  queryFilters,
  ratingSeries,
  readyReplies,
  type Item,
  type Job,
} from "./model";
const item = {
  id: "fact:one",
  version: 3,
  answered: false,
  deadline: null,
} as Item;
describe("feedback safety and truthful missing data", () => {
  it("translates all persisted filters to API parameters", () => {
    expect(queryFilters(defaults)).toEqual({
      provider: undefined,
      kind: undefined,
      rating: undefined,
      product: undefined,
      unanswered: undefined,
      overdue: undefined,
      since: undefined,
      until: undefined,
    });
    expect(
      queryFilters({
        ...defaults,
        provider: "ym",
        kind: "question",
        rating: "2",
        unanswered: true,
        deadline: "pending",
        product: "sku",
        since: "2026-10-01",
      }),
    ).toMatchObject({
      provider: "ym",
      kind: "question",
      rating: 2,
      unanswered: true,
      overdue: false,
      product: "sku",
      since: "2026-10-01",
    });
  });
  it("requires review of every text at the current source version", () => {
    const valid = { text: "Спасибо!", reviewed: true, version: 3, missing: [] };
    expect(readyReplies([item], { [item.id]: valid })).toBe(true);
    expect(readyReplies([], {})).toBe(false);
    for (const patch of [
      { reviewed: false },
      { version: 2 },
      { text: " " },
      { text: "x".repeat(5001) },
    ])
      expect(readyReplies([item], { [item.id]: { ...valid, ...patch } })).toBe(
        false,
      );
    expect(
      readyReplies([{ ...item, answered: true }], { [item.id]: valid }),
    ).toBe(false);
  });
  it("only accepts completed AI results", () => {
    expect(
      jobReply({
        status: "queued",
        result: { text: "Не готов" },
      } as unknown as Job),
    ).toBeNull();
    expect(
      jobReply({ status: "done", result: { text: "Ответ" } } as unknown as Job),
    ).toBe("Ответ");
    expect(
      jobReply({ status: "done", result: { text: 5 } } as unknown as Job),
    ).toBeNull();
  });
  it("does not invent deadlines or fill missing rating dates with zero", () => {
    expect(deadlineLabel(item)).toBe("—");
    expect(
      deadlineLabel(
        { ...item, deadline: "2026-11-15T12:30:00Z" },
        Date.parse("2026-11-15T12:00:00Z"),
      ),
    ).toBe("0 ч 30 мин");
    const { days, series } = ratingSeries([
      {
        provider: "wb",
        count: 1,
        average: "4",
        unanswered: 1,
        unanswered_share: "100",
        rating_trend: [{ day: "2026-10-01", average: "4", count: 1 }],
      },
      {
        provider: "ozon",
        count: 1,
        average: "2",
        unanswered: 0,
        unanswered_share: "0",
        rating_trend: [{ day: "2026-10-02", average: "2", count: 1 }],
      },
    ]);
    expect(days).toEqual(["2026-10-01", "2026-10-02"]);
    expect(series.map((s) => s.values)).toEqual([
      [4, null],
      [null, 2],
    ]);
  });
});
