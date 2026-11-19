import * as Tab from "@radix-ui/react-tabs";
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { msg } from "../i18n/ru";
import { usePhoneLayout } from "./usePhoneLayout";

/** Content tabs scroll independently of the page and reveal the active label. */
export function Tabs({
  value,
  onChange,
  items,
  label = msg("predstavlenie"),
  afterList,
}: {
  value: string;
  onChange: (value: string) => void;
  items: { value: string; label: string; content?: ReactNode; focusable?: boolean }[];
  label?: string;
  afterList?: ReactNode;
}) {
  const phone = usePhoneLayout();
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const node = list.current;
    if (!node || !phone) return;
    const update = () => {
      node.dataset.scrollStart = String(node.scrollLeft > 1);
      node.dataset.scrollEnd = String(
        node.scrollLeft + node.clientWidth < node.scrollWidth - 1,
      );
    };
    const reveal = () => {
      const active = node.querySelector<HTMLElement>('[aria-selected="true"]');
      if (active) {
        const box = node.getBoundingClientRect();
        const tab = active.getBoundingClientRect();
        const cue = Math.max(0, Math.min(24, (box.width - tab.width) / 2));
        const start = active === node.firstElementChild ? 0 : cue;
        const end = active === node.lastElementChild ? 0 : cue;
        // Change only this scrollport; scrollIntoView can move the whole page.
        // Include the list padding at either end so the active label cannot fade.
        if (active === node.lastElementChild)
          node.scrollLeft = Math.max(0, node.scrollWidth - node.clientWidth);
        else if (active === node.firstElementChild) node.scrollLeft = 0;
        else if (tab.left < box.left + start)
          node.scrollLeft += tab.left - box.left - start;
        else if (tab.right > box.right - end)
          node.scrollLeft += tab.right - box.right + end;
      }
      update();
    };
    reveal();
    const observer =
      typeof ResizeObserver === "undefined"
        ? undefined
        : new ResizeObserver(reveal);
    observer?.observe(node);
    for (const child of node.children) observer?.observe(child);
    window.addEventListener("resize", reveal);
    node.addEventListener("scroll", update, { passive: true });
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", reveal);
      node.removeEventListener("scroll", update);
    };
  }, [value, phone]);
  return (
    <Tab.Root className="content-tabs" value={value} onValueChange={onChange}>
      <Tab.List ref={list} className="tabs content-tab-list" aria-label={label}>
        {items.map((item) => (
          <Tab.Trigger className="tab" key={item.value} value={item.value} data-tab={item.value}>
            {item.label}
          </Tab.Trigger>
        ))}
      </Tab.List>
      {afterList}
      {items.map((item) => (
        <Tab.Content
          key={item.value}
          value={item.value}
          tabIndex={item.content == null || item.focusable === false ? -1 : 0}
        >
          {item.content}
        </Tab.Content>
      ))}
    </Tab.Root>
  );
}
