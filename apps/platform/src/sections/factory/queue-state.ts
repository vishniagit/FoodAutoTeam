import type { components } from "../../api/schema";
export type QueueItem = components["schemas"]["QueueItem"];
export type Stage = QueueItem["stage"];
export type Filters = {
  stage: string;
  provider: string;
  assignee: string;
  has_issues: boolean;
  only_attention: boolean;
  q: string;
  cursor?: string;
};
export const stages: Stage[] = [
  "content",
  "photos",
  "validation",
  "confirmation",
  "status",
];
export function wizardStep(next: QueueItem["next_step"] | undefined): number {
  return (
    {
      photos: 2,
      content: 1,
      validation: 3,
      confirmation: 4,
      status: 4,
    } as const
  )[next ?? "content"];
}
export function readFilters(params: URLSearchParams): Filters {
  const stage = params.get("stage") ?? "";
  const provider = params.get("provider") ?? "";
  return {
    stage: stages.includes(stage as Stage) ? stage : "",
    provider: ["wb", "ozon", "ym"].includes(provider) ? provider : "",
    assignee: params.get("assignee") ?? "",
    has_issues: params.get("has_issues") === "true",
    only_attention: params.get("only_attention") === "true",
    q: params.get("q") ?? "",
    cursor: params.get("cursor") ?? undefined,
  };
}
export function filterAddress(
  params: URLSearchParams,
  patch: Partial<Filters>,
): string {
  const next = new URLSearchParams(params);
  if (!("cursor" in patch)) next.delete("cursor");
  for (const [key, value] of Object.entries(patch)) {
    if (value === "" || value === false || value == null) next.delete(key);
    else next.set(key, String(value));
  }
  next.set("tab", "queue");
  return "/factory?" + next;
}
export function itemAddress(item: QueueItem): string {
  if (!item.sku_id)
    return item.task_id
      ? `/tasks/${encodeURIComponent(item.task_id)}`
      : "/products?tab=matching";
  const next = new URLSearchParams({
    tab: "wizard",
    sku: item.sku_id,
    step: String(wizardStep(item.next_step) + 1),
  });
  if (item.provider) next.set("provider", item.provider);
  if (item.action_id) next.set("action", item.action_id);
  return "/factory?" + next;
}
