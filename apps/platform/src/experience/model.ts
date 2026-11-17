import type { components } from "../api/schema";
export type BlockPrefs = components["schemas"]["ScreenBlock"];
export const blockDefaults = (id: string): BlockPrefs => ({
  id,
  width: "full",
  hidden: false,
  collapsed: false,
});
export function reconcileBlocks(
  ids: string[],
  saved: BlockPrefs[] = [],
): BlockPrefs[] {
  const allowed = new Set(ids);
  const seen = new Set<string>();
  return [
    ...saved.filter((b) => allowed.has(b.id)),
    ...ids.map(blockDefaults),
  ].filter((b) => {
    if (seen.has(b.id)) return false;
    seen.add(b.id);
    return true;
  });
}
export function moveBlock(blocks: BlockPrefs[], id: string, target: number) {
  const from = blocks.findIndex((b) => b.id === id);
  if (from < 0 || !blocks.length) return blocks;
  const next = blocks.slice();
  next.splice(
    Math.max(0, Math.min(next.length - 1, target)),
    0,
    next.splice(from, 1)[0],
  );
  return next;
}
export function internalPath(path: string) {
  return /^\/(?:home|tasks|products|sales|insights|feedback|supply|finance|settings|new-products|team|autopilot|tables|reports|factory|editor|help)(?:[/?#]|$)/.test(
    path,
  ) && !path.includes("\\")
    ? path
    : "/home";
}
export function drillPath(
  path: string,
  params: Record<string, string | undefined>,
) {
  const url = new URL(internalPath(path), "https://platform.invalid");
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined) url.searchParams.set(key, value);
  });
  return url.pathname + url.search + url.hash;
}
