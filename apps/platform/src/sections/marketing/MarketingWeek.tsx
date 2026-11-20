import { ExplainValue } from "../../explain/ExplainValue";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { DrillLink, useDrillDown } from "../../experience/Navigation";
import { date } from "../../lib/format";
import { Button, ButtonGroup, Card } from "../../ui/primitives";
import { channelNames, m } from "./copy";
import { money, placementHref } from "./model";
import { marketingKey, MarketingState, read } from "./shared";
import { weekCopy as w, weekChange, weekPercent } from "./week-model";
import "./marketing.css";

/** V25: the week's ad spend (marketplace ads + journal «Реклама»), its change, ДРР and placements. */
export default function MarketingWeek({ canWrite = false, finance = false }: { canWrite?: boolean; finance?: boolean }) {
  const drill = useDrillDown();
  const query = useQuery({
    queryKey: [...marketingKey, "week"],
    queryFn: () => read(api.GET("/v3/marketing/week")),
  });
  const spend = query.data?.spend;
  const groups = [
    { title: m.upcoming, rows: query.data?.upcoming.slice(0, 3) ?? [], clicks: false },
    { title: m.yesterday, rows: query.data?.yesterday.slice(0, 2) ?? [], clicks: true },
  ].filter((group) => group.rows.length);
  const total = spend?.total == null ? null : Number(spend.total);
  const hasSpend = !!total || !!Number(spend?.previous_total ?? 0);
  const period = spend ? `${date(spend.since).slice(0, 5)}–${date(spend.until).slice(0, 5)}` : "";
  const actions = canWrite && (
    <ButtonGroup>
      <Button onClick={() => drill(w.addHref)}>{w.add}</Button>
      {finance && <Button variant="ghost" onClick={() => drill(w.attachHref)}>{w.attach}</Button>}
    </ButtonGroup>
  );
  return (
    <Card
      title={m.weekTitle}
      subtitle={spend ? w.period(period) : undefined}
      className="m19-card m25-week"
      footer={<DrillLink title={m.allMarketing} href="/sales?tab=ads&marketing=calendar" className="text-link">{m.allMarketing}</DrillLink>}
    >
      <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
        <SourceFreshness kinds={["ads", "finance"]} />
        {spend && spend.total !== null && hasSpend && (
          <div className="m25-spend">
            <div className="m25-figure">
              <span className="muted small">{w.total}</span>
              <strong><ExplainValue request={{ source: "marketing", metric: "spend", period: { since: spend.since, until: spend.until }, filters: { view: "week" } }}>
                {money(spend.total)}
              </ExplainValue></strong>
              <small className="muted">{weekChange(spend)}</small>
            </div>
            <div className="m25-figure">
              <span className="muted small">{w.drr}</span>
              <strong><ExplainValue request={{ source: "marketing", metric: "drr", period: { since: spend.since, until: spend.until },
                filters: { view: "week" } }} attention={spend.attention}>{spend.drr == null ? "—" : weekPercent(spend.drr)}</ExplainValue></strong>
              <small className="muted" title={w.drrHint}>{spend.drr == null ? w.noDrr : w.drrBase(money(spend.revenue))}</small>
            </div>
          </div>
        )}
        {spend && spend.total !== null && hasSpend && (
          <ul className="m25-sources">
            {spend.sources.map((source) => (
              <li key={source.key}>
                <span title={source.note}>{source.label}</span>
                {source.amount == null ? (
                  <small className="muted">{source.reason}</small>
                ) : (
                  <span className="numeric">{money(source.amount)}</span>
                )}
              </li>
            ))}
          </ul>
        )}
        {spend?.total === null && spend.reason && <p className="muted small">{spend.reason}</p>}
        {groups.length > 0 && (
          <div className="m19-week">
            {groups.map((group) => (
              <div key={group.title}>
                <h3>{group.title}</h3>
                <ul>
                  {group.rows.map((row) => (
                    <li key={row.id}>
                      <DrillLink title={row.title} href={placementHref(row.id)} className="text-link">{row.title}</DrillLink>
                      <span className="muted">{date(row.day)} · {channelNames[row.channel]}</span>
                      {group.clicks && <span className="numeric">{m.clicks} · {row.clicks}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
        {!groups.length && (
          <div className="m25-empty">
            <p className="muted small">
              {hasSpend || spend?.total === null ? w.noPlacements(spend?.placements ?? 0) : w.empty}
            </p>
            {actions}
          </div>
        )}
      </MarketingState>
    </Card>
  );
}
