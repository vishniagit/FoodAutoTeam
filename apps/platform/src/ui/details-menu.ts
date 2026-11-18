/**
 * H18: a `<details>` popover menu (summary + panel `> div`) always fits the
 * viewport. On a phone the panel is a bottom sheet (CSS); wider, the panel
 * keeps its default alignment and flips to the other edge of the summary
 * when it would leave the viewport. Measured on every open.
 */
const MARGIN = 8;
export function fitDetailsMenu(details: HTMLDetailsElement | null) {
  if (!details) return;
  delete details.dataset.align;
  if (!details.open) return;
  const panel = details.querySelector<HTMLElement>(":scope > div");
  if (!panel || getComputedStyle(panel).position === "fixed") return;
  const box = panel.getBoundingClientRect();
  const width = document.documentElement.clientWidth;
  if (box.left < MARGIN) details.dataset.align = "start";
  else if (box.right > width - MARGIN) details.dataset.align = "end";
  if (!details.dataset.align) return;
  // Neither edge fits: keep the edge that loses less.
  const flipped = panel.getBoundingClientRect();
  if (flipped.left < MARGIN && flipped.right > width - MARGIN)
    details.dataset.align = box.left < MARGIN ? "start" : "end";
}
