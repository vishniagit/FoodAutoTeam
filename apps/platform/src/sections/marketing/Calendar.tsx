import { monthPeriod } from "../../explain/model";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../../api/client";
import { date } from "../../lib/format";
import { ScreenBlock, ScreenLayout } from "../../experience/ScreenLayout";
import { Button, ButtonGroup, Card, EmptyState, IconButton, Kpi, Select } from "../../ui/primitives";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { m, channelNames, statusNames } from "./copy";
import { addDays, addMonths, calendarDays, calendarRange, money, monthLabel, moscowNow, options } from "./model";
import type { Channel, Creator, MarketingProduct, Placement, Status } from "./model";
import { marketingKey, MarketingState, read, useMarketingAction } from "./shared";

const weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const all = { value: "all", label: m.all };
type Filters = { creator_id?: string; channel?: Channel; sku_id?: string; status?: Status };

export default function Calendar({
  creators, products, canWrite, finance, open,
}: {
  creators: Creator[]; products: MarketingProduct[]; canWrite: boolean; finance: boolean;
  open: (id: string) => void;
}) {
  const [anchor, setAnchor] = useState(moscowNow);
  const [mode, setMode] = useState<"month" | "week">("month");
  const [filters, setFilters] = useState<Filters>({});
  const [moving, setMoving] = useState<Placement | null>(null);
  const phone = usePhoneLayout();
  const range = calendarRange(anchor, mode);
  const query = useQuery({
    queryKey: [...marketingKey, "calendar", range, filters],
    queryFn: () => read(api.GET("/v3/marketing/calendar", { params: { query: { ...range, ...filters } } })),
  });
  const move = useMarketingAction(({ row, day }: { row: Placement; day: string }) =>
    read(api.PATCH("/v3/marketing/placements/{identity}", {
      params: { path: { identity: row.id } }, body: { version: row.version, planned_on: day },
    })));
  const byDay = new Map<string, Placement[]>();
  for (const row of query.data?.items ?? []) byDay.set(row.day, [...(byDay.get(row.day) ?? []), row]);
  const shift = (step: number) => setAnchor((day) => mode === "month" ? addMonths(day, step) : addDays(day, step * 7));
  const budget = query.data?.budget;
  const label = mode === "month" ? monthLabel(anchor) : `${date(range.since)} – ${date(range.until)}`;
  return (
    <ScreenLayout page="sales:marketing-calendar" className="m19-layout">
      <ScreenBlock id="budget" title={m.budgetPeriod}>
        <div className="m19-budget" aria-label={m.budgetPeriod}>
          {(["plan", "actual", "linked", "unlinked"] as const).map((key) => (
            <Kpi key={key} label={m[key]} value={money(budget?.[key])}
              explain={finance && budget ? { source: "marketing", metric: key, period: monthPeriod(range.month.slice(0, 7)),
                filters: { view: "calendar" } } : undefined}
              hint={finance ? <>{budget?.[key] == null ? m.empty : monthLabel(anchor)}. {m.budgetHelp[key]} {
                key === "unlinked" && <a className="m19-expenses-link" href="/sales?tab=ads&marketing=expenses">{m.expenses}</a>
              }</> : m.noAccess} />
          ))}
        </div>
      </ScreenBlock>
      <ScreenBlock id="calendar" title={m.calendarTitle}>
        <Card title={m.calendarTitle} className="m19-card" aside={
          <ButtonGroup>
            <Button size="compact" aria-pressed={mode === "month"} onClick={() => setMode("month")}>{m.month}</Button>
            <Button size="compact" aria-pressed={mode === "week"} onClick={() => setMode("week")}>{m.week}</Button>
          </ButtonGroup>
        }>
          <div className="m19-filters">
            <Select label={m.creator} value={filters.creator_id ?? "all"} options={[all, ...creators.map(c => ({ value: c.id, label: c.name }))]}
              onChange={(value) => setFilters({ ...filters, creator_id: value === "all" ? undefined : value })} />
            <Select label={m.channel} value={filters.channel ?? "all"} options={[all, ...options(channelNames)]}
              onChange={(value) => setFilters({ ...filters, channel: value === "all" ? undefined : value as Channel })} />
            <Select label={m.product} value={filters.sku_id ?? "all"} options={[all, ...products.map(p => ({ value: p.id, label: p.name }))]}
              onChange={(value) => setFilters({ ...filters, sku_id: value === "all" ? undefined : value })} />
            <Select label={m.status} value={filters.status ?? "all"} options={[all, ...options(statusNames)]}
              onChange={(value) => setFilters({ ...filters, status: value === "all" ? undefined : value as Status })} />
          </div>
          <div className="m19-calendar-nav">
            <ButtonGroup>
              <IconButton label={m.previous} onClick={() => shift(-1)}><ChevronLeft size={16} /></IconButton>
              <IconButton label={m.next} onClick={() => shift(1)}><ChevronRight size={16} /></IconButton>
              <Button size="compact" onClick={() => setAnchor(moscowNow())}>{m.today}</Button>
            </ButtonGroup>
            <strong>{label}</strong>
          </div>
          <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
            {phone && !byDay.size ? <EmptyState title={m.empty} reason={m.emptyPlacements} /> : (
              <div className={phone ? "m19-calendar-list" : "m19-calendar-grid"}>
                {!phone && weekdays.map((day) => <div key={day} className="m19-weekday">{day}</div>)}
                {calendarDays(range.since, range.until).filter(day => !phone || byDay.has(day)).map((day) => (
                  <div key={day} data-marketing-day={day} className="m19-day" data-today={day === moscowNow()}
                    data-other-month={mode === "month" && !day.startsWith(anchor.slice(0, 7))}
                    onDragOver={(event) => { if (moving) event.preventDefault(); }}
                    onDrop={(event) => {
                      event.preventDefault();
                      if (moving && moving.planned_on !== day) move.mutate({ row: moving, day });
                      setMoving(null);
                    }}>
                    <time dateTime={day} title={date(day)}>{phone ? date(day) : Number(day.slice(-2))}</time>
                    {(byDay.get(day) ?? []).map((row) => (
                      <button key={row.id} type="button" className="m19-event" data-channel={row.channel} data-status={row.status}
                        title={`${row.creator_name} · ${statusNames[row.status]}`}
                        draggable={!phone && canWrite && row.status !== "cancelled"}
                        onDragStart={(event) => { event.dataTransfer.setData("text/plain", row.id); setMoving(row); }}
                        onDragEnd={() => setMoving(null)} onClick={() => open(row.id)}>
                        <strong>{row.title}</strong><span>{row.creator_name} · {channelNames[row.channel]}</span>
                      </button>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </MarketingState>
          {!phone && <p className="small muted m19-calendar-note">{m.calendarKey}</p>}
        </Card>
      </ScreenBlock>
    </ScreenLayout>
  );
}
