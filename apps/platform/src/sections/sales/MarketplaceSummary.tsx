import { useExplain } from "../../explain/context";
import { fixedPeriod, type ExplainRequest } from "../../explain/model";
import { useMemo, useState, type CSSProperties } from "react";
import type { components } from "../../api/schema";
import { ScreenBlock } from "../../experience/ScreenLayout";
import { useDrillDown } from "../../experience/Navigation";
import Chart from "../../ui/Chart";
import { defaults as chartDefaults } from "../../ui/chart-model";
import { Card, EmptyState, Kpi, Segmented } from "../../ui/primitives";
import { money as fullMoney } from "../../lib/format";
import { numericValue } from "./p17-model";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { providerName, type Filters } from "./model";
import { p17 } from "./p17-copy";
import "./marketplace-summary.css";

type Report = components["schemas"]["MarketplaceReport"];
type Source = Report["sources"][number];
type Day = components["schemas"]["MarketplaceDay"];
type Row = Source["rows"][number];
type Totals = Record<string, string | number> | null | undefined;
type Measures = { sold: number; returned: number; sales: number; net: number };

const t = p17.summary;
// Fixed categorical order: the colour and position follow the marketplace, never its rank.
const ORDER = ["wb", "ozon", "ym"];
const byOrder = (a: string, b: string) =>
  (ORDER.indexOf(a) + 1 || 99) - (ORDER.indexOf(b) + 1 || 99);
const value = (raw: unknown) => numericValue(raw) ?? 0;
const integer = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat("ru-RU", {
  notation: "compact",
  maximumFractionDigits: 2,
});
const minus = (text: string) => text.replace(/-/g, "−");
export const rubles = (amount: number) =>
  minus(
    `${Math.abs(amount) >= 100_000 ? compact.format(amount) : integer.format(amount)} ₽`,
  );
const fullRubles = (amount: number) => minus(`${integer.format(amount)} ₽`);
const units = (count: number) => `${integer.format(count)} ${t.pcs}`;
const percentText = (share: number | null) =>
  share === null ? "—" : `${decimal.format(share)} %`;

function measures(totals: Totals): Measures | null {
  if (!totals) return null;
  return {
    sold: value(totals.sales_quantity),
    returned: value(totals.returns_quantity),
    sales: value(totals.sales_amount),
    net: value(totals.net_amount),
  };
}
function sum(items: (Measures | null)[]): Measures | null {
  const known = items.filter((item): item is Measures => item !== null);
  if (!known.length) return null;
  return known.reduce((a, b) => ({
    sold: a.sold + b.sold,
    returned: a.returned + b.returned,
    sales: a.sales + b.sales,
    net: a.net + b.net,
  }));
}
export const returnRate = (m: Measures | null) =>
  m && m.sold > 0 ? (m.returned * 100) / m.sold : null;
export const pointChange = (current: number, previous: number) => {
  const change = current - previous;
  return `${change > 0 ? "+" : ""}${minus(decimal.format(change))} п.п.`;
};
export const change = (current: number, previous: number | undefined) =>
  previous === undefined || previous === 0
    ? null
    : ((current - previous) * 100) / Math.abs(previous);

/** Inclusive ISO days of a period. */
export function days(since: string, until: string) {
  const result: string[] = [];
  const end = Date.parse(`${until}T00:00:00Z`);
  for (
    let at = Date.parse(`${since}T00:00:00Z`);
    at <= end && result.length < 400;
    at += 86_400_000
  )
    result.push(new Date(at).toISOString().slice(0, 10));
  return result;
}
/** One value per day; a missing day of a complete report sold nothing. */
export function dailyValues(
  range: string[],
  daily: Day[] | undefined,
  complete: boolean,
  pick: (day: Day) => number,
) {
  const known = new Map((daily ?? []).map((day) => [day.day, pick(day)]));
  return range.map((day) => known.get(day) ?? (complete ? 0 : null));
}
type Ranked = {
  key: string;
  name: string;
  productId?: string | null;
  providers: string[];
  sold: number;
  returned: number;
  net: number;
};
/** Products of the chosen marketplaces, merged by our product when linked. */
export function rankProducts(sources: Source[], scope: string): Ranked[] {
  const merged = new Map<string, Ranked>();
  for (const source of sources) {
    if (scope !== "all" && source.provider !== scope) continue;
    for (const row of source.rows as Row[]) {
      const key = row.product_id ?? `${source.provider}:${row.key}`;
      const item = merged.get(key) ?? {
        key,
        name: row.name,
        productId: row.product_id,
        providers: [],
        sold: 0,
        returned: 0,
        net: 0,
      };
      if (!item.providers.includes(source.provider))
        item.providers.push(source.provider);
      item.sold += value(row.sales_quantity);
      item.returned += value(row.returns_quantity);
      item.net += value(row.net_amount);
      merged.set(key, item);
    }
  }
  return [...merged.values()];
}

