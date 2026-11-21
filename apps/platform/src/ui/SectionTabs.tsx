import { MoreHorizontal } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Menu } from "./overlays";
import { Tabs } from "./ContentTabs";
import { Button } from "./primitives";
import { usePhoneLayout } from "./usePhoneLayout";
import { system as t } from "../i18n/system";
import { overflowTabs } from "./section-tabs-model";

export type SectionTab = { value: string; label: string; content?: ReactNode };

/**
 * Section tabs on one row. On a desktop the primary tabs that do not fit go into
 * «⋯ Ещё» (R25): the row never wraps, the active tab always stays visible, and
 * addresses do not change — a tab in «Ещё» opens exactly as before.
 * On a phone the row scrolls (all tabs, no menus).
 */
export function SectionTabs({
  value,
  onChange,
  items,
  groups,
  label,
  filters,
}: {
  value: string;
  onChange: (value: string) => void;
  items: SectionTab[];
  groups: { label: string; values: string[] }[];
  label: string;
  filters?: ReactNode;
}) {
  const phone = usePhoneLayout();
  const root = useRef<HTMLDivElement>(null);
  const widths = useRef(new Map<string, number>());
  const [hidden, setHidden] = useState<string[]>([]);
  const primary = groups[0]?.values ?? items.map((i) => i.value);
  const primaryItems = items.filter((i) => primary.includes(i.value) || i.value === value);
  const key = primaryItems.map((i) => i.value).join("|");
  useLayoutEffect(() => {
    const node = root.current;
    if (phone || !node) {
      setHidden((old) => (old.length ? [] : old));
      return;
    }
    const measure = () => {
      const grid = node.querySelector<HTMLElement>(".content-tabs");
      const list = node.querySelector<HTMLElement>(".content-tab-list");
      const menus = node.querySelector<HTMLElement>(".section-tab-menus");
      if (!grid || !list) return;
      for (const tab of list.querySelectorAll<HTMLElement>("[data-tab]"))
        widths.current.set(tab.dataset.tab!, tab.getBoundingClientRect().width);
      const style = getComputedStyle(list);
      const gap = parseFloat(style.columnGap) || 0;
      const others = [...(menus?.children ?? [])]
        .filter((child) => !(child as HTMLElement).dataset.tabOverflow)
        .reduce((sum, child) => sum + child.getBoundingClientRect().width + 8, 0);
      const padding = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
      const available = grid.clientWidth - others - padding - 8;
      const next = overflowTabs(primaryItems.map((i) => i.value), widths.current, value, available, gap, 96);
      setHidden((old) => (old.join("|") === next.join("|") ? old : next));
    };
    measure();
    const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(measure);
    observer?.observe(node);
    return () => observer?.disconnect();
    // primaryItems is derived from `key`; widths are cached across renders.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phone, key, value]);
  const visible = phone ? items : primaryItems.filter((i) => !hidden.includes(i.value));
  const overflow = primaryItems.filter((i) => hidden.includes(i.value));
  const menu = (title: string, entries: SectionTab[]) => (
    <Menu
      key={title}
      trigger={
        <Button variant="ghost" aria-label={`${t.more}: ${title}`} icon={<MoreHorizontal size={16} />}>
          {title}
        </Button>
      }
      items={entries.map((i) => ({ label: i.label, action: () => onChange(i.value) }))}
    />
  );
  const menus = (
    <div className="section-tab-menus">
      {!phone && overflow.length > 0 && (
        <span data-tab-overflow="true">{menu(t.more, overflow)}</span>
      )}
      {!phone && groups.slice(1).map((group) => {
        const entries = items.filter((item) => group.values.includes(item.value));
        return entries.length ? menu(group.label, entries) : null;
      })}
    </div>
  );
  return (
    <div className="section-tabs" ref={root}>
      <Tabs
        value={value}
        onChange={onChange}
        items={visible}
        label={label}
        afterList={
          <>
            {menus}
            {filters}
          </>
        }
      />
    </div>
  );
}
