import { copy2 } from "../../i18n/iteration2";
import { lazy, Suspense } from "react";
import { useLab } from "../context";
import { data } from "../content";
import { c } from "../../i18n/real";
import {
  Count,
  Amount,
  change,
  integer,
  marketName,
  ProductTrend,
} from "../insights";
import {
  Badge,
  Button,
  Card,
  Kpi,
  MarketplaceTag,
  Metric,
  Money,
  ProductThumb,
  Skeleton,
} from "../../ui/primitives";
import { TaskList } from "../shared";
const Chart = lazy(() => import("../../ui/Chart"));
export default function ProductScreen() {
  const { productId, navigate } = useLab();
  const p = data.products.find((p) => p.id === productId) ?? data.products[0];
  const channels = Object.entries(p.channels).filter(([, v]) => v);
  const tasks = data.tasks.filter((t) => t.productId === p.id);
  return (
    <div className="stack dashboard-gap">
      <section className="real-product-hero">
        <div className="product-photo-stage">
          <ProductThumb
            name={p.name}
            photo={p.photo}
            large
            transitionId={p.id}
            transitionActive
          />
        </div>
        <div className="product-story">
          <span className="eyebrow">{p.code} · SLIMTEAM</span>
          <h2>{p.name}</h2>
          <div className="inline">
            {p.marketplaces.map((m) => (
              <MarketplaceTag key={m} market={m} />
            ))}
          </div>
          <Badge tone={p.tone as "warning" | "danger" | "success"}>
            {p.status}
          </Badge>
          <p>{copy2.s122}</p>
          <Button variant="primary" onClick={() => navigate("editor")}>
            {copy2.s123}
          </Button>
        </div>
        <div className="product-key-figure">
          <span>{copy2.s124}</span>
          <Amount value={p.revenue} />
          <ProductTrend product={p} />
        </div>
      </section>
      <div className="kpi-grid">
        <Kpi
          label={c.revenue}
          value={<Amount value={p.revenue} />}
          change={change(p.revenue, p.previous)}
          hint={c.current30}
        />
        <Kpi
          label={c.units}
          value={<Count value={p.units} />}
          values={p.trend.length ? p.trend : undefined}
          trendLabels={p.trendLabels}
          unit={copy2.s125}
          hint={c.trendWeeks}
        />
        <Kpi
          label={c.average}
          value={<Amount value={p.price} compact={false} />}
          hint={copy2.s126}
        />
        <Kpi
          label={c.stock}
          value={integer(p.stock)}
          hint={p.stock === null ? c.noStock : copy2.s127}
        />
      </div>
      <div className="dashboard-main">
        <Card title={copy2.s128}>
          <Suspense fallback={<Skeleton rows={5} />}>
            <Chart
              values={channels.map(([, v]) => v!.revenue! / 1000)}
              labels={channels.map(([id]) => marketName(id))}
              label={copy2.s129}
              unit={c.moneyUnit}
              type="bar"
              categoryIds={channels.map(([id]) => id)}
            />
          </Suspense>
        </Card>
        <Card title={copy2.s130}>
          <div className="economics-list">
            <Metric label={c.average} value={<Money value={p.price} />} />
            <Metric
              label={c.cost}
              value={
                <Money
                  value={p.cost}
                  reason={p.cost === null ? c.noCost : undefined}
                />
              }
            />
            <Metric label={copy2.s131} value={<Money value={p.fees} />} />
            <Metric
              label={copy2.s132}
              value={
                <Money
                  value={p.profit}
                  reason={p.profit === null ? c.noProfit : undefined}
                />
              }
            />
          </div>
        </Card>
      </div>
      <div className="dashboard-main">
        <Card title={copy2.s133}>
          <div className="stock-channel-list">
            {p.stockSources.map((s) => (
              <div key={s.provider} className="row-between">
                <MarketplaceTag market={s.provider} />
                <strong>
                  {integer(s.available)}
                  {copy2.s032}
                </strong>
                <Badge tone={s.complete ? "success" : "warning"}>
                  {s.complete ? c.complete : c.partial}
                </Badge>
              </div>
            ))}
          </div>
        </Card>
        <Card title={copy2.s134}>
          {tasks.length ? (
            <TaskList tasks={tasks} />
          ) : (
            <p className="section-note">{copy2.s135}</p>
          )}
        </Card>
      </div>
    </div>
  );
}
