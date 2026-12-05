import { useLayoutEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { terms } from "../../i18n/terms";
import { useExplain } from "../../explain/context";
import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionMark, attentionTitle } from "../../ui/Attention";
import { QueryState } from "../../shell/Screens";
import { result } from "../../shell/model";
import { Badge, Button, Card, Checkbox, EmptyState, Select, Textarea } from "../../ui/primitives";
import { TableRows } from "../../ui/TableRows";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { ActionDetail } from "../factory/Actions";
import { adSearchCopy as c, bidCopy } from "../ads-search/copy";
import { mergedMinus, minusChanges, minusTerms, showMoney, showNumber, showPercent } from "../ads-search/model";
import { MinusPreview } from "../ads-search/MinusPreview";
import type { Filters } from "./model";
import "../ads-search/ads-search.css";

type Detail = components["schemas"]["AdsDetail"];
type Campaign = components["schemas"]["Campaign"];
type Zone = components["schemas"]["Zone"];
const placements = ["search", "recommendation"] as const;

export function useAdsDetail({period, provider, compare}: Filters) {
  return useQuery({
    queryKey: ["platform", "ads-search", "summary", period, provider, compare],
    queryFn: ({signal}) => result(api.GET("/v3/sales/ads/detail", {params: {query: {period, provider, compare}}, signal})),
    enabled: provider !== "ym",
    staleTime: 60_000,
  });
}

function CampaignTable({ rows, provider, select, selected, period, financial }: {
  rows: Campaign[]; provider: Campaign["provider"]; select: (campaign: Campaign) => void;
  selected?: Campaign;
  period: Detail["period"]; financial: boolean;
}) {
  const adsExplain = useExplain();
  const zoneColumns = provider === "wb" ? placements.flatMap(placement => [
    ...(financial ? [{ placement, label: c.zoneSpend[placement], metric: "spend_share" as const }] : []),
    { placement, label: c.zoneOrders[placement], metric: "orders_share" as const },
  ]) : [];
  const headings = [c.campaign, ...(financial ? [c.spend] : []), c.clicks, c.orders, ...(financial ? [c.drr] : []),
    ...zoneColumns.map(col => col.label)];
  return <TableRows tableId={`ads-search.${provider}.campaigns`} caption={provider === "wb" ? c.wb : c.ozon}
    headings={headings} defaultVisible={headings.map((_, index) => index)}>
    {rows.map(row => <tr key={`${row.account_id}/${row.campaign_id}`}>
      <td><button type="button" className="ms3-text-button" aria-current={selected === row || undefined}
        onClick={() => select(row)}>{row.title}</button></td>
      {financial && <td className="numeric">{provider === "wb" && row.spend != null && adsExplain ?
        <ExplainValue request={{source: "ads_clusters", metric: "campaign_spend", period,
          filters: {account_id: row.account_id, campaign_id: row.campaign_id}}}>{showMoney(row.spend)}</ExplainValue>
        : showMoney(row.spend)}</td>}
      <td className="numeric">{showNumber(row.clicks)}</td><td className="numeric">{showNumber(row.orders)}</td>
      {financial && <td className="numeric" title={terms.drr.help}>{showPercent(row.drr)}</td>}
      {zoneColumns.map(col => <td className="numeric" key={col.label}>
        {showPercent(row.zones.find(zone => zone.placement === col.placement)?.[col.metric])}
      </td>)}
    </tr>)}
  </TableRows>;
}

function ZoneShare({ zones, metric }: { zones: Zone[]; metric: "spend_share" | "orders_share" }) {
  return <>{placements.map(placement => showPercent(zones.find(zone => zone.placement === placement)?.[metric])).join(" / ")}</>;
}

export function Campaigns({ data, provider, period, draftActor }: {
  data: Detail; provider: "all" | "wb" | "ozon" | "ym"; period: string; draftActor?: string;
}) {
  const [selected, setSelected] = useState<Campaign>();
  const financial = data.financial;
  const providers = (["wb", "ozon"] as const).filter(key => provider === "all" || key === provider);
  return <div className="ms3-screen stack">
    {providers.map(key => {
      const campaigns = data.campaigns.filter(row => row.provider === key);
      const selection = campaigns.find(row => row.account_id === selected?.account_id && row.campaign_id === selected.campaign_id);
      return <Card key={key} title={key === "wb" ? c.wb : c.ozon} className="stack">
          {campaigns.length ? <>
            <CampaignTable rows={campaigns} provider={key} select={setSelected} selected={selection} period={data.period} financial={financial} />
            {selection && <CampaignDetail key={`${selection.account_id}/${selection.campaign_id}`} campaign={selection}
              period={period} financial={financial} draftActor={draftActor} />}
          </> : <EmptyState title={c.noData} reason={key === "ozon" && !data.ozon_connected ? c.noOzon : c.noAds} />}
      </Card>;
    })}
  </div>;
}

