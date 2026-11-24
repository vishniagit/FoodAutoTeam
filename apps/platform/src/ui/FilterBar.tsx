import { SidePanel } from "./SidePanel";
import { Children, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { SlidersHorizontal } from "lucide-react";
import { Button } from "./primitives";
import { Popover } from "./overlays";
import { usePhoneLayout } from "./usePhoneLayout";
import { system as t } from "../i18n/system";

export function FilterBar({
  children,
  search,
  actions,
  count = 0,
}: {
  children?: ReactNode;
  search?: ReactNode;
  actions?: ReactNode;
  count?: number;
}) {
  const phone = usePhoneLayout();
  const [open, setOpen] = useState(false);
  const id = useId();
  const fields = Children.toArray(children);
  return (
    <div className="filter-bar">
      {phone ? fields.length > 0 && (
        <>
          <Button
            aria-haspopup="dialog"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setOpen(true)}
            icon={<SlidersHorizontal size={16} />}
          >
            {t.filters} ({count})
          </Button>
          <SidePanel
            open={open}
            close={() => setOpen(false)}
            icon={<SlidersHorizontal size={20} />}
            title={`${t.filters} (${count})`}
            description={t.filterHint}
          >
            <div id={id} className="filter-sheet stack">
              {fields}
            </div>
            <Button variant="primary" onClick={() => setOpen(false)}>
              {t.apply}
            </Button>
          </SidePanel>
        </>
      ) : (
        <div className="filter-bar-fields">
          {fields.slice(0, 3)}
          {fields.length > 3 && (
            <Popover
              title={t.filters}
              trigger={<Button>{t.moreFilters}</Button>}
              contentClassName="filter-popover"
            >
              <div className="stack">{fields.slice(3)}</div>
            </Popover>
          )}
        </div>
      )}
      {search && <div className="filter-bar-search">{search}</div>}
      {actions && <div className="filter-bar-actions">{actions}</div>}
      {phone && <span className="filter-bar-slot" data-section-actions="" />}
    </div>
  );
}
/**
 * F21 (V20 №13): on a phone the actions of a tab (e.g. «Обновить») join the
 * section «Фильтры» row — one toolbar with 8 px gaps instead of two stacked
 * bars. Elsewhere, or without a section filter bar, they stay in place.
 */
export function SectionActions({ children }: { children: ReactNode }) {
  const phone = usePhoneLayout();
  const marker = useRef<HTMLSpanElement>(null);
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (!phone) return;
    const target = marker.current
      ?.closest(".section-tabs")
      ?.querySelector<HTMLElement>(".filter-bar [data-section-actions]");
    if (!target || target.childElementCount) return;
    setSlot(target);
    return () => setSlot(null);
  }, [phone]);
  return (
    <>
      <span ref={marker} hidden />
      {slot ? createPortal(children, slot) : children}
    </>
  );
}
