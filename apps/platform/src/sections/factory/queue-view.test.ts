import { expect, it } from "vitest";
import type { components } from "../../api/schema";
import { attentionQueue, designIssue } from "./queue-view";
type Card = components["schemas"]["MyDay"]["content_queue"][number];
const card = (id: string, issues: string[]): Card => ({
  sku_id: id,
  external_id: id,
  provider: "wb",
  name: `Товар ${id}`,
  photo_url: null,
  photos: 2,
  description_length: 1000,
  rating: { value: null, complete: false, reason: null },
  issues: issues.map((code) => ({ code, title: code, level: "warning" })),
  fields: [],
});
it("keeps only photo work for the designer, including cards with too few photos", () => {
  const cards = [
    card("photo", ["few_photos", "missing_attributes"]),
    card("document", ["bad_document"]),
    card("empty", ["no_photos"]),
  ];
  const items = attentionQueue(cards, [], true);
  expect(items.map((item) => item.sku_id)).toEqual(["photo", "empty"]);
  expect(items.every((item) => item.stage === "photos")).toBe(true);
  expect(designIssue("missing_attributes")).toBe(false);
});
it("opens all home attention cards without mixing action drafts into the count", () => {
  const cards = [card("one", ["few_photos"]), card("two", ["bad_document"])];
  const queue = [
    {
      id: "task",
      sku_id: "one",
      title: "Фото",
      provider: "wb",
      next_step: "photos" as const,
      stage: "photos" as const,
      status: "waiting",
      task_id: "assigned",
    },
    {
      id: "action",
      sku_id: "one",
      title: "Черновик",
      provider: "wb",
      next_step: "confirmation" as const,
      stage: "confirmation" as const,
      status: "draft",
      action_id: "action",
    },
  ];
  const items = attentionQueue(cards, queue, false);
  expect(items).toHaveLength(cards.length);
  expect(items[0].task_id).toBe("assigned");
  expect(items.some((item) => item.action_id)).toBe(false);
});
