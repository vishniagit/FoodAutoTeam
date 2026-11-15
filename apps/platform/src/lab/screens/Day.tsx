import { copy2 } from "../../i18n/iteration2";
import { copy3 } from "../../i18n/iteration3";
import { data } from "../content";
import { useLab } from "../context";
import { c } from "../../i18n/real";
import { ArrowUpRight, ArrowRight, CalendarDays, Info } from "lucide-react";
import { Badge, Button, Card, Kpi, Money, Tooltip } from "../../ui/primitives";
import {
  Amount,
  Count,
  change,
  Movers,
  n,
  RevenueChart,
  Waterfall,
  ProductTiles,
} from "../insights";
import { TaskList } from "../shared";
import { date } from "../../lib/format";
export default function Day() {
  const { role, navigate } = useLab();
  const sales = data.sales,
    now = sales.total.current,
    prev = sales.total.previous;
  const days = sales.daily,
    values = days.map((d) => (n(d.wb)! + n(d.ozon)! + n(d.ym)!) / 1000);
  const overdue = data.tasks.filter((t) => t.bucket === "overdue");
  const queue = data.tasks.filter(
    (t) => t.role === "product_manager" || /карточ|контент|фото/i.test(t.title),
  );
  const scoped =
    role === "head"
      ? overdue
      : role === "designer"
        ? queue
        : data.tasks.filter((t) => t.role === "marketplace_manager");
  const title =
    role === "head" ? c.head : role === "designer" ? c.designer : c.manager;
  return (
    <div className="stack dashboard-gap">
      <section className="day-hero">
        <div>
          <span className="eyebrow">
            <CalendarDays size={16} />
            {c.snapshotDate} ·{" "}
            {role === "head"
              ? copy2.s033
              : role === "designer"
                ? copy2.s034
                : copy2.s035}
          </span>
          <h2>{title}</h2>
          <p>
            {role === "head"
              ? copy2.s036
              : role === "designer"
                ? copy2.s037
                : copy2.s038}
          </p>
        </div>
        <Button
          onClick={() => navigate(role === "designer" ? "factory" : "pnl")}
        >
          {role === "designer" ? copy2.s039 : copy2.s040}
          <ArrowUpRight size={16} />
        </Button>
      </section>
      {role === "designer" ? (
        <div className="kpi-grid">
          <Kpi
            label={c.contentQueue}
            value={data.tasks.filter((t) => /карточ/i.test(t.title)).length}
            hint={c.taskSnapshot}
          />
          <Kpi
            label={c.productTasks}
            value={queue.length}
            hint={c.taskSnapshot}
          />
          <Kpi
            label={c.photosAvailable}
            value={data.products.filter((p) => p.photo).length}
            hint={c.localPhotos}
          />
          <Kpi
            label={c.needsMapping}
            value={queue.filter((t) => /сопостав/i.test(t.title)).length}
            hint={c.taskSnapshot}
          />
        </div>
      ) : (
        <div className="kpi-grid">
          <Kpi
            label={c.sales30}
            value={<Amount value={n(now.net)} />}
            change={change(n(now.net), n(prev.net))}
            values={values}
            trendLabels={days.map((d) => date(d.day))}
            hint={c.current30}
          />
          <Kpi
            label={c.units}
            value={<Count value={now.units} />}
            change={change(now.units, prev.units)}
            values={days.map((d) => {
              const row = data.trends.timeline.find((t) => t.day === d.day);
              return row
                ? Object.values(row.values).reduce((s, x) => s + x.units, 0)
                : null;
            })}
            trendLabels={days.map((d) => date(d.day))}
            unit={copy2.s041}
            hint={copy2.s042}
          />
          <Kpi
            label={c.average}
            value={<Amount value={n(now.average)} compact={false} />}
            change={change(n(now.average), n(prev.average))}
            hint={copy2.s043}
          />
          <Kpi
            label={
              role === "designer"
                ? c.contentQueue
                : role === "marketplace_manager"
                  ? copy2.s044
                  : c.overdue
            }
            value={
              role === "designer"
                ? queue.length
                : role === "marketplace_manager"
                  ? scoped.length
                  : overdue.length
            }
            hint={
              <button
                className="text-link kpi-task-link"
                onClick={() => navigate("tasks")}
              >
                {copy3.overdue(data.tasks.length)}
              </button>
            }
          />
          <Kpi
            label={copy3.returnCount}
            value={<Count value={n(now.returns)} />}
            change={change(n(now.returns), n(prev.returns))}
            hint={c.current30}
          />
          <Kpi
            label={role === "head" ? copy3.profitOctober : copy3.inventory}
            value={
              role === "head" ? (
                <Amount
                  value={
                    data.pnl.oct.totals.find((t) => t.key === "before_tax")!
                      .draft
                  }
                />
              ) : (
                <Count
                  value={
                    data.products.filter((p) => p.stock !== null && p.stock > 0)
                      .length
                  }
                />
              )
            }
            hint={
              role === "head"
                ? copy3.filled(
                    data.pnl.oct.totals.find((t) => t.key === "before_tax")!
                      .knownCount,
                    data.pnl.oct.totals.find((t) => t.key === "before_tax")!
                      .rowCodes.length,
                  )
                : c.snapshotDate
            }
          />
        </div>
      )}
      {role === "head" ? (
        <>
          <div className="dashboard-main">
            <Card
              title={c.finance60}
              aside={
                <span className="inline small muted">
                  {copy2.s045}
                  <Tooltip text={c.financeDailyNote}>
                    <button
                      type="button"
                      className="chart-info"
                      aria-label={copy3.financeInfo}
                    >
                      <Info size={16} />
                    </button>
                  </Tooltip>
                </span>
              }
            >
              <RevenueChart financial />
            </Card>
            <Movers />
          </div>
          <div className="dashboard-main">
            <Card
              title={copy2.s046}
              aside={<span className="small muted">{c.days30}</span>}
            >
              <RevenueChart />
            </Card>
            <Waterfall mini />
          </div>
        </>
      ) : role === "designer" ? (
        <>
          <Card
            title={c.productTasks}
            aside={<Badge tone="info">{c.taskSnapshot}</Badge>}
          >
            <p className="section-note">{c.queueNoDesigner}</p>
            <TaskList tasks={queue} />
          </Card>
          <Card title={c.photosAvailable}>
            <p className="section-note">{c.contentUnknown}</p>
            <div className="designer-photo-library">
              <ProductTiles
                products={data.products.filter((p) => p.photo).slice(0, 8)}
              />
            </div>
          </Card>
        </>
      ) : (
        <>
          <div className="dashboard-main">
            <Card title={copy2.s046}>
              <RevenueChart />
            </Card>
            <Card title={c.stockAlerts}>
              <div className="stock-alerts">
                {data.products
                  .filter((p) => p.stock === 0 && p.revenue !== null)
                  .slice(0, 5)
                  .map((p) => (
                    <div key={p.id}>
                      <strong>{p.name}</strong>
                      <div className="row-between">
                        <Badge tone="danger">{copy2.s047}</Badge>
                        <Money value={p.revenue} />
                      </div>
                    </div>
                  ))}
              </div>
            </Card>
          </div>
        </>
      )}
      {role !== "designer" && (
        <Card
          title={role === "head" ? copy2.s048 : title}
          aside={
            <Button variant="ghost" onClick={() => navigate("tasks")}>
              {c.tasks}
              <ArrowRight size={16} />
            </Button>
          }
        >
          <TaskList tasks={scoped.slice(0, 8)} />
        </Card>
      )}
    </div>
  );
}
