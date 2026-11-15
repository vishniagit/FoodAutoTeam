import { useState } from "react";
import type { Me, Prefs, SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Card,
  Kpi,
  Select,
  Toolbar,
  Input,
  Button,
  Badge,
} from "../../ui/primitives";
import { Tabs } from "../../ui/overlays";
import { date } from "../../lib/format";
import { sales as t } from "./copy";
import {
  filters as readFilters,
  numeric,
  providerName,
  seriesFor,
  validRange,
  type Filters,
} from "./model";
import { useOverview, useTrends } from "./queries";
import { Value, Missing } from "./shared";
import Chart from "./Chart";
import { Trends, ABC, Geo, Funnel, Ads } from "./analytics";
import Prices from "./Prices";
import "./sales.css";
export type SelectProduct = (item: SearchItem) => void;
export default function Sales({
  me,
  update,
  select,
}: {
  me: Me;
  update: (patch: Partial<Prefs>) => void;
  select: SelectProduct;
}) {
  const filters = readFilters(me.prefs.sales);
  const [tab, setTab] = useState("overview");
  const [periodMode, setPeriodMode] = useState(
    filters.period.includes(":")
      ? "custom"
      : /^\d{4}-\d{2}$/.test(filters.period)
        ? "month"
        : filters.period,
  );
  const [month, setMonth] = useState(
    /^\d{4}-\d{2}$/.test(filters.period)
      ? filters.period
      : new Date(
          Date.UTC(
            new Date().getUTCFullYear(),
            new Date().getUTCMonth() - 1,
            1,
          ),
        )
          .toISOString()
          .slice(0, 7),
  );
  const [since, setSince] = useState(filters.period.split(":")[0]);
  const [until, setUntil] = useState(filters.period.split(":")[1] ?? "");
  const [invalid, setInvalid] = useState(false);
  const change = (patch: Partial<Filters>) =>
    update({ sales: { ...filters, ...patch } });
  return (
    <div className="p5-sales stack dashboard-gap">
      <Toolbar>
        <div className="p5-toolbar row">
          <Select
            label={t.period}
            value={periodMode}
            options={t.periods}
            onChange={(value) => {
              setPeriodMode(value);
              setInvalid(false);
              if (value !== "month" && value !== "custom")
                change({ period: value });
            }}
          />
          {(periodMode === "month" || periodMode === "custom") && (
            <form
              className="p5-period-input"
              onSubmit={(e) => {
                e.preventDefault();
                const period =
                  periodMode === "month" ? month : `${since}:${until}`;
                const ok =
                  periodMode === "month"
                    ? /^\d{4}-\d{2}$/.test(month)
                    : validRange(since, until);
                setInvalid(!ok);
                if (ok) change({ period });
              }}
            >
              {periodMode === "month" ? (
                <Input
                  label={t.month}
                  type="month"
                  required
                  value={month}
                  min="2000-01"
                  max="2100-12"
                  onChange={(e) => setMonth(e.target.value)}
                />
              ) : (
                <>
                  <Input
                    label={t.since}
                    type="date"
                    required
                    value={since}
                    onChange={(e) => setSince(e.target.value)}
                  />
                  <Input
                    label={t.until}
                    type="date"
                    required
                    value={until}
                    onChange={(e) => setUntil(e.target.value)}
                  />
                </>
              )}
              <Button type="submit">{t.apply}</Button>
            </form>
          )}
          <Select
            label={t.provider}
            value={filters.provider}
            options={t.providers}
            onChange={(provider) =>
              change({ provider: provider as Filters["provider"] })
            }
          />
          <Select
            label={t.compare}
            value={filters.compare}
            options={t.comparisons}
            onChange={(compare) =>
              change({ compare: compare as Filters["compare"] })
            }
          />
        </div>
      </Toolbar>
      {invalid && <p role="alert">{t.invalid}</p>}
      <div className="p5-tabs">
        <Tabs
          value={tab}
          onChange={setTab}
          label={t.title}
          items={t.tabs.map((item) => ({
            ...item,
            content:
              tab === item.value ? (
                item.value === "overview" ? (
                  <Overview filters={filters} select={select} />
                ) : item.value === "trends" ? (
                  <Trends filters={filters} select={select} />
                ) : item.value === "abc" ? (
                  <ABC filters={filters} select={select} />
                ) : item.value === "geo" ? (
                  <Geo filters={filters} />
                ) : item.value === "funnel" ? (
                  <Funnel filters={filters} />
                ) : item.value === "prices" ? (
                  <Prices filters={filters} me={me} />
                ) : (
                  <Ads filters={filters} select={select} />
                )
              ) : undefined,
          }))}
        />
      </div>
    </div>
  );
}
function Overview({
  filters,
  select,
}: {
  filters: Filters;
  select: SelectProduct;
}) {
  const query = useOverview(filters),
    trends = useTrends(filters),
    data = query.data;
  const daily = data ? seriesFor(data.daily) : null;
  return (
    <div className="stack dashboard-gap p5-overview">
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {data && (
        <>
          <div className="kpi-grid">
            {Object.entries(t.metrics).map(([key, label]) => (
              <Kpi
                key={key}
                label={label}
                value={
                  <Value
                    value={data.current[key]}
                    currency={["revenue", "average_price"].includes(key)}
                    percent={["drr", "buyout_rate"].includes(key)}
                  />
                }
                change={numeric(data.delta_pct[key])}
                hint={
                  filters.compare === "none" ? (
                    t.noComparison
                  ) : (
                    <>
                      <span title={data.delta_pct[key]?.reason ?? undefined}>
                        {t.absolute}:{" "}
                        <Value
                          value={data.delta[key]}
                          currency={["revenue", "average_price"].includes(key)}
                        />
                      </span>
                    </>
                  )
                }
              />
            ))}
          </div>
          <Card
            title={t.daily}
            aside={
              <Badge tone="info">
                {date(data.period.since)} — {date(data.period.until)}
              </Badge>
            }
          >
            {daily && (
              <Chart
                label={t.daily}
                labels={daily.labels.map(date)}
                values={daily.series[0]?.values ?? []}
                series={daily.series}
                unit={t.rubles}
              />
            )}
          </Card>
          <div className="market-cards">
            {data.providers.map((p) => (
              <Card
                key={p.provider}
                className={`market-card market-${p.provider}`}
              >
                <span className="market-card-name">
                  <span
                    className={`series-dot series-${["wb", "ozon", "ym"].indexOf(p.provider) + 1}`}
                  />
                  {providerName(p.provider)}
                </span>
                <Kpi
                  label={t.revenue}
                  value={<Value value={p.current.revenue} currency />}
                  hint={
                    <>
                      {t.share}: <Value value={p.share} percent /> ·{" "}
                      <Value value={p.current.units} /> {t.units}
                    </>
                  }
                />
              </Card>
            ))}
          </div>
          <Card title={t.shares}>
            <Chart
              label={t.shares}
              type="bar"
              labels={data.providers.map((p) => providerName(p.provider))}
              categoryIds={data.providers.map((p) => p.provider)}
              values={data.providers.map((p) => numeric(p.share))}
              unit={t.percent}
            />
          </Card>
          <Card title={t.signals}>
            <QueryState
              pending={trends.isPending}
              error={trends.error}
              retry={() => void trends.refetch()}
            />
            {trends.data && <Movers data={trends.data} select={select} />}
          </Card>
          <p className="p5-note">
            {t.source}: {data.source}
          </p>
        </>
      )}
    </div>
  );
}
export function Movers({
  data,
  select,
}: {
  data: NonNullable<ReturnType<typeof useTrends>["data"]>;
  select: SelectProduct;
}) {
  return (
    <div className="p5-movers">
      {(["growing", "falling"] as const).map((key) => (
        <div key={key}>
          <h3>{t[key]}</h3>
          <ul className="live-list">
            {data[key].map((row) => (
              <li key={row.id}>
                <button
                  className="p5-link"
                  onClick={() =>
                    select({ kind: "product", id: row.id, title: row.name })
                  }
                >
                  {row.name}
                  <small>{row.code}</small>
                </button>
                <div>
                  <Value value={row.delta} currency />
                  <small className="muted">
                    {row.small_base ? (
                      t.small
                    ) : (
                      <Value value={row.delta_pct} percent />
                    )}
                  </small>
                </div>
              </li>
            ))}
          </ul>
          {!data[key].length && <Missing reason={data.reason} />}
        </div>
      ))}
    </div>
  );
}
