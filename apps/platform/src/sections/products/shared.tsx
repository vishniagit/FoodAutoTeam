import { AnimatedNumber } from "../../ui/AnimatedNumber";
import { useState } from "react";
import { Package } from "lucide-react";
import { toast } from "sonner";
import { date, money } from "../../lib/format";
import { p } from "./copy";
import { number, providerName, type Measure, type Product } from "./model";
const nf = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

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
}: {
  value?: Measure;
  currency?: boolean;
  percent?: boolean;
  snapshotAt?: string | null;
}) {
  const n =
    snapshotAt && value?.value == null && value?.known_value != null
      ? Number(value.known_value)
      : number(value);
  if (n === null) return <Missing reason={value?.reason} />;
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
      <AnimatedNumber scope="kpi" value={n} format={v => currency ? money(v) : `${nf.format(v)}${percent ? "%" : ""}`}/>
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
  if (!known.length)
    return (
      <Missing
        reason={product.sparkline[0]?.metrics.revenue.reason ?? p.noSales}
      />
    );
  const min = Math.min(0, ...known),
    max = Math.max(1, ...known);
  const paths: string[] = [];
  let path = "";
  values.forEach((value, i) => {
    if (value === null) {
      if (path) paths.push(path);
      path = "";
    } else
      path += `${path ? "L" : "M"}${(i * 120) / Math.max(1, values.length - 1)},${32 - ((value - min) * 28) / (max - min)} `;
  });
  if (path) paths.push(path);
  const details = product.sparkline
    .map(
      (s) =>
        `${s.day}: ${s.metrics.revenue.value === null ? p.noData : money(number(s.metrics.revenue))}`,
    )
    .join("; ");
  return (
    <svg
      className="sparkline p4-trend"
      viewBox="0 0 120 36"
      role="img"
      aria-label={`${p.trend}: ${details}`}
    >
      <title>{details}</title>
      {paths.map((d, i) => (
        <path key={i} d={d} fill="none" stroke="currentColor" strokeWidth="2" />
      ))}
    </svg>
  );
}
export function Channels({ product }: { product: Product }) {
  const details = product.channels
    .map(
      (c) =>
        `${providerName(c.provider)}: ${number(c.share) === null ? c.share.reason : `${nf.format(number(c.share)!)}%`}`,
    )
    .join("; ");
  const known = product.channels.filter((c) => number(c.share) !== null);
  return known.length ? (
    <button
      type="button"
      title={details}
      onClick={() => toast.info(details)}
      className="channel-shares p4-shares"
      tabIndex={0}
      aria-label={details}
    >
      {known.map((c) => (
        <span
          key={c.provider}
          className={`p4-share-${c.provider}`}
          style={{ width: `${number(c.share)}%` }}
        />
      ))}
    </button>
  ) : (
    <Missing reason={details || p.noContent} />
  );
}
