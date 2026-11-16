import { useLayoutEffect, useRef, useState } from "react";
import { Layers, X } from "lucide-react";
import { Button, IconButton } from "./primitives";
import { Popover } from "./overlays";
import { shell as s } from "../i18n/shell";
import { layoutCopy as t } from "../i18n/layout";
import type { Prefs } from "../shell/model";

type Tab = Prefs["open_tabs"][number];
export function ObjectTabs({
  tabs,
  path,
  pathname,
  go,
  close,
}: {
  tabs: Tab[];
  path: (tab: Tab) => string;
  pathname: string;
  go: (path: string) => void;
  close: (tab: Tab) => void;
}) {
  const root = useRef<HTMLElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const node = root.current;
    if (!node) return;
    const observer = new ResizeObserver(() => setWidth(node.clientWidth));
    setWidth(node.clientWidth);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  const count = Math.max(
    0,
    Math.floor((width - (tabs.length * 160 > width ? 96 : 0)) / 160),
  );
  const visible = tabs.slice(0, count);
  const active = tabs.find((tab) => path(tab).split("?")[0] === pathname);
  if (active && count > 0 && !visible.includes(active))
    visible[count - 1] = active;
  const hidden = tabs.filter((tab) => !visible.includes(tab));
  const item = (tab: Tab) => (
    <div
      className={`object-tab ${path(tab).split("?")[0] === pathname ? "active" : ""}`}
      key={`${tab.kind}:${tab.id}`}
    >
      <button onClick={() => go(path(tab))} title={tab.title}>
        <Layers size={13} />
        <span>{tab.title}</span>
      </button>
      <IconButton
        label={`${s.closeTab}: ${tab.title}`}
        onClick={() => close(tab)}
      >
        <X size={12} />
      </IconButton>
    </div>
  );
  return (
    <nav ref={root} className="object-tabs" aria-label={s.tabs}>
      {visible.map(item)}
      {!!hidden.length && (
        <Popover
          title={s.tabs}
          trigger={<Button size="compact">{t.moreTabs(hidden.length)}</Button>}
        >
          <div className="object-tab-menu">{hidden.map(item)}</div>
        </Popover>
      )}
    </nav>
  );
}
