import { useEffect } from "react";

/** Native focus scrolling may leave the end of a tab outside a nested scroller. */
export function useFocusVisibility() {
  useEffect(() => {
    let frame = 0;
    let observer: ResizeObserver | undefined;
    const schedule = (target: HTMLElement) => {
      if (document.activeElement !== target) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (document.activeElement !== target) return;
        for (
          let parent = target.parentElement;
          parent;
          parent = parent.parentElement
        ) {
          const bounds = target.getBoundingClientRect();
          const focused = getComputedStyle(target);
          const ring =
            target.matches(":focus-visible") && focused.outlineStyle !== "none"
              ? (parseFloat(focused.outlineWidth) || 0) +
                Math.max(0, parseFloat(focused.outlineOffset) || 0)
              : 0;
          const rect = {
            left: bounds.left - ring,
            right: bounds.right + ring,
            top: bounds.top - ring,
            bottom: bounds.bottom + ring,
            width: bounds.width + 2 * ring,
            height: bounds.height + 2 * ring,
          };
          const style = getComputedStyle(parent),
            box = parent.getBoundingClientRect();
          let x = box.left + parent.clientLeft;
          const right = x + parent.clientWidth,
            y = box.top + parent.clientTop;
          // Leading sticky cells cover part of the scrollport. Reveal the
          // focused name beside them, rather than scrolling it underneath.
          const cell = target.closest("td,th");
          if (cell && style.overflowX !== "visible") {
            for (const sibling of Array.from(
              cell.parentElement?.children ?? [],
            )) {
              if (sibling === cell) break;
              const sticky = getComputedStyle(sibling),
                bounds = sibling.getBoundingClientRect();
              if (
                sticky.position === "sticky" &&
                sticky.left !== "auto" &&
                bounds.right > x &&
                bounds.left < right
              )
                x = Math.min(right, Math.max(x, bounds.right));
            }
          }
          const dx =
            style.overflowX !== "visible" && rect.width <= right - x
              ? rect.left < x
                ? rect.left - x
                : rect.right > right
                  ? rect.right - right
                  : 0
              : 0;
          const dy =
            style.overflowY !== "visible" && rect.height <= parent.clientHeight
              ? rect.top < y
                ? rect.top - y
                : rect.bottom > y + parent.clientHeight
                  ? rect.bottom - y - parent.clientHeight
                  : 0
              : 0;
          if (dx || dy)
            parent.scrollBy({ left: dx, top: dy, behavior: "instant" });
        }
      });
    };
    const reveal = (event: FocusEvent) => {
      observer?.disconnect();
      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      schedule(target);
      // A loaded panel or a secondary tab can resize its tab strip after focus.
      observer = new ResizeObserver(() => schedule(target));
      observer.observe(target);
      for (
        let parent = target.parentElement;
        parent;
        parent = parent.parentElement
      ) {
        const style = getComputedStyle(parent);
        if (style.overflowX !== "visible" || style.overflowY !== "visible")
          observer.observe(parent);
      }
    };
    document.addEventListener("focusin", reveal);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      document.removeEventListener("focusin", reveal);
    };
  }, []);
}