export default function MarketplaceSummary({
  report,
  compare,
}: {
  report: Report;
  compare: Filters["compare"];
}) {
  const request = (metric: string, provider: string, day?: string): ExplainRequest => ({
    source: "sales_summary", metric, period: fixedPeriod(report.period),
    compare: compare === "none" ? null : compare, filters: { view: "marketplace", provider, day },
  });
  const drill = useDrillDown();
  const explain = useExplain();
  const phone = usePhoneLayout();
  const sources = useMemo(
    () => [...report.sources].sort((a, b) => byOrder(a.provider, b.provider)),
    [report.sources],
  );
  const previous = new Map(
    (report.previous?.sources ?? []).map((s) => [s.provider, s]),
  );
  const range = useMemo(
    () => days(report.period.since, report.period.until),
    [report.period.since, report.period.until],
  );
  const previousRange = report.previous
    ? days(report.previous.period.since, report.previous.period.until)
    : [];
  const withData = sources.filter((s) => s.totals);
  const [scope, setScope] = useState("all");
  const activeScope =
    scope === "all" || withData.some((s) => s.provider === scope)
      ? scope
      : "all";
  if (!withData.length)
    return (
      <ScreenBlock id="summary" title={t.title}>
        <Card title={t.title}>
          <EmptyState title={t.empty} reason={sources[0]?.reason ?? t.noData} />
        </Card>
      </ScreenBlock>
    );
  const comparing = compare !== "none" && !!report.previous;
  const groups = [
    ...(withData.length > 1
      ? [
          {
            id: "all",
            label: t.all,
            current: sum(withData.map((s) => measures(s.totals))),
            previous: comparing
              ? sum(
                  withData.map((s) => measures(previous.get(s.provider)?.totals)),
                )
              : null,
            daily: withData,
          },
        ]
      : []),
    ...withData.map((s) => ({
      id: s.provider,
      label: providerName(s.provider),
      current: measures(s.totals),
      previous: comparing ? measures(previous.get(s.provider)?.totals) : null,
      daily: [s],
    })),
  ];
  const series = (items: Source[], pick: (day: Day) => number) =>
    range.map((_, index) =>
      items.reduce<number | null>((total, s) => {
        const v = dailyValues(range, s.daily, s.complete, pick)[index];
        return v === null ? total : (total ?? 0) + v;
      }, null),
    );
  const footnote = (before: number | undefined, show: (n: number) => string) =>
    compare === "none"
      ? t.noComparison
      : before === undefined
        ? t.noPrevious
        : `${t.was}: ${show(before)}`;
  const tiles = (group: (typeof groups)[number]) => {
    const now = group.current!;
    const before = group.previous ?? undefined;
    const rate = returnRate(now),
      beforeRate = returnRate(before ?? null);
    const sold = series(group.daily, (d) => d.sales_quantity),
      back = series(group.daily, (d) => d.returns_quantity);
    return (
      <div className="kpi-grid" data-count={5}>
        <Kpi
          label={t.sold}
          explain={request("sales_quantity", group.id)}
          value={integer.format(now.sold)}
          change={comparing ? change(now.sold, before?.sold) : undefined}
          values={sold}
          trendLabels={range}
          unit={t.pcs}
          hint={footnote(before?.sold, units)}
        />
        <Kpi
          label={t.returned}
          explain={request("returns_quantity", group.id)}
          value={integer.format(now.returned)}
          inverse
          change={comparing ? change(now.returned, before?.returned) : undefined}
          values={back}
          trendLabels={range}
          unit={t.pcs}
          hint={footnote(before?.returned, units)}
        />
        <Kpi
          label={t.rate}
          explain={request("returns_share", group.id)}
          value={percentText(rate)}
          inverse
          values={back.map((returned, index) =>
            returned !== null && sold[index]
              ? (returned * 100) / sold[index]!
              : null,
          )}
          trendLabels={range}
          unit="%"
          hint={
            compare === "none"
              ? t.noComparison
              : beforeRate === null
                ? t.noPrevious
                : `${comparing && rate !== null ? `${pointChange(rate, beforeRate)} (` : ""}${t.was} ${percentText(beforeRate)}${comparing && rate !== null ? ")" : ""}`
          }
        />
        <Kpi
          label={t.sales}
          explain={request("sales_amount", group.id)}
          value={<span title={fullMoney(now.sales)}>{rubles(now.sales)}</span>}
          change={comparing ? change(now.sales, before?.sales) : undefined}
          values={series(group.daily, (d) => value(d.sales_amount))}
          trendLabels={range}
          unit="₽"
          hint={footnote(before?.sales, rubles)}
        />
        <Kpi
          label={t.net}
          explain={request("net_amount", group.id)}
          value={<span title={fullMoney(now.net)}>{rubles(now.net)}</span>}
          change={comparing ? change(now.net, before?.net) : undefined}
          values={series(group.daily, (d) => value(d.net_amount))}
          trendLabels={range}
          unit="₽"
          hint={footnote(before?.net, rubles)}
        />
      </div>
    );
  };
  const top = rankProducts(withData, activeScope)
    .sort((a, b) => b.net - a.net)
    .slice(0, 10);
  const topMax = Math.max(1, ...top.map((item) => Math.abs(item.net)));
  const returned = rankProducts(withData, "all")
    .filter((item) => item.returned > 0)
    .sort((a, b) => b.returned - a.returned || b.net - a.net)
    .slice(0, 5);
  const returnedMax = Math.max(1, ...returned.map((item) => item.returned));
  const rates = withData.map((s) => ({
    provider: s.provider,
    current: measures(s.totals),
    rate: returnRate(measures(s.totals)),
    before: comparing
      ? returnRate(measures(previous.get(s.provider)?.totals))
      : null,
  }));
  const rateMax = Math.max(1, ...rates.map((r) => r.rate ?? 0));
  const open = (item: Ranked) =>
    item.productId
      ? `/products/${encodeURIComponent(item.productId)}`
      : undefined;
  return (
    <>
      <ScreenBlock id="summary" title={t.title}>
        <Card
          title={t.title}
          subtitle={
            `${dateText(report.period.since)} — ${dateText(report.period.until)}${comparing && report.previous
              ? ` · ${t.against} ${dateText(report.previous.period.since)} — ${dateText(report.previous.period.until)}` : ""}`
          }
          className="mp-summary"
        >
          {groups.map((group) =>
            // On a phone each marketplace folds into one line under the total.
            phone && group.id !== "all" && groups.length > 1 ? (
              <details
                key={group.id}
                className="mp-summary-group mp-summary-fold"
                data-provider={group.id}
              >
                <summary>
                  <h3>{group.label}</h3>
                  <span>
                    {rubles(group.current!.net)} · {units(group.current!.sold)}
                  </span>
                </summary>
                {tiles(group)}
              </details>
            ) : (
              <section
                key={group.id}
                className="mp-summary-group"
                aria-label={group.label}
                data-provider={group.id}
              >
                <h3>{group.label}</h3>
                {tiles(group)}
              </section>
            ),
          )}
        </Card>
      </ScreenBlock>
      <ScreenBlock id="trend" title={t.daily}>
        <Card title={t.daily}>
          <Chart
            id="sales.marketplaces.daily"
            label={t.daily}
            type="line"
            unit="₽"
            values={[]}
            labels={range}
            dates={range}
            pointIds={range}
            onPointClick={(point) => {
              if (point.pointId) explain?.(request("net_amount", point.provider ?? "all", point.pointId));
            }}
            period={[report.period.since, report.period.until]}
            previousPeriod={
              comparing && report.previous
                ? [report.previous.period.since, report.previous.period.until]
                : undefined
            }
            comparison={comparing ? compare : "none"}
            basis={t.basis}
            hideCompactValueLabels
            initialSettings={DAILY_SETTINGS}
            series={withData.map((s) => {
              const before = previous.get(s.provider);
              return {
                id: s.provider,
                label: providerName(s.provider),
                values: dailyValues(range, s.daily, s.complete, (d) =>
                  value(d.net_amount),
                ),
                ...(comparing && before
                  ? {
                      previousValues: dailyValues(
                        previousRange,
                        before.daily,
                        before.complete,
                        (d) => value(d.net_amount),
                      ).slice(0, range.length),
                    }
                  : {}),
              };
            })}
          />
        </Card>
      </ScreenBlock>
      <ScreenBlock id="top" title={t.top}>
        <Card
          title={t.top}
          className="mp-top"
          aside={
            withData.length > 1 ? (
              <Segmented
                label={t.scope}
                value={activeScope}
                onChange={setScope}
                items={[
                  { value: "all", label: t.allShort },
                  ...withData.map((s) => ({
                    value: s.provider,
                    label: providerName(s.provider),
                  })),
                ]}
              />
            ) : undefined
          }
        >
          <p className="mp-caption">{t.topCaption}</p>
          <ol className="mp-bars" aria-label={t.top}>
            {top.map((item) => (
              <BarRow
                key={item.key}
                name={item.name}
                share={item.net / topMax}
                color={activeScope === "all" ? "--accent" : `--mp-${activeScope}`}
                value={fullRubles(item.net)}
                title={`${item.name}: ${fullMoney(item.net)}`}
                note={`${t.soldShort} ${units(item.sold)} · ${t.returnedShort} ${units(item.returned)}${activeScope === "all" ? ` · ${item.providers.map(providerName).join(", ")}` : ""}`}
                href={open(item)}
                drill={drill}
              />
            ))}
          </ol>
        </Card>
      </ScreenBlock>
      <ScreenBlock id="returns" title={t.returns}>
        <Card title={t.returns} className="mp-returns">
          <div className="mp-returns-body">
          <section aria-label={t.rateByMarketplace}>
            <h3>{t.rateByMarketplace}</h3>
            <ul className="mp-bars">
              {rates.map((r) => (
                <BarRow
                  key={r.provider}
                  name={providerName(r.provider)}
                  share={(r.rate ?? 0) / rateMax}
                  color={`--mp-${r.provider}`}
                  value={percentText(r.rate)}
                  title={`${providerName(r.provider)}: ${percentText(r.rate)}`}
                  note={`${units(r.current?.returned ?? 0)} ${t.of} ${units(r.current?.sold ?? 0)}${r.before !== null ? ` · ${t.was} ${percentText(r.before)}` : ""}`}
                />
              ))}
            </ul>
          </section>
          <section aria-label={t.topReturns}>
            <h3>{t.topReturns}</h3>
            {returned.length ? (
              <ol className="mp-bars">
                {returned.map((item) => (
                  <BarRow
                    key={item.key}
                    name={item.name}
                    share={item.returned / returnedMax}
                    color="--accent"
                    value={units(item.returned)}
                    title={`${item.name}: ${units(item.returned)}`}
                    note={`${percentText(item.sold ? (item.returned * 100) / item.sold : null)} ${t.ofSold} · ${item.providers.map(providerName).join(", ")}`}
                    href={open(item)}
                drill={drill}
                  />
                ))}
              </ol>
            ) : (
              <p className="muted">{t.noReturns}</p>
            )}
          </section>
          </div>
        </Card>
      </ScreenBlock>
    </>
  );
}
// One line per marketplace (also against the previous period), not one total line.
const DAILY_SETTINGS = {
  ...chartDefaults,
  view: "line" as const,
  grain: "day" as const,
  compare_by: "series" as const,
};
const dateText = (iso: string) => iso.split("-").reverse().join(".");

/** A ranked bar: the full name above, the bar with its value right at the bar end. */
function BarRow({
  name,
  share,
  color,
  value,
  note,
  title,
  href,
  drill,
}: {
  name: string;
  share: number;
  color: string;
  value: string;
  note: string;
  title: string;
  href?: string;
  drill?: (href: string) => void;
}) {
  return (
    <li className="mp-bar" title={title}>
      {href ? (
        <a
          className="mp-bar-name"
          href={href}
          onClick={(event) => {
            if (
              !drill ||
              event.button !== 0 ||
              event.metaKey ||
              event.ctrlKey ||
              event.shiftKey ||
              event.altKey
            )
              return;
            event.preventDefault();
            drill(href);
          }}
        >
          {name}
        </a>
      ) : (
        <span className="mp-bar-name">{name}</span>
      )}
      <span
        className="mp-bar-line"
        style={
          {
            "--share": Math.max(0, Math.min(1, share)),
            "--bar": `var(${color})`,
          } as CSSProperties
        }
      >
        <span className="mp-bar-fill" aria-hidden="true" />
        <strong className="mp-bar-value">{value}</strong>
      </span>
      <small className="mp-bar-note">{note}</small>
    </li>
  );
}
