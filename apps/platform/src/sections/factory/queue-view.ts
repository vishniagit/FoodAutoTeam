import type { components } from "../../api/schema";
type Card = components["schemas"]["MyDay"]["content_queue"][number];
type Item = components["schemas"]["FactoryQueue"]["items"][number];
export const designIssue = (code: string) =>
  /photo|image|infographic/.test(code);
export function attentionQueue(
  cards: Card[],
  queue: Item[],
  designOnly: boolean,
): Item[] {
  return cards
    .filter(
      (card) =>
        !designOnly || card.issues.some((issue) => designIssue(issue.code)),
    )
    .map<Item>((card) => {
      const existing = card.sku_id
        ? queue.find(
            (item) =>
              item.sku_id === card.sku_id &&
              item.provider === card.provider &&
              !item.action_id,
          )
        : undefined;
      return {
        ...existing,
        id: `${card.provider}:${card.external_id}`,
        sku_id: card.sku_id ?? null,
        provider: card.provider,
        title: card.name,
        next_step: card.issues.some((issue) => designIssue(issue.code))
          ? "photos"
          : !card.description_length
            ? "content"
            : "validation",
        stage: card.issues.some((issue) => designIssue(issue.code))
          ? "photos"
          : !card.description_length
            ? "content"
            : "validation",
        status: "waiting",
      };
    });
}
