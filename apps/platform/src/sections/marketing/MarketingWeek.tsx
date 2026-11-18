import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { DrillLink } from "../../experience/Navigation";
import { date } from "../../lib/format";
import { Card, EmptyState } from "../../ui/primitives";
import { channelNames, m } from "./copy";
import { placementHref } from "./model";
import { marketingKey, MarketingState, read } from "./shared";
import "./marketing.css";

export default function MarketingWeek() {
  const query = useQuery({
    queryKey: [...marketingKey, "week"],
    queryFn: () => read(api.GET("/v3/marketing/week")),
  });
  const groups = [
    { title: m.upcoming, rows: query.data?.upcoming.slice(0, 3) ?? [], clicks: false },
    { title: m.yesterday, rows: query.data?.yesterday.slice(0, 2) ?? [], clicks: true },
  ];
  return <Card title={m.weekTitle} className="m19-card" footer={<DrillLink title={m.allMarketing} href="/sales?tab=ads&marketing=calendar" className="text-link">{m.allMarketing}</DrillLink>}>
    <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
      {groups.every(group => !group.rows.length) ? <EmptyState title={m.empty} reason={m.emptyPlacements} /> : (
        <div className="m19-week">
          {groups.filter(group => group.rows.length).map(group => <div key={group.title}>
            <h3>{group.title}</h3>
            <ul>{group.rows.map(row => <li key={row.id}>
              <DrillLink title={row.title} href={placementHref(row.id)} className="text-link">{row.title}</DrillLink>
              <span className="muted">{date(row.day)} · {channelNames[row.channel]}</span>
              {group.clicks && <span className="numeric">{m.clicks} · {row.clicks}</span>}
            </li>)}</ul>
          </div>)}
        </div>
      )}
    </MarketingState>
  </Card>;
}