function CampaignDetail({ campaign, period, financial, draftActor }: {
  campaign: Campaign; period: string; financial: boolean; draftActor?: string;
}) {
  const [sku, setSku] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const phone = usePhoneLayout();
  const query = useQuery({ queryKey: ["platform", "ads-search", "campaign", campaign.account_id, campaign.campaign_id, period, sku],
    queryFn: ({ signal }) => result(api.GET("/v3/sales/ads/detail", {params: {query: {
      account_id: campaign.account_id, campaign_id: campaign.campaign_id, provider: campaign.provider, sku: sku || undefined, period,
    }}, signal})), staleTime: 60_000 });
  const rows = query.data?.products;
  const isWb = campaign.provider === "wb";
  useLayoutEffect(() => {
    if (phone && isWb) {
      heading.current?.scrollIntoView({ block: "start" });
      heading.current?.focus({ preventScroll: true });
    }
  }, [phone, isWb, campaign.campaign_id]);
  const product = rows?.find(row => row.external_sku === sku);
  return <div className="ms3-detail stack">
    <h3 ref={heading} tabIndex={-1}>{campaign.title}</h3>
    {isWb && <dl className="ms3-campaign-strip">
      {financial && <><div><dt>{c.spend}</dt><dd>{showMoney(campaign.spend)}</dd></div>
        <div><dt>{c.outOfClusters}</dt><dd>{showMoney(campaign.reconciliation?.outside_clusters)}</dd></div>
        <div><dt>{c.spendByZone}</dt><dd><ZoneShare zones={campaign.zones} metric="spend_share" /></dd></div></>}
      <div><dt>{c.ordersByZone}</dt><dd><ZoneShare zones={campaign.zones} metric="orders_share" /></dd></div>
    </dl>}
    {!isWb && <dl className="ms3-campaign-meta">
      <div><dt>{c.strategy}</dt><dd>{campaign.strategy ? (c.strategies[campaign.strategy as keyof typeof c.strategies] ?? campaign.strategy) : "—"}</dd></div>
      <div><dt>{c.placement}</dt><dd>{campaign.placement ? (c.placements[campaign.placement as keyof typeof c.placements] ?? campaign.placement) : "—"}</dd></div>
      {financial && [[c.budget, campaign.budget], [c.dailyBudget, campaign.daily_budget], [c.weeklyBudget, campaign.weekly_budget]].map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{showMoney(value)}</dd></div>)}
    </dl>}
    {isWb && (rows?.length || sku) ? <div className="ms3-fields"><Select label={c.sku} value={sku || "none"}
      onChange={value => setSku(value === "none" ? "" : value)} options={[{value: "none", label: c.pickSku}, ...(rows ?? []).map(row =>
        ({value: row.external_sku, label: `${row.external_sku} · ${row.title}${row.clusters ? ` · ${c.clustersCount(row.clusters)}` : ""}`}))]} /></div> : null}
    <QueryState query={query} />
    {rows && (rows.length ? (!isWb || !sku) && <TableRows tableId={`ads-search.${campaign.provider}.products`}
      caption={c.product} headings={[c.product, c.sku, c.clustersColumn, ...(financial ? [c.spend] : []), c.clicks, c.orders, ...(financial ? [c.drr] : [])]}>
      {rows.map(row => <tr key={row.external_sku}>
        <td>{isWb ? <button className="ms3-text-button" type="button" onClick={() => setSku(row.external_sku)}>{row.title}</button> : row.title}</td>
        <td>{row.external_sku}</td>
        <td className="numeric">{row.clusters ? showNumber(row.clusters) : "—"}</td>
        {financial && <td className="numeric">{showMoney(row.spend)}</td>}
        <td className="numeric">{showNumber(row.clicks)}</td>
        <td className="numeric">{showNumber(row.orders)}</td>
        {financial && <td className="numeric" title={terms.drr.help}>{showPercent(row.drr)}</td>}
      </tr>)}
    </TableRows> : <EmptyState title={c.noData} reason={c.noProducts} />)}
    {isWb && product && query.data && <>
      {!!product.zones.length && <dl className="ms3-campaign-strip ms3-sku-strip">
        {financial && <div><dt>{c.skuSpendByZone}</dt><dd><ZoneShare zones={product.zones} metric="spend_share" /></dd></div>}
        <div><dt>{c.skuOrdersByZone}</dt><dd><ZoneShare zones={product.zones} metric="orders_share" /></dd></div>
      </dl>}
      <ClusterTable data={query.data} campaign={campaign} sku={sku} financial={financial} />
      {draftActor && product.minus != null && <MinusDraft key={sku} campaign={campaign} sku={sku} before={product.minus} actor={draftActor} />}
    </>}
  </div>;
}

