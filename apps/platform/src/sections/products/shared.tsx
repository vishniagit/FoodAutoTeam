import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Suspense, useState } from "react";
import { AnimatedNumber } from "../../ui/AnimatedNumber";
import { Package } from "lucide-react";
import { toast } from "sonner";
import { date, money, formatPct } from "../../lib/format";
import { p } from "./copy";
import { number, providerName, type Measure, type Product } from "./model";
import * as ChartPopover from "@radix-ui/react-popover";
import { Sparkline, Skeleton } from "../../ui/primitives";
const Chart = lazy(() => import("../../ui/Chart"));
const nf = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

/** No own sales rows; the only uncertainty is marketplace sums not allocated to any SKU. */
export const unallocatedOnly = (reason?: string | null) =>
  !!reason && reason.includes(p.unallocatedMarker);
/** A quiet, non-interactive dash for cells that only repeat the row's "no sales" state. */
function Quiet({ reason }: { reason?: string | null }) {
  return (
    <span className="muted" title={reason ?? undefined}>
      —
    </span>
  );
}
function Missing({ reason }: { reason?: string | null }) {
  const text = reason ?? `${p.noData}: ${p.partialMeasure}`;
  return (
    <button
      type="button"
      className="muted p4-missing"
      aria-label={text}
      title={text}
      onClick={() => toast.info(text)}
    >
      —
    </button>
  );
}

export function Value({
  value,
  currency = false,
  percent = false,
  snapshotAt,
  interactive = true,
}: {
  value?: Measure;
  currency?: boolean;
  percent?: boolean;
  snapshotAt?: string | null;
  interactive?: boolean;
}) {
  const n =
    snapshotAt && value?.value == null && value?.known_value != null
      ? Number(value.known_value)
      : number(value);
  if (n === null && currency && unallocatedOnly(value?.reason))
    return (
      <span className="muted p4-no-sales" title={`${p.noOwnSales}. ${value?.reason}`}>
        {p.noOwnSalesShort}
      </span>
    );
  // A partial snapshot with no counted stock remains unknown.
  if (n === null || (snapshotAt && !value?.complete && n === 0)) {
    const reason = value?.reason ?? p.partialMeasure;
    return interactive ? <Missing reason={reason} /> : <Quiet reason={reason} />;
  }
  return (
    <span
      title={
        [
          snapshotAt ? `${p.stockSnapshot} ${date(snapshotAt)}` : null,
          value?.reason,
        ]
          .filter(Boolean)
          .join(" · ") || undefined
      }
      className={n == null ? "muted" : undefined}
    >
      {snapshotAt && !value?.complete ? "≥ " : ""}
      <AnimatedNumber
        scope="kpi"
        value={n}
        format={(v) =>
          currency ? money(v) : percent ? formatPct(v) : nf.format(v).replace(/-/g, "−")
        }
      />
    </span>
  );
}
export function Photo({
  product,
  large = false,
}: {
  product: Pick<Product, "photo_url" | "name">;
  large?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  const url = product.photo_url;
  return (
    <span
      className={`product-thumb ${large ? "large" : ""}`}
      role="img"
      aria-label={url && !failed ? product.name : p.noPhoto}
    >
      {url && /^(https:\/\/|\/api\/)/.test(url) && !failed ? (
        <img
          src={url}
          alt=""
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
        />
      ) : (
        <Package size={large ? 40 : 20} />
      )}
    </span>
  );
}
export function Trend({ product }: { product: Product }) {
  const values = product.sparkline.map((s) => number(s.metrics.revenue));
  const known = values.filter((v): v is number => v !== null);
  const reason = product.sparkline[0]?.metrics.revenue.reason;
  if (!known.length)
    return unallocatedOnly(reason) ? (
      <Quiet reason={p.noOwnSales} />
    ) : (
      <Missing reason={reason ?? p.noSales} />
    );
  // One sold week is a dot, not a trend.
  if (known.length < 2) return <Quiet reason={p.singleWeek} />;
  return (
    <Sparkline
      id={`product.sparkline.${product.id}`}
      grain="week"
      label={`${p.trend} · ${product.name}`}
      values={values}
      labels={product.sparkline.map((s) => date(s.day))}
      unit={p.rubles}
    />
  );
}

export function Channels({ product }: { product: Product }) {
  const details = product.channels
    .map(
      (c) =>
        `${providerName(c.provider)}: ${number(c.share) === null ? c.share.reason : `${nf.format(number(c.share)!)}%`}`,
    )
    .join("; ");
  const known = product.channels
    .filter((c) => number(c.share) !== null)
    .sort((a, b) => number(b.share)! - number(a.share)!);
  const leadingShare = known[0]
    ? `${providerName(known[0].provider)} ${formatPct(number(known[0].share))}`
    : "";
  const quiet =
    !known.length &&
    product.channels.every(
      (c) => number(c.share) === null && (unallocatedOnly(c.share.reason) || !c.share.reason),
    ) &&
    unallocatedOnly(product.revenue?.reason);
  return known.length ? (
    <ChartPopover.Root>
      <ChartPopover.Trigger asChild>
        <button
          type="button"
          title={details}
          className="channel-shares p4-shares"
          tabIndex={0}
          aria-label={`${leadingShare} · ${details}`}
        >
          <span className="share-track">{known.map((c) => (
            <span
              key={c.provider}
              className={`p4-share-${c.provider}`}
              style={{ width: `${number(c.share)}%` }}
            />
          ))}</span>
          <small className="share-label">{leadingShare}</small>
        </button>
      </ChartPopover.Trigger>
      <ChartPopover.Portal>
        <ChartPopover.Content
          className="popover sparkline-data"
          sideOffset={8}
          aria-label={p.channels}
        >
          <Suspense fallback={<Skeleton rows={4} />}>
            <Chart
              id="product.channels"
              type="bar"
              label={p.channels}
              labels={product.channels.map((c) => providerName(c.provider))}
              categoryIds={product.channels.map((c) => c.provider)}
              values={product.channels.map((c) => number(c.share))}
              unit="%"
              aggregation="none"
            />
          </Suspense>
        </ChartPopover.Content>
      </ChartPopover.Portal>
    </ChartPopover.Root>
  ) : quiet ? (
    <Quiet reason={p.noOwnSales} />
  ) : (
    <Missing reason={details || p.noContent} />
  );
}
