import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ExplainValue } from "../../explain/ExplainValue";
import { DrillLink, useScreenState } from "../../experience/Navigation";
import { ScreenBlock } from "../../experience/ScreenLayout";
import { date } from "../../lib/format";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, EmptyState, OverviewStrip, Select } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { TableRows } from "../../ui/TableRows";
import Chart from "../sales/Chart";
import { adSearchCopy } from "../ads-search/copy";
import { showMoney, showNumber, showPercent } from "../ads-search/model";
import "../ads-search/ads-search.css";

const c = {
  ...adSearchCopy,
  cluster: "Поисковые запросы",
  sku: "Артикул на WB",
  ctr: "Кликабельность (CTR), %",
  cpc: "Цена клика (CPC), ₽",
  cpm: "Цена 1 000 показов (CPM), ₽",
  position: "Средняя позиция в поиске",
  subject: "Категория WB (предмет)",
};

type Cluster = components["schemas"]["SearchCluster"];
const PAGE_SIZE = 25;
const productKey = (account: string, sku: string) => JSON.stringify([account, sku]);
const clusterKey = (row: Cluster) => JSON.stringify([row.account_id, row.external_sku, row.campaign_id, row.phrase]);

export default function SearchSeo({ period, setPeriod }: { period: string; setPeriod: (period: string) => void }) {
  const [selection, setSelection] = useScreenState("seo-sku", params => ({
    account: params.get("account") || "", sku: params.get("sku") || "",
  }));
  const [subject, setSubject] = useState("");
  const [offset, setOffset] = useState(0);
  const [focus, setFocus] = useState<Cluster>();
  const overview = useQuery({
    queryKey: ["platform", "ads-search", "seo", period, selection.account, selection.sku, subject, offset],
    queryFn: ({ signal }) => result(api.GET("/v3/sales/search-clusters", { params: { query: {
      period, account_id: selection.account || undefined, sku: selection.sku || undefined,
      subject: subject || undefined, offset, limit: PAGE_SIZE,
    } }, signal })),
    staleTime: 60_000,
  });
  const allProducts = useQuery({
    queryKey: ["platform", "ads-search", "seo-products", period],
    queryFn: ({ signal }) => result(api.GET("/v3/sales/search-clusters", { params: { query: { period, limit: 1 } }, signal })),
    enabled: !!selection.account,
    staleTime: 60_000,
  });
  const daily = useQuery({
    queryKey: ["platform", "ads-search", "seo-days", period, focus && clusterKey(focus)],
    queryFn: ({ signal }) => result(api.GET("/v3/sales/search-clusters", { params: { query: {
      period, account_id: focus?.account_id, sku: focus?.external_sku,
      campaign_id: focus?.campaign_id, term: focus?.phrase, limit: 1,
    } }, signal })),
    enabled: !!focus,
    staleTime: 60_000,
  });
  const shown = overview.data;
  const pageSum = (key: "views" | "clicks" | "orders") => {
    const values = shown?.rows.map(row => row[key]);
    if (!values?.length || values.some(value => value == null)) return "—";
    return showNumber(values.reduce<number>((sum, value) => sum + Number(value), 0));
  };
  const products = allProducts.data?.products ?? shown?.products ?? [];
  const subjects = [...new Set(products.flatMap(row => row.subject ? [row.subject] : []))].sort((a, b) => a.localeCompare(b, "ru"));
  const headings = [c.cluster, c.sku, c.campaign, c.adViews, c.clicks, c.ctr, c.carts, c.orders, c.position,
    ...(shown?.financial ? [c.spend, c.cpc, c.cpm] : [])];
  const reset = () => { setOffset(0); setFocus(undefined); };
  return <div className="ms3-screen stack">
    <p className="muted">{c.seoSource}</p>
    <div className="ms3-fields ms3-seo-fields">
      <PeriodPicker label={c.period} mode="period" value={period} onChange={value => { setPeriod(value); reset(); }} />
      <Select label={c.subject} value={subject || "__all"} options={[{ value: "__all", label: c.all }, ...subjects.map(value => ({ value, label: value }))]}
        onChange={value => { setSubject(value === "__all" ? "" : value); setSelection({ account: "", sku: "" }); reset(); }} />
      <Select label={c.sku} value={selection.sku ? productKey(selection.account, selection.sku) : "__all"} options={[
        { value: "__all", label: c.all }, ...products.filter(row => !subject || row.subject === subject).map(row =>
          ({ value: productKey(row.account_id, row.external_sku), label: `${row.code || row.external_sku} · ${row.title}` }))]}
        onChange={value => {
          const chosen = products.find(row => productKey(row.account_id, row.external_sku) === value);
          setSelection({ account: chosen?.account_id ?? "", sku: chosen?.external_sku ?? "" });
          reset();
        }} />
    </div>
    <QueryState pending={overview.isPending} error={overview.error} retry={() => void overview.refetch()} />
    {shown?.last_success && <p className="muted">{c.updated} · {date(shown.last_success)}</p>}
    {shown?.reason && <EmptyState title={c.noData} reason={shown.reason} />}
    {!!shown?.rows.length && <>
      <h2>Реклама WB на этой странице</h2>
      <OverviewStrip label="Реклама WB на текущей странице" metrics={[
        { label: "Строк на странице", value: shown.rows.length, note: "из " + shown.total },
        { label: "Показы", value: pageSum("views") },
        { label: "Клики", value: pageSum("clicks") },
        { label: "Заказы", value: pageSum("orders") },
      ]} />
      <ScreenBlock id="search-clusters" title={c.searchClusters}>
        <Card className="stack">
          <TableRows tableId="seo.clusters" caption={c.searchClusters}
            headings={headings} defaultVisible={headings.map((_, index) => index)}>
            {shown.rows.map(row => <tr key={clusterKey(row)}>
              <td>
                <button className="ms3-phrase ms3-text-button" type="button" aria-pressed={!!focus && clusterKey(focus) === clusterKey(row)}
                  onClick={() => setFocus(row)}>{row.phrase}</button>
                {row.status && <div className="ms3-tags"><Badge>{c.clusterStatus[row.status]}</Badge></div>}
              </td>
              <td>{row.external_sku}</td><td>{row.campaign_title}</td>
              <td className="numeric"><ExplainValue request={row.views != null ? { source: "ads_clusters", metric: "views", period: shown.period,
                filters: { account_id: row.account_id, campaign_id: row.campaign_id, sku: row.external_sku, phrase: row.phrase, from: "seo" } } : undefined}>
                {showNumber(row.views)}
              </ExplainValue></td>
              <td className="numeric">{showNumber(row.clicks)}</td><td className="numeric">{showPercent(row.ctr)}</td>
              <td className="numeric">{showNumber(row.carts)}</td><td className="numeric">{showNumber(row.orders)}</td>
              <td className="numeric">{showNumber(row.avg_position)}</td>
              {shown.financial && <><td className="numeric">{showMoney(row.spend)}</td>
                <td className="numeric">{showMoney(row.cpc)}</td><td className="numeric">{showMoney(row.cpm)}</td></>}
            </tr>)}
          </TableRows>
          {shown.total > PAGE_SIZE && <div className="ms3-page">
            <Button type="button" disabled={!offset} onClick={() => { setOffset(offset - PAGE_SIZE); setFocus(undefined); }}>{c.previous}</Button>
            <span>{c.page(offset + 1, Math.min(offset + PAGE_SIZE, shown.total), shown.total)}</span>
            <Button type="button" disabled={offset + PAGE_SIZE >= shown.total} onClick={() => { setOffset(offset + PAGE_SIZE); setFocus(undefined); }}>{c.next}</Button>
          </div>}
        </Card>
      </ScreenBlock>
      <ScreenBlock id="seo-dynamics" title={c.chart}>
        <Card className="stack">
          {focus ? <>
            <p>{focus.phrase} · {c.sku} {focus.external_sku} · {focus.campaign_title}</p>
            <QueryState pending={daily.isPending} error={daily.error} retry={() => void daily.refetch()} />
            {daily.data && (daily.data.days.length ? <div className="ms3-charts">
              {(["avg_position", "orders"] as const).map(key => <Chart key={key} id={`seo.${key}`}
                label={key === "avg_position" ? c.position : c.orders} type={key === "avg_position" ? "line" : "bar"}
                unit={key === "avg_position" ? c.place : c.units}
                aggregation={key === "avg_position" ? "none" : "sum"}
                period={[shown.period.since, shown.period.until]} dates={daily.data.days.map(row => row.day)} labels={daily.data.days.map(row => date(row.day))}
                values={daily.data.days.map(row => row[key] == null ? null : Number(row[key]))} />)}
            </div> : <EmptyState title={c.noData} reason={c.noDays} />)}
          </> : <p className="muted">{c.nearDate}</p>}
        </Card>
      </ScreenBlock>
      <ScreenBlock id="seo-card" title={c.cardCheck}>
        <Card className="stack">
          {!selection.sku ? <p className="muted">{c.chooseCard}</p> : <>
            {shown.factory_href && <DrillLink title={c.factory} href={shown.factory_href}>{c.factory}</DrillLink>}
            {!shown.card_available ? <EmptyState title={c.noData} reason={c.noCard} /> : shown.card_checks.length ?
              <TableRows tableId="seo.card" caption={c.cardCheck} headings={[c.cluster, c.missing]}>
                {shown.card_checks.map(row => <tr key={row.phrase}><td><span className="ms3-phrase">{row.phrase}</span></td>
                  <td><span className="ms3-phrase">{row.missing_words.join(", ")}</span></td></tr>)}
              </TableRows> : <p className="muted">{c.clean}</p>}
          </>}
        </Card>
      </ScreenBlock>
    </>}
    {shown && selection.sku && (!!shown.rows.length || !!shown.zones.length) && <ScreenBlock id="seo-zones" title={c.zones}>
      <Card className="stack">
        {shown.zones.length ? <TableRows tableId="seo.zones" caption={c.zones} headings={[c.placement, c.viewShare, c.orderShare]}>
          {shown.zones.map(row => <tr key={row.placement}><td>{c[row.placement]}</td><td className="numeric">{showPercent(row.views_share)}</td>
            <td className="numeric">{showPercent(row.orders_share)}</td></tr>)}
        </TableRows> : <EmptyState title={c.noData} reason={c.noSkuZones} />}
      </Card>
    </ScreenBlock>}
  </div>;
}