function ClusterTable({ data, campaign, sku, financial }: { data: Detail; campaign: Campaign; sku: string; financial: boolean }) {
  if (!data.clusters.length) return <EmptyState title={c.noData} reason={c.noClusters} />;
  const headings = [c.cluster, ...(financial ? [c.spend] : []), c.views, c.clicks, c.ctr, ...(financial ? [c.cpc] : []),
    c.orders, ...(financial ? [c.orderCost] : []), bidCopy.adPosition, c.bid, bidCopy.proposed];
  return <TableRows tableId="ads-search.clusters" caption={c.cluster}
      headings={headings} defaultVisible={headings.map((_, index) => index)}>
      {data.clusters.map(row => {
        const request = {source: "ads_clusters" as const, metric: "spend", period: data.period, filters: {
          account_id: campaign.account_id, campaign_id: campaign.campaign_id, sku, phrase: row.phrase,
        }};
        return <tr key={row.phrase}><td>
          <span className="ms3-phrase">{row.phrase}</span>
          <div className="ms3-tags">{row.attention && <AttentionMark level={row.attention.level} title={attentionTitle(row.attention)}>
            {row.attention.text}
          </AttentionMark>}
            {row.status && <Badge>{c.clusterStatus[row.status]}</Badge>}</div>
        </td>
          {financial && <td className="numeric"><ExplainValue request={row.spend == null ? undefined : request}>{showMoney(row.spend)}</ExplainValue></td>}
          <td className="numeric">{showNumber(row.views)}</td><td className="numeric">{showNumber(row.clicks)}</td><td className="numeric">{showPercent(row.ctr)}</td>
          {financial && <td className="numeric">{showMoney(row.cpc)}</td>}
          <td className="numeric">{showNumber(row.orders)}</td>
          {financial && <td className="numeric">{showMoney(row.order_cost)}</td>}
          <td className="numeric">{showNumber(row.avg_position)}</td>
          <td className="numeric">{showMoney(row.bid)}</td>
          <td className="numeric">
            {/* The reason travels as the link title; a disclosure inside a numeric cell broke the row height. */}
            {row.bid_proposal ? <a className="ms3-bid-proposal" href={`/autopilot?tab=queue&action=${encodeURIComponent(row.bid_proposal.action_id)}`}
              title={row.bid_proposal.explanation}
              aria-label={bidCopy.openDraft(showMoney(row.bid_proposal.bid), row.phrase)}>{showMoney(row.bid_proposal.bid)}</a> : showMoney(null)}
          </td>
        </tr>;
      })}
    </TableRows>;
}

function MinusDraft({ campaign, sku, before, actor }: { campaign: Campaign; sku: string; before: string[]; actor: string }) {
  const [input, setInput] = useState("");
  const [removed, setRemoved] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const added = minusTerms(input);
  const after = mergedMinus(before, added, removed);
  const changes = minusChanges(before, after);
  const cache = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => result(api.POST("/v3/actions", {body: {kind: "ads_minus", provider: "wb", subject: `WB ${campaign.campaign_id} ${sku}`,
      payload: {account_id: campaign.account_id, campaign_id: campaign.campaign_id, external_sku: sku, phrases: added, remove_phrases: removed}}})),
    onSuccess: () => void cache.invalidateQueries({queryKey: ["platform", "actions"]}),
  });
  const saved = mutation.data?.items[0];
  return <details className="ms3-minus">
    <summary>{c.draft}</summary>
    <form className="stack" onSubmit={event => {event.preventDefault(); mutation.mutate();}}>
      <Textarea label={c.newMinus} hint={c.minusHint} value={input} onChange={event => {setInput(event.target.value); mutation.reset();}} />
      {before.length > 0 && <div className="ms3-minus-controls">{before.map(term => <Checkbox key={term}
        checked={removed.includes(term)} label={c.removeMinus(term)} showLabel
        onChange={checked => { setRemoved(checked ? [...removed, term] : removed.filter(item => item !== term)); mutation.reset(); }} />)}</div>}
      <MinusPreview before={before} after={after} />
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      {saved ? <Button type="button" onClick={() => setOpen(saved.id)}>{c.queued}</Button> :
        <Button type="submit" disabled={mutation.isPending || !(changes.added.length || changes.removed.length) || after.length > 1000}>{c.saveDraft}</Button>}
    </form>
    {open && <ActionDetail id={open} canConfirm actor={actor} close={() => setOpen(null)} open={setOpen} />}
  </details>;
}
