import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { DataTable } from "../../ui/data";
import { Dialog } from "../../ui/overlays";
import { Button, Card, Checkbox, EmptyState, Input, MarketplaceTag, Toolbar } from "../../ui/primitives";
import { decisionResult } from "../autopilot/decision-result";
import { factPeriod, freezeRequest, rateRows, rateSource, ratesCopy as t } from "./economics-model";
import { providerName } from "./model";
import "./economics-rates.css";

type Rates = components["schemas"]["ResolvedRates"];
const queryKey = ["platform", "economics-rates"];
const rowKey = (row: Rates) => `${row.sku_id}:${row.provider}`;

function Components({ row }: { row: Rates }) {
  return <dl className="economics-rate-values">
    {rateRows(row).map(({ label, value, source }) => (
      <div key={label}>
        <dt>{label}</dt>
        <dd>
          <span className="economics-rate-number">{value}</span>
          {source && (source.kind === "cost_version" || source.kind === "registered_cost")
            && <small className="muted">{rateSource(source)}</small>}
        </dd>
      </div>
    ))}
  </dl>;
}

export function EconomicsRates({ skuId, provider }: { skuId?: string; provider?: Rates["provider"] | "all" }) {
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [missing, setMissing] = useState(false);
  const [cursors, setCursors] = useState<string[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [confirm, setConfirm] = useState<Rates[] | null>(null);
  const filters = { sku_id: skuId, provider: provider === "all" ? undefined : provider,
    search: search.trim(), missing, cursor: cursors.at(-1) };
  const query = useQuery({
    queryKey: [...queryKey, filters],
    queryFn: ({ signal }) => result(api.GET("/v3/price-economics/rates", { params: { query: filters }, signal })),
  });
  const save = useMutation({
    mutationFn: (rows: Rates[]) => decisionResult(api.POST("/v3/price-economics/freeze", {
      body: { items: freezeRequest(rows) },
    })),
    onSuccess: async () => {
      setConfirm(null);
      setSelected([]);
      toast.success(t.frozen);
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "sales", "promos"] }),
      ]);
    },
  });
  const rows = query.data?.items ?? [];
  const checked = rows.filter((row) => row.freeze_token && selected.includes(rowKey(row)));
  const title = skuId ? t.productTitle : t.tab;
  const open = (items: Rates[]) => {
    save.reset();
    setConfirm(items);
  };
  return <Card title={title} className="economics-rates stack">
    {!skuId && query.data?.fact_period && <p className="muted">{factPeriod(query.data.fact_period)}</p>}
    {!skuId && <Toolbar>
      <Input label={t.search} placeholder={t.search} value={search} maxLength={100} onChange={(event) => {
        setSearch(event.target.value);
        setCursors([]);
        setSelected([]);
      }} />
      <Checkbox label={t.missing} showLabel checked={missing} onChange={(value) => {
        setMissing(value);
        setCursors([]);
        setSelected([]);
      }} />
      {query.data?.can_write && <Button disabled={!checked.length} onClick={() => open(checked)}>
        {t.freezeSelected}{checked.length > 0 && ` · ${checked.length}`}
      </Button>}
    </Toolbar>}
    <QueryState query={query} />
    {query.data && !rows.length && <EmptyState title={t.noData} reason={t.noRows} />}
    {skuId && rows.length > 0 && <div className="economics-rate-platforms">
      {rows.map((row) => <section key={rowKey(row)} className="stack">
        <h4><MarketplaceTag market={row.provider} /></h4>
        {row.source && <p className="muted">{rateSource(row.source)}</p>}
        {row.reason && <p className="muted">{row.reason}</p>}
        <Components row={row} />
        {query.data?.can_write && row.freeze_token && <Button variant="secondary" onClick={() => open([row])}>
          {t.freeze}
        </Button>}
      </section>)}
    </div>}
    {!skuId && rows.length > 0 && <DataTable<Rates> tableId="sales.economics-rates" caption={title} data={rows} columns={[
      {
        id: "product", header: t.product, minSize: 172, cell: ({ row: { original: row } }) => <>
          <strong>{row.name}</strong><small className="muted economics-rate-code">{row.code}</small>
          {query.data?.can_write && row.freeze_token && <Checkbox
            label={`${t.select} · ${row.name} · ${providerName(row.provider)}`}
            checked={selected.includes(rowKey(row))}
            onChange={(on) => setSelected((old) => on ? [...old, rowKey(row)] : old.filter((id) => id !== rowKey(row)))} />}
        </>,
      },
      { id: "provider", header: t.provider, cell: ({ row }) => <MarketplaceTag market={row.original.provider} /> },
      { id: "source", header: t.source, cell: ({ row: { original: row } }) => <div className="economics-rate-source">
        {rateSource(row.source)}
        {row.reason && <small className="muted economics-rate-code">{row.reason}</small>}
      </div> },
      { id: "rates", header: t.rates, minSize: 264, cell: ({ row }) => <Components row={row.original} /> },
    ]} />}
    {!skuId && (cursors.length > 0 || query.data?.next_cursor) && <Toolbar>
      {cursors.length > 0 && <Button onClick={() => {
        setCursors((old) => old.slice(0, -1));
        setSelected([]);
      }}>{t.previous}</Button>}
      {query.data?.next_cursor && <Button onClick={() => {
        const next = query.data?.next_cursor;
        if (next) setCursors((old) => [...old, next]);
        setSelected([]);
      }}>{t.next}</Button>}
    </Toolbar>}
    <Dialog open={!!confirm} onOpenChange={(open) => { if (!open && !save.isPending) setConfirm(null); }}
      title={t.freeze} description={t.freezeDescription(confirm?.length ?? 0)}>
      {save.error && <p role="alert">{save.error.message}</p>}
      <Toolbar>
        <Button variant="secondary" disabled={save.isPending} onClick={() => setConfirm(null)}>{t.cancel}</Button>
        <Button disabled={save.isPending || !confirm} onClick={() => { if (confirm) save.mutate(confirm); }}>{t.freezeConfirm}</Button>
      </Toolbar>
    </Dialog>
  </Card>;
}
