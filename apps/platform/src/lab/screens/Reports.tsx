import { copy2 } from "../../i18n/iteration2";
import { lazy, Suspense, useState } from "react";
import { data, copy } from "../content";
import { c } from "../../i18n/real";
import { Amount, n, integer, marketName, change } from "../insights";
import {
  Button,
  Card,
  Input,
  Kpi,
  Select,
  Skeleton,
} from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { Dialog, Tabs } from "../../ui/overlays";
import { readReportDraft } from "../../lib/report-draft";
import { date } from "../../lib/format";
import { toast } from "sonner";
const Chart = lazy(() => import("../../ui/Chart"));
export default function Reports() {
  const [initial] = useState(readReportDraft),
    [metric, setMetric] = useState(initial.metric),
    [dimension, setDimension] = useState(initial.dimension),
    [view, setView] = useState(initial.view),
    [name, setName] = useState(initial.reportName),
    [schedule, setSchedule] = useState(false),
    [time, setTime] = useState("09:00");
  const rows =
    dimension === "market"
      ? data.sales.providers.map((p) => ({
          dimension: marketName(p.provider),
          value: metric === "revenue" ? n(p.current.net)! : p.current.units,
        }))
      : data.sales.daily.map((d) => ({
          dimension: date(d.day),
          value:
            metric === "revenue"
              ? n(d.wb)! + n(d.ozon)! + n(d.ym)!
              : data.trends.timeline.find((t) => t.day === d.day)
                ? Object.values(
                    data.trends.timeline.find((t) => t.day === d.day)!.values,
                  ).reduce((s, v) => s + v.units, 0)
                : null,
        }));
  const total = data.sales.total;
  return (
    <div className="report-layout">
      <Card title={copy2.s154}>
        <div className="stack">
          <Input
            label={copy2.s155}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Select
            label={copy2.s156}
            value={metric}
            onChange={setMetric}
            options={[
              { value: "revenue", label: c.revenue },
              { value: "units", label: c.units },
            ]}
          />
          <Select
            label={copy2.s157}
            value={dimension}
            onChange={setDimension}
            options={[
              { value: "market", label: copy2.s147 },
              { value: "date", label: copy2.s158 },
            ]}
          />
          <p className="small muted">
            {c.current30}
            {copy2.s159}
          </p>
          <Button
            variant="primary"
            onClick={() => {
              localStorage.setItem(
                "slimteam:lab:report",
                JSON.stringify({ metric, dimension, view, reportName: name }),
              );
              toast.success(copy.prototypeSaved);
            }}
          >
            {copy2.s160}
          </Button>
          <Button onClick={() => setSchedule(true)}>{copy2.s161}</Button>
        </div>
      </Card>
      <Card title={name}>
        <Tabs
          value={view}
          onChange={setView}
          items={[
            { value: "chart", label: copy2.s162 },
            { value: "pivot", label: copy2.s163 },
            { value: "kpi", label: "KPI" },
          ]}
        />
        <div className="tab-body">
          {view === "chart" ? (
            <Suspense fallback={<Skeleton rows={5} />}>
              <Chart
                values={rows.map((r) =>
                  r.value === null
                    ? null
                    : metric === "revenue"
                      ? r.value / 1000
                      : r.value,
                )}
                labels={rows.map((r) => r.dimension)}
                type={dimension === "market" ? "bar" : "line"}
                categoryIds={
                  dimension === "market"
                    ? data.sales.providers.map((p) => p.provider)
                    : undefined
                }
                label={metric === "revenue" ? c.revenue : c.units}
                unit={metric === "revenue" ? c.moneyUnit : copy2.s041}
              />
            </Suspense>
          ) : view === "pivot" ? (
            <DataTable
              data={rows}
              caption={copy2.s164}
              columns={[
                {
                  accessorKey: "dimension",
                  header: dimension === "market" ? copy2.s147 : copy2.s158,
                },
                {
                  accessorKey: "value",
                  header: metric === "revenue" ? copy2.s165 : c.units,
                },
              ]}
            />
          ) : (
            <Kpi
              label={metric === "revenue" ? c.revenue : c.units}
              value={
                metric === "revenue" ? (
                  <Amount value={n(total.current.net)} />
                ) : (
                  integer(total.current.units)
                )
              }
              change={
                metric === "revenue"
                  ? change(n(total.current.net), n(total.previous.net))
                  : change(total.current.units, total.previous.units)
              }
              values={metric === "revenue" ? data.trend : undefined}
              trendLabels={data.sales.daily.map((d) => date(d.day))}
              hint={c.current30}
            />
          )}
        </div>
      </Card>
      <Dialog
        open={schedule}
        onOpenChange={setSchedule}
        title={copy2.s166}
        description={copy2.s167}
      >
        <Input
          label={copy2.s168}
          type="time"
          value={time}
          onChange={(e) => setTime(e.target.value)}
        />
        <Button
          onClick={() => {
            localStorage.setItem("slimteam:lab:report-schedule", time);
            setSchedule(false);
            toast.success(copy.prototypeSaved);
          }}
        >
          {copy2.s121}
        </Button>
      </Dialog>
    </div>
  );
}
