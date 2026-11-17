import { SidePanel } from "./SidePanel";
import { Children, useId, useState, type ReactNode } from "react";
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
      {phone ? (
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
              {children}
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
            >
              <div className="stack">{fields.slice(3)}</div>
            </Popover>
          )}
        </div>
      )}
      {search && <div className="filter-bar-search">{search}</div>}
      {actions && <div className="filter-bar-actions">{actions}</div>}
    </div>
  );
}
