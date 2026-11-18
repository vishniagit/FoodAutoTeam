import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { date } from "../../lib/format";
import { ScreenBlock, ScreenLayout } from "../../experience/ScreenLayout";
import { DataTable } from "../../ui/data";
import { Button, Card, Checkbox, EmptyState, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { OverflowActions } from "../../ui/OverflowActions";
import Chart from "../sales/Chart";
import { channelNames, formatNames, m, platformNames, statusNames } from "./copy";
import { addDays, calendarDays, money, moscowNow, options } from "./model";
import type { Creator, MarketingLink, MarketingProduct, Placement, Status } from "./model";
import { copyLink, marketingKey, MarketingState, read, useMarketingAction } from "./shared";

const all = { value: "all", label: m.all };
const numeric = { numeric: true };

export function Placements({
  rows, canWrite, show, create, openLinks,
}: {
  rows: Placement[]; canWrite: boolean; show: (id: string) => void; create: () => void; openLinks: (id: string) => void;
}) {
  const [checked, setChecked] = useState<string[]>([]);
  const [status, setStatus] = useState<Status>("agreed");
  const bulk = useMarketingAction(() => read(api.POST("/v3/marketing/placements/bulk-status", {
    body: { status, items: rows.filter(r => checked.includes(r.id)).map(r => ({ id: r.id, version: r.version })) },
  })), () => setChecked([]));
  const columns: ColumnDef<Placement>[] = [
    ...(canWrite ? [{
      id: "select", header: () => <span className="sr-only">{m.selectRow}</span>, meta: { label: m.selectRow },
      enableSorting: false, cell: ({ row }: { row: { original: Placement } }) => <Checkbox
        label={`${m.selectRow} · ${row.original.title}`} checked={checked.includes(row.original.id)}
        onChange={value => setChecked(old => value ? [...old, row.original.id] : old.filter(id => id !== row.original.id))} />,
    }] : []),
    { accessorKey: "day", size: 92, header: m.date, cell: ({ row }) => date(row.original.day) },
    { accessorKey: "title", size: 142, header: m.editPlacement,
      cell: ({ row }) => <div className="m19-text"><button className="text-link" onClick={() => show(row.original.id)}>{row.original.title}</button>
        {row.original.needs_review && <span className="small muted">{m.review}</span>}</div> },
    { accessorKey: "creator_name", size: 116, header: m.creator },
    { accessorKey: "channel", size: 92, header: m.channel, cell: ({ row }) => channelNames[row.original.channel] },
    { accessorKey: "format", size: 80, header: m.format, cell: ({ row }) => formatNames[row.original.format] },
    { id: "products", size: 108, accessorFn: row => row.items.map(i => i.sku_name ?? i.sku_id).join(", "), header: m.products,
      cell: ({ getValue }) => <span className="m19-text">{getValue<string>() || "—"}</span> },
    { accessorKey: "status", size: 88, header: m.status, cell: ({ row }) => statusNames[row.original.status] },
    { accessorKey: "planned_cost", size: 94, header: m.cost, meta: numeric, cell: ({ row }) => money(row.original.planned_cost) },
    { accessorKey: "paid", size: 96, header: m.paid, meta: numeric, cell: ({ row }) => money(row.original.paid) },
    { accessorKey: "clicks", size: 64, header: m.clicks, meta: numeric },
    { id: "links", size: 70, accessorFn: row => row.links.filter(l => l.active).length, header: m.links, meta: numeric,
      cell: ({ row }) => <button className="text-link" aria-label={`${m.links}: ${row.original.title}`}
        onClick={() => openLinks(row.original.id)}>{row.original.links.filter(l => l.active).length}</button> },
  ];
  return <ScreenLayout page="sales:marketing-placements" className="m19-layout">
    <ScreenBlock id="registry" title={m.placements}>
      <Card title={m.placements} className="m19-card" aside={canWrite && <Button size="compact" variant="primary" icon={<Plus size={16} />} onClick={create}>{m.createPlacement}</Button>}>
        {canWrite && checked.length > 0 && <div className="m19-bulk">
          <span>{m.checked} · {checked.length}</span>
          <Select label={m.status} value={status} options={options(statusNames)} onChange={value => setStatus(value as Status)} />
          <Button onClick={() => bulk.mutate()} disabled={bulk.isPending}>{m.changeStatus}</Button>
        </div>}
        <DataTable data={rows} columns={columns} caption={m.placements} tableId="sales.marketing.placements"
          defaultVisible={ids => ids}
          emptyState={<EmptyState title={m.empty} reason={m.emptyPlacements} />} />
      </Card>
    </ScreenBlock>
  </ScreenLayout>;
}

export function Creators({
  rows, canWrite, edit, create,
}: { rows: Creator[]; canWrite: boolean; edit: (row: Creator) => void; create: () => void }) {
  const archive = useMarketingAction((row: Creator) => read(api.DELETE("/v3/marketing/creators/{identity}", {
    params: { path: { identity: row.id }, query: { version: row.version } },
  })));
  const columns: ColumnDef<Creator>[] = [
    { accessorKey: "name", header: m.name, cell: ({ row }) => <span className="m19-text">
      {canWrite ? <button className="text-link" onClick={() => edit(row.original)}>{row.original.name}</button> : row.original.name}
      {row.original.archived && <small className="muted">{m.archived}</small>}</span> },
    { accessorKey: "platform", header: m.channel, cell: ({ row }) => channelNames[row.original.platform] },
    { accessorKey: "placements", header: m.placements, meta: numeric },
    { accessorKey: "planned_cost", header: m.cost, meta: numeric, cell: ({ row }) => money(row.original.planned_cost) },
    { accessorKey: "clicks", header: m.clicks, meta: numeric },
    { accessorKey: "last_day", header: m.lastDay, cell: ({ row }) => row.original.last_day ? date(row.original.last_day) : "—" },
  ];
  return <ScreenLayout page="sales:marketing-creators" className="m19-layout">
    <ScreenBlock id="registry" title={m.creators}>
      <Card title={m.creators} className="m19-card" aside={canWrite && <Button size="compact" variant="primary" icon={<Plus size={16} />} onClick={create}>{m.createCreator}</Button>}>
        <DataTable data={rows} columns={columns} caption={m.creators} tableId="sales.marketing.creators"
          actions={canWrite ? row => row.archived ? [{ id: "restore", label: m.restore, run: () => edit(row) }]
            : [{ id: "archive", label: m.archive, run: () => archive.mutate(row), disabled: archive.isPending }] : undefined}
          emptyState={<EmptyState title={m.empty} reason={m.emptyCreators} />} />
      </Card>
    </ScreenBlock>
  </ScreenLayout>;
}

export function Links({
  placements, products, selectedPlacement, setPlacement, canWrite, create,
}: {
  placements: Placement[]; products: MarketingProduct[]; selectedPlacement: string;
  setPlacement: (id: string) => void; canWrite: boolean; create: () => void;
}) {
  const query = useQuery({
    queryKey: [...marketingKey, "links"],
    queryFn: () => read(api.GET("/v3/marketing/links")),
  });
  const [qrLink, setQrLink] = useState<MarketingLink | null>(null);
  const [link, setLink] = useState("all");
  const [sku, setSku] = useState("all");
  const filtered = (query.data ?? []).filter(row =>
    (selectedPlacement === "all" || row.placement_id === selectedPlacement) && (sku === "all" || row.sku_id === sku));
  const selected = filtered.some(row => row.id === link) ? link : "all";
  const [period, setPeriod] = useState(() => {
    const today = moscowNow();
    return { since: addDays(today, -29), until: today };
  });
  const dayParams = {
    ...period, link_id: selected === "all" ? undefined : selected,
    sku_id: sku === "all" ? undefined : sku, placement_id: selectedPlacement === "all" ? undefined : selectedPlacement,
  };
  const days = useQuery({
    queryKey: [...marketingKey, "link-days", dayParams],
    queryFn: () => read(api.GET("/v3/marketing/links/days", { params: { query: dayParams } })),
    enabled: !!period.since && !!period.until && period.since <= period.until,
    retry: false,
  });
  const generate = useMarketingAction(() => read(api.POST("/v3/marketing/links/catalog")), value =>
    toast.success(`${m.generated} · ${value.created}`));
  const deactivate = useMarketingAction((row: MarketingLink) => read(api.DELETE("/v3/marketing/links/{identity}", {
    params: { path: { identity: row.id }, query: { version: row.version } },
  })));
  const download = useMarketingAction(async () => {
    const { data, response } = await api.GET("/v3/marketing/links/xlsx", { parseAs: "blob" });
    if (!response.ok || !data) throw new Error(m.error);
    const url = URL.createObjectURL(data);
    const anchor = document.createElement("a");
    anchor.download = "marketing-links.xlsx";
    anchor.href = url;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  const titles = new Map(placements.map(p => [p.id, p.title]));
  const columns: ColumnDef<MarketingLink>[] = [
    { accessorKey: "code", header: m.code,
      cell: ({ row }) => <div className="m19-text"><button className="text-link" onClick={() => setLink(row.original.id)}>{row.original.code}</button>
        {!!row.original.label && <span className="small muted">{row.original.label}</span>}</div> },
    { accessorKey: "sku_name", header: m.product },
    { accessorKey: "provider", header: m.provider, cell: ({ row }) => platformNames[row.original.provider] },
    { id: "placement", header: m.editPlacement, accessorFn: row => row.placement_id ? titles.get(row.placement_id) ?? "—" : "—" },
    { accessorKey: "clicks_7", header: m.clicks7, meta: numeric },
    { accessorKey: "clicks_30", header: m.clicks30, meta: numeric },
    { accessorKey: "unique_30", header: m.unique, meta: numeric },
    { accessorKey: "last_click_at", header: m.lastClick, cell: ({ row }) => row.original.last_click_at ? date(row.original.last_click_at) : "—" },
    { accessorKey: "active", header: m.status, cell: ({ row }) => row.original.active ? m.active : m.inactive },
    { id: "copy", header: m.copy, cell: ({ row }) => row.original.active
      ? <Button size="compact" onClick={() => void copyLink(row.original.url)}>{m.copy}</Button> : "—" },
  ];
  const chartDays = days.data?.length ? calendarDays(period.since, period.until) : [];
  const counts = new Map(days.data?.map(p => [p.day, p.clicks]));
  const line = chartDays.map(day => counts.get(day) ?? 0);
  return <ScreenLayout page="sales:marketing-links" className="m19-layout">
    <ScreenBlock id="registry" title={m.links}>
      <Card title={m.links} className="m19-card" aside={<OverflowActions>
        {canWrite && <Button size="compact" variant="primary" onClick={create}>{m.createLink}</Button>}
        {canWrite && <Button size="compact" onClick={() => generate.mutate()} disabled={generate.isPending}>{m.generate}</Button>}
        <Button size="compact" onClick={() => download.mutate()} disabled={download.isPending}>{m.download}</Button>
      </OverflowActions>}>
        <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
          <DataTable data={filtered} columns={columns} caption={m.links} tableId="sales.marketing.links"
            defaultVisible={ids => ids}
            actions={row => [
              { id: "qr", label: m.qr, run: () => setQrLink(row) },
              ...(canWrite && row.active ? [{ id: "deactivate", label: m.deactivate, run: () => deactivate.mutate(row) }] : []),
            ]}
            emptyState={<EmptyState title={m.empty} reason={m.emptyLinks} />} />
        </MarketingState>
      </Card>
    </ScreenBlock>
    <ScreenBlock id="chart" title={m.linkChart}>
      <Card title={m.linkChart} className="m19-card">
        <div className="m19-filters">
          <Select label={m.linkChoice} value={selected} options={[{ value: "all", label: m.allLinks },
            ...filtered.map(row => ({ value: row.id, label: row.label ? `${row.code} · ${row.label}` : row.code }))]} onChange={setLink} />
          <Select label={m.product} value={sku} options={[all, ...products.map(p => ({ value: p.id, label: p.name }))]} onChange={setSku} />
          <Select label={m.editPlacement} value={selectedPlacement}
            options={[all, ...placements.map(p => ({ value: p.id, label: p.title }))]} onChange={setPlacement} />
        </div>
        <MarketingState loading={days.isFetching && !days.data} error={days.error} retry={days.refetch}>
          {chartDays.length ? <Chart id="sales.marketing.links.clicks" label={m.linkChart} values={line}
            labels={chartDays.map(date)} dates={chartDays} unit={m.clicks} series={[{ id: "links", label: m.publicClicks, values: line }]} />
            : <EmptyState title={m.empty} reason={m.emptyDays} />}
        </MarketingState>
        <div className="m19-fields-pair">
          <label>{m.intervalStart}<input type="date" value={period.since} max={period.until} onChange={e => setPeriod({ ...period, since: e.target.value })} /></label>
          <label>{m.intervalEnd}<input type="date" value={period.until} min={period.since} onChange={e => setPeriod({ ...period, until: e.target.value })} /></label>
        </div>
      </Card>
    </ScreenBlock>
    {qrLink && <LinkQr key={qrLink.id} row={qrLink} close={() => setQrLink(null)} />}
  </ScreenLayout>;
}


function LinkQr({ row, close }: { row: MarketingLink; close: () => void }) {
  const query = useQuery({
    queryKey: [...marketingKey, "qr", row.id],
    queryFn: async () => {
      const result = await api.GET("/v3/marketing/links/{identity}/qr", {
        params: { path: { identity: row.id } }, parseAs: "text",
      });
      if (!result.response.ok || !result.data) throw new Error(m.error);
      return result.data;
    },
  });
  const url = query.data ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(query.data) : "";
  return <Dialog open title={m.qr} description={row.url} onOpenChange={value => !value && close()}>
    <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
      {url && <div className="m19-form">
        <img width={220} height={220} src={url} alt={`${m.qr} · ${row.code}`} />
        <Button asChild><a href={url} download={`${row.code}.svg`}>{m.downloadQr}</a></Button>
      </div>}
    </MarketingState>
  </Dialog>;
}
