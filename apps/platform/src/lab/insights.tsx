import { copy2 } from "../i18n/iteration2";
import { copy3 } from "../i18n/iteration3";
import { lazy, Suspense } from "react";
import { data, type Product, markets } from "./content";
import { c } from "../i18n/real";
import { money, date } from "../lib/format";
import { AnimatedNumber } from "../ui/AnimatedNumber";
import {
  Badge,
  Card,
  Delta,
  ProductThumb,
  Skeleton,
  Sparkline,
} from "../ui/primitives";
import { useLab } from "./context";
export const n = (value: unknown): number | null =>
  value === null || value === undefined ? null : Number(value);
export const change = (a: number | null, b: number | null) =>
  a !== null && b !== null && b !== 0 ? (a / b - 1) * 100 : null;
export const integer = (v: number | null | undefined) =>
  v == null ? c.unknown : new Intl.NumberFormat("ru-RU").format(v);
export const marketName = (id: string) =>
  markets.find((m) => m.value === id)?.label ?? id;
export function Count({ value }: { value: number | null | undefined }) {
  return value == null ? (
    <span className="muted" title={c.nullReason}>
      {c.unknown}
    </span>
  ) : (
    <AnimatedNumber value={value} format={integer} />
  );
}
export function Amount({
  value,
  compact = true,
  pending = false,
}: {
  value: number | null;
  compact?: boolean;
  pending?: boolean;
}) {
  return value === null ? (
    <span className="muted" title={pending ? c.profitNote : c.nullReason}>
      {pending ? c.partial : c.unknown}
    </span>
  ) : (
    <span className="amount" title={money(value)}>
      <AnimatedNumber
        value={value}
        format={(v) =>
          compact
            ? new Intl.NumberFormat("ru-RU", {
                style: "currency",
                currency: "RUB",
                notation: "compact",
                maximumFractionDigits: 2,
              }).format(v)
            : money(v)
        }
      />
    </span>
  );
}
const Chart = lazy(() => import("../ui/Chart"));
export function RevenueChart({
  financial = false,
  small = false,
  market = "all",
}: {
  financial?: boolean;
  small?: boolean;
  market?: string;
}) {
  const daily = financial ? data.finance.daily : data.sales.daily;
  const values = daily.map((d) => n("revenue" in d ? d.revenue : 0)! / 1000);
  const channelDaily = data.sales.daily;
  return (
    <div className={small ? "chart-small" : ""}>
      <Suspense fallback={<Skeleton rows={5} />}>
        <Chart
          values={
            financial
              ? values
              : channelDaily.map(
                  (d) =>
                    ["wb", "ozon", "ym"].reduce(
                      (sum, k) => sum + n(d[k as "wb" | "ozon" | "ym"])!,
                      0,
                    ) / 1000,
                )
          }
          labels={daily.map((d) => date(d.day))}
          label={financial ? c.finance60 : c.sales30}
          unit={c.moneyUnit}
          series={
            financial
              ? undefined
              : ["wb", "ozon", "ym"]
                  .filter((id) => market === "all" || market === id)
                  .map((id) => ({
                    id,
                    label: marketName(id),
                    values: channelDaily.map(
                      (d) => n(d[id as "wb" | "ozon" | "ym"])! / 1000,
                    ),
                  }))
          }
        />
      </Suspense>
    </div>
  );
}
export function ChannelShares({ product }: { product: Product }) {
  const total = Object.values(product.channels).reduce(
    (s, v) => s + (v?.revenue ?? 0),
    0,
  );
  return (
    <div
      className="channel-shares"
      aria-label={Object.entries(product.channels)
        .map(
          ([k, v]) =>
            `${marketName(k)}: ${v ? Math.round((v.revenue! / Math.max(total, 1)) * 100) : 0}%`,
        )
        .join(", ")}
    >
      {["wb", "ozon", "ym"].map((id, i) => {
        const channel = product.channels[id as keyof typeof product.channels];
        return (
          channel && (
            <span
              key={id}
              className={`share-segment series-${i + 1}`}
              style={{ flexGrow: channel.revenue ?? 0 }}
              title={`${marketName(id)}: ${money(channel.revenue)}`}
            />
          )
        );
      })}
    </div>
  );
}
export function ProductTrend({ product }: { product: Product }) {
  return product.trend.length ? (
    <Sparkline
      values={product.trend}
      labels={product.trendLabels.map(date)}
      unit={copy2.s023}
      compact
    />
  ) : (
    <span className="muted" title={c.noDaily}>
      —
    </span>
  );
}
export function Movers() {
  const { openProduct } = useLab();
  const eligible = data.products.filter(
    (p) => p.previous !== null && p.revenue !== null,
  );
  const rows = eligible
    .sort(
      (a, b) =>
        Math.abs(b.revenue! - b.previous!) - Math.abs(a.revenue! - a.previous!),
    )
    .slice(0, 5);
  return (
    <Card
      title={c.risers}
      aside={<span className="small muted">{copy3.absoluteChange}</span>}
    >
      <div className="movers">
        {rows.map((p) => (
          <div className="mover" key={p.id}>
            <button className="product-cell" onClick={() => openProduct(p)}>
              <ProductThumb name={p.name} photo={p.photo} />
              <strong title={p.name}>{p.name}</strong>
            </button>
            <div className="mover-change">
              <span
                className={`delta ${p.revenue! >= p.previous! ? "positive" : "negative"}`}
              >
                {p.revenue! >= p.previous! ? "↗ +" : "↘ "}
                {money(p.revenue! - p.previous!)}
              </span>
              <small>
                {p.previous! < 50000 ? copy3.smallBase : c.trendWeeks}
              </small>
            </div>
            <ProductTrend product={p} />
          </div>
        ))}
      </div>
    </Card>
  );
}
export function Waterfall({
  mini = false,
  month = "oct",
}: {
  mini?: boolean;
  month?: "oct" | "sep";
}) {
  const pnl = data.pnl[month];
  const known = pnl.rows.filter((r) => r.amount !== null);
  const sum = (ids: string[]) =>
    known
      .filter((r) => ids.includes(r.id))
      .reduce((total, r) => total + r.amount! * r.sign, 0);
  const groups = [
    { label: copy3.revenue, value: sum(["sales", "returns"]) },
    { label: copy3.cost, value: sum(["cogs"]) },
    {
      label: copy3.marketplaces,
      value: sum(["marketplace_costs", "compensation", "advertising"]),
    },
    {
      label: copy3.otherExpenses,
      value: sum(["company_opex", "fulfillment", "delivery", "interest"]),
    },
  ];
  const draft = known.reduce((total, r) => total + r.amount! * r.sign, 0);
  return (
    <Card
      className={mini ? "mini-waterfall" : ""}
      title={c.flow}
      aside={<Badge tone="warning">{c.partial}</Badge>}
    >
      <Suspense fallback={<Skeleton rows={4} />}>
        <Chart
          values={[...groups.map((g) => g.value / 1e6), draft / 1e6]}
          labels={[...groups.map((g) => g.label), copy3.result]}
          axisLabels={[...copy3.flowAxis]}
          label={c.flow}
          unit={copy3.waterfallUnit}
          type="waterfall"
        />
      </Suspense>
      <p className="small muted waterfall-note">{c.waterNote}</p>
    </Card>
  );
}
export function ProductTiles({ products }: { products: Product[] }) {
  const { inspect, openProduct } = useLab();
  return (
    <div className="real-product-tiles">
      {products.map((p) => (
        <article className="real-product-tile card" key={p.id}>
          <button
            className="tile-photo"
            onClick={() => inspect(p)}
            aria-label={`${c.expand}: ${p.name}`}
          >
            <ProductThumb
              name={p.name}
              photo={p.photo}
              large
              transitionId={p.id}
            />
          </button>
          <div className="tile-info">
            <span className="small muted">{p.code}</span>
            <button className="text-link" onClick={() => openProduct(p)}>
              <strong title={p.name}>{p.name}</strong>
            </button>
            <div className="row-between">
              <Amount value={p.revenue} />
              <Delta value={p.change} />
            </div>
            <ChannelShares product={p} />
            <div className="row-between">
              <Badge tone={p.tone as "success" | "danger" | "warning"}>
                {p.status}
              </Badge>
              <small>
                {integer(p.stock)}
                {copy2.s032}
              </small>
            </div>
          </div>
        </article>
      ))}
    </div>
  );
}
