import { copy2 } from "../../i18n/iteration2";
import { useState } from "react";
import { data, markets } from "../content";
import { c } from "../../i18n/real";
import {
  Card,
  Kpi,
  Money,
  Select,
  Toolbar,
  EmptyState,
  Badge,
} from "../../ui/primitives";
import {
  Amount,
  Count,
  change,
  integer,
  n,
  RevenueChart,
  marketName,
} from "../insights";
import { DataTable } from "../../ui/data";
import { date } from "../../lib/format";
export default function Sales() {
  const [period, setPeriod] = useState("current"),
    [market, setMarket] = useState("all");
  const totals =
    market === "all"
      ? data.sales.total
      : data.sales.providers.find((p) => p.provider === market)!;
  const current = totals[period as "current" | "previous"];
  const previous = period === "current" ? totals.previous : null;
  const daily = data.sales.daily;
  const trend = daily.map((d) =>
    market === "all"
      ? (n(d.wb)! + n(d.ozon)! + n(d.ym)!) / 1000
      : n(d[market as "wb" | "ozon" | "ym"])! / 1000,
  );
  let cumulative = 0;
  const candidates = data.products
    .map((p) => {
      const channel = p.channels[market as keyof typeof p.channels];
      return {
        ...p,
        revenue:
          period === "previous"
            ? market === "all"
              ? p.previous
              : null
            : market === "all"
              ? p.revenue
              : (channel?.revenue ?? null),
        units:
          period === "previous"
            ? null
            : market === "all"
              ? p.units
              : (channel?.units ?? null),
      };
    })
    .filter((p) => p.revenue !== null)
    .sort((a, b) => b.revenue! - a.revenue!);
  const total = candidates.reduce((sum, p) => sum + p.revenue!, 0);
  const abc = candidates.map((p) => {
    const before = cumulative;
    cumulative += p.revenue!;
    return {
      ...p,
      abc: before / total < 0.8 ? "A" : before / total < 0.95 ? "B" : "C",
    };
  });
  return (
    <div className="stack dashboard-gap">
      <Toolbar>
        <Select
          label={c.period}
          value={period}
          onChange={setPeriod}
          options={[
            { value: "current", label: c.current30 },
            { value: "previous", label: c.previous30 },
          ]}
        />
        <Select
          label={copy2.s147}
          value={market}
          onChange={setMarket}
          options={markets}
        />
        <span className="grow" />
        <span className="small muted">{copy2.s169}</span>
      </Toolbar>
      <div className="kpi-grid">
        <Kpi
          label={c.revenue}
          value={<Amount value={n(current.net)} />}
          change={change(n(current.net), n(previous?.net))}
          values={period === "current" ? trend : undefined}
          trendLabels={daily.map((d) => date(d.day))}
          hint={period === "current" ? c.previous : c.noPrevTrend}
        />
        <Kpi
          label={c.units}
          value={<Count value={current.units} />}
          change={change(current.units, previous?.units ?? null)}
          hint={period === "current" ? c.current30 : c.previous30}
        />
        <Kpi
          label={c.average}
          value={<Amount value={n(current.average)} compact={false} />}
          change={change(n(current.average), n(previous?.average))}
          hint={copy2.s170}
        />
        <Kpi
          label={copy2.s171}
          value={<Amount value={n(current.returns_amount)} />}
          change={change(
            n(current.returns_amount),
            n(previous?.returns_amount),
          )}
          hint={copy2.f10(integer(current.returns))}
        />
      </div>
      <Card
        title={copy2.s172}
        aside={
          <Badge tone="info">
            {period === "current" ? c.current30 : c.previous30}
          </Badge>
        }
      >
        {period === "current" ? (
          <RevenueChart market={market} />
        ) : (
          <EmptyState title={c.noPrevTrend} reason={copy2.s173} />
        )}
      </Card>
      <div className="market-cards">
        {data.sales.providers
          .filter((p) => market === "all" || p.provider === market)
          .map((p) => (
            <Card
              key={p.provider}
              className={`market-card market-${p.provider}`}
            >
              <span className="market-card-name">
                <span
                  className={`series-dot series-${["wb", "ozon", "ym"].indexOf(p.provider) + 1}`}
                />
                {marketName(p.provider)}
              </span>
              <Kpi
                label={c.revenue}
                value={
                  <Amount value={n(p[period as "current" | "previous"].net)} />
                }
                change={
                  period === "current"
                    ? change(n(p.current.net), n(p.previous.net))
                    : null
                }
                values={
                  period === "current"
                    ? daily.map(
                        (d) => n(d[p.provider as "wb" | "ozon" | "ym"])! / 1000,
                      )
                    : undefined
                }
                trendLabels={daily.map((d) => date(d.day))}
                hint={copy2.f11(
                  integer(p[period as "current" | "previous"].units),
                )}
              />
            </Card>
          ))}
      </div>
      <Card
        title={c.abc}
        aside={<span className="small muted">{copy2.s174}</span>}
      >
        <DataTable
          data={abc}
          caption={c.abc}
          columns={[
            { accessorKey: "name", header: copy2.s049 },
            {
              accessorKey: "revenue",
              header: copy2.s165,
              cell: ({ row }) => <Money value={row.original.revenue} />,
            },
            { accessorKey: "units", header: c.units },
            {
              accessorKey: "abc",
              header: "ABC",
              cell: ({ row }) => <Badge tone="info">{row.original.abc}</Badge>,
            },
          ]}
        />
      </Card>
    </div>
  );
}
