import { c } from "../i18n/real";
import { data, photoUrl } from "../lab/model";
import { msg } from "../i18n/ru";
import { useRef, useState, type ReactNode } from "react";
import { AnimatedNumber } from "./AnimatedNumber";
import * as Tips from "@radix-ui/react-tooltip";
import { ArrowUpRight, ArrowDownRight, Package, CircleCheck, TriangleAlert, OctagonAlert, Info } from "lucide-react";
import { delta } from "../lib/format";
import { useMoneyFormat } from "../sections/settings/display-model";
import { type Tone, badgeVariants } from "./primitives";

export function Tooltip({
  text,
  children,
  tapLabel,
}: {
  text: string;
  children?: ReactNode;
  tapLabel?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const openBeforePress = useRef(false);
  return (
    <Tips.Provider delayDuration={150}>
      <Tips.Root open={tapLabel === undefined ? undefined : open} onOpenChange={setOpen}>
        <Tips.Trigger asChild>
          {tapLabel === undefined ? children : (
            <button type="button" className="field-help-term"
              onPointerDownCapture={() => { openBeforePress.current = open; }}
              onPointerDown={(event) => {
                if (event.pointerType === "touch") event.preventDefault();
              }}
              onClick={(event) => {
                event.preventDefault();
                setOpen(event.detail ? !openBeforePress.current : !open);
              }}
            >{tapLabel}</button>
          )}
        </Tips.Trigger>
        <Tips.Portal>
          <Tips.Content className="tooltip" sideOffset={8}>
            {text}
            <Tips.Arrow />
          </Tips.Content>
        </Tips.Portal>
      </Tips.Root>
    </Tips.Provider>
  );
}

export function Badge({
  children,
  tone = "neutral",
  title,
}: {
  children: ReactNode;
  tone?: Tone;
  title?: string;
}) {
  const StatusIcon = {
    neutral: null,
    success: CircleCheck,
    warning: TriangleAlert,
    serious: TriangleAlert,
    danger: OctagonAlert,
    info: Info,
  }[tone];
  return (
    <span className={badgeVariants({ tone })} title={title}>
      {StatusIcon && <StatusIcon size={12} aria-hidden="true" />}
      {children}
    </span>
  );
}

export function marketplaceLabel(market: string) {
  return { wb: "WB", ozon: "Ozon", ym: msg("yam") }[market] ?? market;
}

export function MarketplaceTag({ market }: { market: string }) {
  return (
    <span className={`market ${market}`}>
      <span className="market-key" aria-hidden="true" />
      {marketplaceLabel(market)}
    </span>
  );
}

export function Money({
  value,
  reason,
}: {
  value: number | null;
  reason?: string;
}) {
  const money = useMoneyFormat();
  return (
    <span
      className={value === null ? "muted" : "money"}
      title={value === null ? reason : undefined}
    >
      {value === null ? (
        money(null)
      ) : (
        <AnimatedNumber value={value} format={money} />
      )}
      {value === null && reason && <small className="reason">{reason}</small>}
    </span>
  );
}

export function Delta({
  value,
  inverse = false,
}: {
  value: number | null;
  /** H18: growth is bad (returns, return rate): the colour flips, the arrow does not. */
  inverse?: boolean;
}) {
  return (
    <span
      title={value === null ? c.noBaseline : undefined}
      key={value ?? "missing"}
      className={`delta ${value === null ? "muted" : inverse ? (value > 0 ? "negative" : "positive") : value >= 0 ? "positive" : "negative"}`}
    >
      {value !== null &&
        (value >= 0 ? (
          <ArrowUpRight size={14} />
        ) : (
          <ArrowDownRight size={14} />
        ))}
      {value === null ? "—" : delta(value)}
    </span>
  );
}

export function Avatar({
  name,
  initials,
}: {
  name: string;
  initials?: string;
}) {
  return (
    <span className="avatar" title={name} aria-label={name}>
      {initials ?? name.slice(0, 2)}
    </span>
  );
}

export function ProductThumb({
  name,
  index = 0,
  large = false,
  transitionId,
  transitionActive = false,
  photo,
}: {
  name: string;
  index?: number;
  large?: boolean;
  transitionId?: string;
  transitionActive?: boolean;
  photo?: string | null;
}) {
  const src = photoUrl(
    photo ?? data.products.find((p) => p.name === name)?.photo,
  );
  return (
    <span
      role="img"
      aria-label={src ? name : c.noPhoto}
      className={`product-thumb art-${index % 3} ${large ? "large" : ""}`}
      data-product-transition={transitionId}
      style={
        transitionId && transitionActive
          ? { viewTransitionName: `product-${transitionId}` }
          : undefined
      }
    >
      {src ? (
        <img
          src={src}
          alt=""
          aria-hidden="true"
          loading="lazy"
          decoding="async"
        />
      ) : (
        <span className="photo-placeholder" title={c.noPhoto}>
          <Package size={large ? 40 : 16} />
          {large && <small>{c.noPhoto}</small>}
        </span>
      )}
    </span>
  );
}
