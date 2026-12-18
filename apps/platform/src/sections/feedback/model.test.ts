import { describe, expect, it } from "vitest";
import {
  ageHours,
  ageLabel,
  feedbackCounts,
  productReviews,
  sortedFeed,
  acceptGenerated,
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

describe("review workspace", () => {
  const now = Date.parse("2026-12-15T12:00:00Z");
  const row: Item = {
    ...item,
    account_id: "one",
    provider: "wb",
    kind: "review",
    name: "Орех",
    created_at: "2026-12-14T12:00:00Z",
    rating: 1,
    external_sku: "42",
  };
  const rows: Item[] = [
    {
      ...row,
      id: "two",
      kind: "question",
      rating: null,
      created_at: "2026-12-15T11:00:00Z",
    },
    row,
    { ...row, id: "three", answered: true, account_id: "other", rating: 2 },
  ];
  it("counts only unanswered items, with no synthetic date or rating", () => {
    expect(feedbackCounts(rows, now)).toEqual({ open: 2, low: 1, waiting: 1 });
    expect(ageHours({ ...row, created_at: "unknown" }, now)).toBeNull();
    expect(feedbackCounts([], now)).toEqual({ open: 0, low: 0, waiting: 0 });
  });
  it("does not combine lookalike names or marketplace articles across accounts", () => {
    expect(productReviews(rows, row)).toEqual({
      total: 1,
      rated: 1,
      low: 1,
      open: 1,
    });
    expect(productReviews(rows, { ...row, account_id: null }).total).toBe(0);
    expect(
      productReviews(
        rows.map((r) => ({ ...r, sku_id: "same" })),
        { ...row, sku_id: "same" },
      ).total,
    ).toBe(2);
  });
  it("searches visible data and sorts without changing the source", () => {
    expect(sortedFeed(rows, "ОРЕХ", "lowest")[0].id).toBe(row.id);
    expect(sortedFeed(rows, "42", "oldest")[0].id).toBe(row.id);
    expect(sortedFeed(rows, "nothing", "latest")).toEqual([]);
    expect(rows[0].id).toBe("two");
  });
  it("keeps a manual draft when an AI request finishes in the background", () => {
    const reply = {
      text: "Спасибо!",
      version: 3,
      reviewed: false,
      missing: [],
    };
    const manual = { [row.id]: { ...reply, text: "Уточним детали" } };
    expect(acceptGenerated(manual, row, reply)).toBe(manual);
    expect(acceptGenerated({}, row, reply)[row.id]).toEqual(reply);
    expect(ageLabel(0)).toBe("<1 ч");
    expect(ageLabel(30)).toBe("30 ч");
    expect(ageLabel(332)).toBe("13 дн.");
    expect(sortedFeed([rows[2], rows[0], row], "", "open")).toEqual([
      row,
      rows[0],
      rows[2],
    ]);
  });
});
