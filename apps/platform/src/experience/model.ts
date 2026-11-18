import type { components } from "../api/schema";
export type BlockPrefs = components["schemas"]["ScreenBlock"];
export const blockDefaults = (id: string): BlockPrefs => ({
  id,
  width: "full",
  hidden: false,
  collapsed: false,
});
/**
 * Saved order wins; ids missing from the saved layout (new or newly permitted
 * blocks) are inserted at their default position — right after the nearest
 * preceding default block that the user already has — not appended at the end.
 */
export function reconcileBlocks(
  ids: string[],
  saved: BlockPrefs[] = [],
  defaults: (id: string) => BlockPrefs = blockDefaults,
): BlockPrefs[] {
  const allowed = new Set(ids);
  const seen = new Set<string>();
  const result = saved.filter((b) => {
    if (!allowed.has(b.id) || seen.has(b.id)) return false;
    seen.add(b.id);
    return true;
  });
  ids.forEach((id, index) => {
    if (seen.has(id)) return;
    seen.add(id);
    let at = 0;
    for (let previous = index - 1; previous >= 0; previous--) {
      const found = result.findIndex((b) => b.id === ids[previous]);
      if (found >= 0) {
        at = found + 1;
        break;
      }
    }
    result.splice(at, 0, defaults(id));
  });
  return result;
}
/** H17 block widths on the 12-column grid: S = 4, M = 6, L = 8, Full = 12. */
export const WIDTH_SPAN: Record<BlockPrefs["width"], number> = {
  third: 4,
  half: 6,
  large: 8,
  full: 12,
};
/** Tablet keeps two columns: S and M take half a row, L and Full the whole row. */
export const TABLET_SPAN: Record<BlockPrefs["width"], number> = {
  third: 6,
  half: 6,
  large: 12,
  full: 12,
};
/**
 * Greedy row packing. The last block of an unfinished row grows to the row end,
 * so a row never leaves a ragged empty tail; `stacked` blocks take a whole row.
 */
export function packRows(
  blocks: { id: string; span: number; stacked?: boolean }[],
): { spans: Record<string, number>; rows: string[][] } {
  const spans: Record<string, number> = {};
  const rows: string[][] = [];
  let row: string[] = [],
    used = 0;
  const close = () => {
    if (!row.length) return;
    const last = row.at(-1)!;
    spans[last] += 12 - used;
    rows.push(row);
    row = [];
    used = 0;
  };
  for (const block of blocks) {
    const span = block.stacked ? 12 : Math.max(1, Math.min(12, block.span));
    if (used + span > 12) close();
    row.push(block.id);
    spans[block.id] = span;
    used += span;
    if (used === 12) close();
  }
  close();
  return { spans, rows };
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
