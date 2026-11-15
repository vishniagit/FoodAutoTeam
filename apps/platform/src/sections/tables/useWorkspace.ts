import { useEffect, useLayoutEffect, useRef, useState } from "react";

export function useWorkspace() {
  const ref = useRef<HTMLDivElement>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [narrow, setNarrow] = useState(false);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    let frame = 0;
    const sync = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const main = element.closest("main");
        const padding = main
          ? parseFloat(getComputedStyle(main).paddingBottom)
          : 0;
        const height = fullscreen
          ? window.innerHeight
          : Math.max(
              420,
              window.innerHeight -
                element.getBoundingClientRect().top -
                padding,
            );
        element.style.setProperty("--p26-height", `${Math.floor(height)}px`);
        const mainBox = main?.getBoundingClientRect();
        const rightPadding = main
          ? parseFloat(getComputedStyle(main).paddingRight)
          : 0;
        const left = element.getBoundingClientRect().left;
        const panels = [
          ...document.querySelectorAll<HTMLElement>(
            ".inspector, .assistant-panel",
          ),
        ];
        const boundary =
          !fullscreen && window.innerWidth >= 900
            ? Math.min(
                mainBox?.right ?? innerWidth,
                ...panels
                  .filter(
                    (panel) => getComputedStyle(panel).visibility !== "hidden",
                  )
                  .map((panel) => innerWidth - panel.offsetWidth),
              )
            : (mainBox?.right ?? innerWidth);
        const width = fullscreen
          ? innerWidth
          : Math.max(200, boundary - left - rightPadding);
        element.style.width = fullscreen ? "" : `${Math.floor(width)}px`;
        const viewport = element.querySelector<HTMLElement>(".p26-viewport");
        if (viewport) observer.observe(viewport);
        setNarrow((viewport?.clientWidth ?? width) < 720);
      });
    };
    const observer = new ResizeObserver(sync);
    observer.observe(element);
    if (element.parentElement) observer.observe(element.parentElement);
    const panels = new MutationObserver(() => {
      document
        .querySelectorAll(".inspector, .assistant-panel")
        .forEach((panel) => observer.observe(panel));
      sync();
    });
    panels.observe(document.body, { childList: true, subtree: true });
    const density = new MutationObserver(sync);
    density.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-density"],
    });
    window.addEventListener("resize", sync);
    sync();
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      density.disconnect();
      panels.disconnect();
      window.removeEventListener("resize", sync);
    };
  }, [fullscreen]);
  useEffect(() => {
    if (!fullscreen) return;
    const escape = (event: KeyboardEvent) => {
      if (
        event.key === "Escape" &&
        ![...document.querySelectorAll('[role="dialog"]')].some(
          (dialog) => getComputedStyle(dialog).visibility !== "hidden",
        )
      ) {
        setFullscreen(false);
        event.preventDefault();
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [fullscreen]);
  return { ref, narrow, fullscreen, toggle: () => setFullscreen((v) => !v) };
}
