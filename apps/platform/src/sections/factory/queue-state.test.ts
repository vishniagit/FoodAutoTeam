import { expect, it } from "vitest";
import {
  filterAddress,
  readFilters,
  wizardStep,
  itemAddress,
  type QueueItem,
} from "./queue-state";
it("maps each server next step to the actual wizard including the P7 preview", () => {
  expect(
    ["photos", "content", "validation", "confirmation", "status"].map((next) =>
      wizardStep(next as QueueItem["next_step"]),
    ),
  ).toEqual([2, 1, 3, 4, 4]);
  expect(wizardStep(undefined)).toBe(1);
});
it("round trips filters and cursor in the address, preserves attention, resets cursor when filters change", () => {
  const params = new URLSearchParams("tab=queue&source=attention&cursor=old");
  const href = filterAddress(params, {
    stage: "photos",
    provider: "ozon",
    assignee: "artist",
    has_issues: true,
    only_attention: true,
    q: "Гранола & орехи",
  });
  const next = new URL(href, "https://example.test").searchParams;
  expect(readFilters(next)).toEqual({
    stage: "photos",
    provider: "ozon",
    assignee: "artist",
    has_issues: true,
    only_attention: true,
    q: "Гранола & орехи",
    cursor: undefined,
  });
  expect(next.get("source")).toBe("attention");
  expect(
    readFilters(
      new URL(filterAddress(next, { cursor: "next" }), "https://example.test")
        .searchParams,
    ).cursor,
  ).toBe("next");
  expect(
    readFilters(
      new URLSearchParams("stage=wrong&provider=no&has_issues=false"),
    ),
  ).toMatchObject({ stage: "", provider: "", has_issues: false });
});
it("opens the selected SKU, provider and exact action preview without an automatic write", () => {
  const item: QueueItem = {
    id: "draft",
    sku_id: "sku",
    title: "Товар",
    provider: "wb",
    stage: "confirmation",
    status: "draft",
    action_id: "draft",
    next_step: "confirmation",
  };
  expect(itemAddress(item)).toBe(
    "/factory?tab=wizard&sku=sku&step=5&provider=wb&action=draft",
  );
  expect(itemAddress({ ...item, sku_id: null, task_id: "t/1" })).toBe(
    "/tasks/t%2F1",
  );
});
