/**
 * H18: a `<details>` popover menu (summary + panel `> div`) always fits the
 * viewport. On a phone the panel is a bottom sheet (CSS); wider, the panel
 * chooses the side with enough room, matches the summary's edge and scrolls
 * if the full menu cannot fit. Recalculated as the chart moves in the viewport.
 */
const MARGIN = 8;
export function fitDetailsMenu(details: HTMLDetailsElement | null) {
  if (!details) return;
  delete details.dataset.align;
  delete details.dataset.side;
  details.style.removeProperty("--details-menu-room");
  if (!details.open) return;
  const panel = details.querySelector<HTMLElement>(":scope > div");
  if (!panel || getComputedStyle(panel).position === "fixed") return;
  const anchor = details.getBoundingClientRect();
  const below = window.innerHeight - anchor.bottom - MARGIN;
  const above = anchor.top - MARGIN;
  if (panel.scrollHeight > below && above > below) details.dataset.side = "above";
  details.style.setProperty("--details-menu-room", `${Math.max(0, details.dataset.side === "above" ? above : below)}px`);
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
