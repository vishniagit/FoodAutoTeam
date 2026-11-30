import { BlockMenuHint } from "./BlockMenuHint";
import { BlockMenu, type BlockMenuProps } from "./BlockMenu";
import { createContext, lazy, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { attentionProps, type AttentionLevel } from "./Attention";

/** Title of the nearest card; a chart with the same title does not repeat it (rule §1). */
export const CardTitleScope = createContext<string | undefined>(undefined);

/**
 * H17 block frame: one header row (title · subtitle left, ≤2 actions and «⋯»
 * right), the body, and a footer pinned to the bottom of the card.
 */
export function Card({
  title,
  subtitle,
  aside,
  footer,
  children,
  className = "",
  blockMenu,
  attention,
}: {
  blockMenu?: Omit<BlockMenuProps, "children">;
  /** V25: the block needs action (status stripe); pair it with an `AttentionMark`. */
  attention?: AttentionLevel;
  title?: ReactNode;
  subtitle?: ReactNode;
  aside?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const text = typeof title === "string" ? title : undefined;
  const heading = useRef<HTMLDivElement>(null);
  const overflow = useHeaderOverflow(heading, !!aside);
  return (
    <BlockMenu title={text} {...blockMenu}><section className={`card ${className}`} {...attentionProps(attention)}>
      {title && (
        <div className="card-heading" ref={heading}>
          <div className="card-heading-text">
            <BlockMenuHint title={text}><h2 title={text}>{title}</h2></BlockMenuHint>
            {subtitle && (
              <span
                className="card-subtitle"
                title={typeof subtitle === "string" ? subtitle : undefined}
              >
                {subtitle}
              </span>
            )}
          </div>
          {aside && overflow !== "body" && (
            <div className="card-actions" data-overflow={overflow === "menu" || undefined}>
              {aside}
            </div>
          )}
        </div>
      )}
      <CardTitleScope.Provider value={text}>
        {/* F21: without a «⋯» menu, actions that would cut the title open the body as its toolbar. */}
        {aside && overflow === "body" && (
          <div className="card-actions card-actions-body">{aside}</div>
        )}
        {children}
      </CardTitleScope.Provider>
      {footer && <div className="card-footer">{footer}</div>}
    </section></BlockMenu>
  );
}

/**
 * Rule §1: header actions never wrap under the title. When the title would be
 * cut, the actions move into the block «⋯» menu (BlockMenu reads them from
 * `[data-overflow]`), and come back once the header is wide enough again.
 * F21: a card without a «⋯» menu shows them as the first row of its body.
 */
function useHeaderOverflow(
  heading: { current: HTMLDivElement | null },
  enabled: boolean,
) {
  const [overflow, setOverflow] = useState<false | "menu" | "body">(false);
  const width = useRef(0);
  useLayoutEffect(() => {
    const element = heading.current;
    if (!enabled || !element || typeof ResizeObserver === "undefined") return;
    const check = () => {
      const title = element.querySelector<HTMLElement>(".card-heading-text > h2");
      const current = element.clientWidth;
      if (!title || !current) return;
      const mode = element.parentElement?.querySelector(":scope > .block-menu-trigger")
        ? "menu"
        : "body";
      setOverflow((hidden) => {
        if (hidden) {
          if (current > width.current + 48) return false;
          return hidden;
        }
        const cut =
          title.scrollWidth > title.clientWidth + 1 ||
          title.scrollHeight > title.clientHeight + 1 ||
          title.clientWidth < 48;
        if (cut) width.current = current;
        return cut ? mode : false;
      });
    };
    const observer = new ResizeObserver(check);
    observer.observe(element);
    check();
    return () => observer.disconnect();
  }, [heading, enabled, overflow]);
  return overflow;
}

/** Buttons of one group: same height, 8 px apart, never glued (rule §2). */
export function ButtonGroup({
  children,
  label,
  className = "",
}: {
  children: ReactNode;
  label?: string;
  className?: string;
}) {
  return (
    <div className={`button-group ${className}`} role={label ? "group" : undefined} aria-label={label}>
      {children}
    </div>
  );
}

/** Actions of a list row: right side, small, 8 px apart; under the text on a phone. */
export function RowActions({ children }: { children: ReactNode }) {
  return <div className="row-actions">{children}</div>;
}

/**
 * One segmented control with a shared track — not two glued buttons. Toggle
 * buttons (`aria-pressed`) in one labelled group, reachable with Tab.
 */
export function Segmented<T extends string>({
  value,
  onChange,
  items,
  label,
}: {
  value: T;
  onChange: (value: T) => void;
  items: { value: T; label: string }[];
  label: string;
}) {
  return (
    <div className="segmented-control" role="group" aria-label={label}>
      {items.map((item) => (
        <button
          key={item.value}
          type="button"
          aria-pressed={item.value === value}
          className="segmented-item"
          onClick={() => onChange(item.value)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

export const DetailedChart = lazy(() => import("./Chart"));
