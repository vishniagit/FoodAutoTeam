import { useEffect, useState, type RefObject } from "react";
import { p24 as t } from "../i18n/p24";
import { Dialog } from "./overlays";
import { Button } from "./primitives";
export const sectionShortcuts = [
  ["j", t.next],
  ["k", t.previous],
  ["Enter", t.open],
  ["e", t.edit],
  ["a", t.assign],
  ["s", t.status],
  ["/", t.search],
  ["?", t.help],
  ["Shift+F10 / Menu", t.actions],
] as const;
export function editingTarget(target: EventTarget | null) {
  return (
    target instanceof HTMLElement &&
    !!target.closest(
      'input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"],[role="menu"],[role="dialog"],[cmdk-root]',
    )
  );
}
export function useShortcuts(
  root: RefObject<HTMLElement | null>,
  handlers: Partial<Record<string, () => void>>,
) {
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.isComposing ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        editingTarget(e.target)
      )
        return;
      const target = e.target;
      if (
        !root.current ||
        !(target instanceof Node) ||
        !root.current.contains(target)
      )
        return;
      if (
        e.key === "Enter" &&
        target instanceof HTMLElement &&
        target.closest("button,a")
      )
        return;
      const handler = handlers[e.key];
      if (handler) {
        e.preventDefault();
        handler();
      }
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [root, handlers]);
}
export function ShortcutHelp({
  open,
  close,
}: {
  open: boolean;
  close: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={t.shortcuts}
      description={t.selectHint}
    >
      <dl className="p24-shortcuts">
        {sectionShortcuts.map(([key, label]) => (
          <div key={key}>
            <dt>
              <kbd>{key}</kbd>
            </dt>
            <dd>{label}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}
export function useListKeyboard(
  root: RefObject<HTMLElement | null>,
  search?: RefObject<HTMLInputElement | null>,
) {
  const [help, setHelp] = useState(false);
  function focused() {
    return document.activeElement?.closest<HTMLElement>(
      "[data-interaction-row]",
    );
  }
  function move(delta: number) {
    const nodes = Array.from(
      root.current?.querySelectorAll<HTMLElement>("[data-interaction-row]") ??
        [],
    );
    const index = Math.max(-1, nodes.indexOf(focused()!));
    nodes[Math.max(0, Math.min(nodes.length - 1, index + delta))]?.focus();
  }
  const activate = (name: string) => () =>
    focused()?.querySelector<HTMLElement>(`[data-action="${name}"]`)?.click();
  useShortcuts(root, {
    j: () => move(1),
    k: () => move(-1),
    Enter: activate("open"),
    e: activate("edit"),
    a: activate("assign"),
    s: activate("status"),
    "/": () =>
      (
        search?.current ??
        root.current?.querySelector<HTMLInputElement>(
          'input[type="search"],input:not([type="checkbox"]):not([type="hidden"]):not([disabled])',
        )
      )?.focus(),
    "?": () => setHelp(true),
  });
  return (
    <>
      <Button className="desktop-only" size="icon" variant="ghost" aria-label={t.shortcuts} onClick={() => setHelp(true)}>
        ?
      </Button>
      <ShortcutHelp open={help} close={() => setHelp(false)} />
    </>
  );
}
