import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { date } from "../../lib/format";
import { Inspector } from "../../ui/overlays";
import { Button, ButtonGroup, Checkbox, Input, Select, Textarea } from "../../ui/primitives";
import { channelNames, formatNames, m, platformNames, statusNames } from "./copy";
import { money, moscowInput, moscowNow, options } from "./model";
import type { Creator, MarketingProduct, Placement, Provider } from "./model";
import { copyLink, marketingKey, MarketingState, read, useMarketingAction } from "./shared";

type Schema = components["schemas"];
const none = { value: "__none", label: m.choose };
const numberOrNull = (value: string) => value === "" ? null : Number(value);

export function CreatorEditor({ row, close }: { row?: Creator; close: () => void }) {
  const [fields, setFields] = useState<Schema["MarketingCreatorInput"]>(() => ({
    name: row?.name ?? "", platform: row?.platform ?? "telegram", url: row?.url ?? "",
    audience: row?.audience ?? null, contact: row?.contact ?? "", note: row?.note ?? "",
    archived: row?.archived ?? false,
  }));
  const [aliases, setAliases] = useState(row?.aliases?.join("\n") ?? "");
  const patch = (fields: Partial<Schema["MarketingCreatorInput"]>) => setFields(old => ({ ...old, ...fields }));
  const save = useMarketingAction(async () => {
    const body = { ...fields, aliases: aliases.split("\n").map(v => v.trim()).filter(Boolean) };
    return row
      ? read(api.PUT("/v3/marketing/creators/{identity}", { params: { path: { identity: row.id } }, body: { ...body, version: row.version } }))
      : read(api.POST("/v3/marketing/creators", { body }));
  }, close);
  return <Inspector open title={row ? m.editCreator : m.createCreator} onOpenChange={open => !open && close()}>
    <form className="m19-form" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <Input label={m.name} value={fields.name} required maxLength={300} onChange={e => patch({ name: e.target.value })} />
      <Select label={m.channel} value={fields.platform} options={options(channelNames)}
        onChange={platform => patch({ platform: platform as Schema["MarketingCreatorInput"]["platform"] })} />
      <Input type="url" label={m.profile} value={fields.url} maxLength={1000} onChange={e => patch({ url: e.target.value })} />
      <Input type="number" min={0} label={m.audience} value={fields.audience ?? ""} onChange={e => patch({ audience: numberOrNull(e.target.value) })} />
      <Input label={m.contact} value={fields.contact} maxLength={500} onChange={e => patch({ contact: e.target.value })} />
      <Textarea label={m.aliases} value={aliases} onChange={e => setAliases(e.target.value)} />
      <Textarea label={m.note} value={fields.note} maxLength={4000} onChange={e => patch({ note: e.target.value })} />
      {row && <Checkbox label={m.archived} checked={Boolean(fields.archived)} onChange={archived => patch({ archived })} />}
      <Button type="submit" variant="primary" disabled={save.isPending}>{m.save}</Button>
    </form>
  </Inspector>;
}

export function PlacementPanel({
  identity, creators, products, canWrite, finance, close, findExpense,
}: {
  identity: string; creators: Creator[]; products: MarketingProduct[]; canWrite: boolean;
  finance: boolean; close: () => void; findExpense: (id: string) => void;
}) {
  const query = useQuery({
    queryKey: [...marketingKey, "placement", identity], enabled: !!identity,
    queryFn: () => read(api.GET("/v3/marketing/placements/{identity}", { params: { path: { identity } } })),
  });
  return <Inspector open title={identity ? m.editPlacement : m.createPlacement} onOpenChange={value => !value && close()}>
    <MarketingState loading={!!identity && query.isPending} error={query.error} retry={query.refetch}>
      {(!identity || query.data) && <PlacementEditor key={query.data?.id ?? "new"} row={query.data}
        creators={creators} products={products} canWrite={canWrite} finance={finance} close={close} findExpense={findExpense} />}
    </MarketingState>
  </Inspector>;
}

function PlacementEditor({
  row, creators, products, canWrite, finance, close, findExpense,
}: {
  row?: Placement; creators: Creator[]; products: MarketingProduct[]; canWrite: boolean; finance: boolean;
  close: () => void; findExpense: (id: string) => void;
}) {
  const [body, setBody] = useState<Schema["MarketingPlacementInput"]>(() => ({
    title: row?.title ?? "", creator_id: row?.creator_id ?? "", format: row?.format ?? "post",
    planned_on: row?.planned_on ?? moscowNow(), status: row?.status ?? "planned",
    reach: row?.reach ?? null, views: row?.views ?? null, erid: row?.erid ?? "", note: row?.note ?? "",
    items: row?.items.map(({ sku_id, providers }) => ({ sku_id, providers })) ?? [],
  }));
  const [cost, setCost] = useState(row?.planned_cost ?? "");
  const [published, setPublished] = useState(moscowInput(row?.published_at ?? null));
  const [sku, setSku] = useState("");
  const patch = (values: Partial<Schema["MarketingPlacementInput"]>) => setBody(old => ({ ...old, ...values }));
  const items = body.items ?? [];
  const byId = new Map(products.map(p => [p.id, p]));
  const version = useState(row?.version)[0];
  const save = useMarketingAction(() => {
    const payload = { ...body, published_at: published ? published + ":00+03:00" : null,
      ...(finance ? { planned_cost: cost === "" ? null : String(cost) } : {}) };
    return row
      ? read(api.PUT("/v3/marketing/placements/{identity}", { params: { path: { identity: row.id } }, body: { ...payload, version: version! } }))
      : read(api.POST("/v3/marketing/placements", { body: payload }));
  }, close);
  const detach = useMarketingAction((id: string) => read(api.POST("/v3/marketing/expenses/detach", {
    body: { placement_id: row!.id, opex_entry_id: id },
  })));
  const toggle = (id: string, provider: Provider, enabled: boolean) => patch({
    items: items.map(item => item.sku_id === id ? { ...item, providers: enabled
      ? [...item.providers, provider] : item.providers.filter(p => p !== provider) } : item),
  });
  return <div className="m19-form">
    {row?.needs_review && <p className="small muted">{m.review}</p>}
    <form className="m19-form" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <fieldset disabled={!canWrite} className="m19-fields">
        <Input label={m.name} value={body.title} required maxLength={300} onChange={e => patch({ title: e.target.value })} />
        <Select label={m.creator} disabled={!canWrite} value={body.creator_id || none.value} options={[none, ...creators.filter(c => !c.archived || c.id === row?.creator_id)
          .map(c => ({ value: c.id, label: c.name }))]} onChange={creator_id => patch({ creator_id: creator_id === none.value ? "" : creator_id })} />
        <div className="m19-fields-pair">
          <Select label={m.format} disabled={!canWrite} value={body.format} options={options(formatNames)}
            onChange={format => patch({ format: format as Schema["MarketingPlacementInput"]["format"] })} />
          <Select label={m.status} disabled={!canWrite} value={body.status} options={options(statusNames)}
            onChange={status => patch({ status: status as Placement["status"] })} />
          <Input label={m.plannedOn} type="date" required value={body.planned_on} onChange={e => patch({ planned_on: e.target.value })} />
          <Input label={m.publishedAt} type="datetime-local" value={published} onChange={e => setPublished(e.target.value)} />
          <Input label={m.cost} type={finance ? "number" : "text"} min={0} step="0.01" value={finance ? cost : "—"}
            disabled={!finance} onChange={e => setCost(e.target.value)} />
          <Input label={m.erid} value={body.erid ?? ""} maxLength={200} onChange={e => patch({ erid: e.target.value })} />
          <Input label={m.reach} type="number" min={0} value={body.reach ?? ""} onChange={e => patch({ reach: numberOrNull(e.target.value) })} />
          <Input label={m.views} type="number" min={0} value={body.views ?? ""} onChange={e => patch({ views: numberOrNull(e.target.value) })} />
        </div>
        <Textarea label={m.note} value={body.note} maxLength={4000} onChange={e => patch({ note: e.target.value })} />
        <div className="m19-fields">
          <h3>{m.products}</h3>
          {items.map((item) => (
            <div key={item.sku_id} className="m19-item">
              <strong>{byId.get(item.sku_id)?.name ?? item.sku_id}</strong>
              <div className="m19-item-actions">
                {canWrite ? options(platformNames).map(p => <Checkbox key={p.value} showLabel label={p.label} checked={item.providers.includes(p.value)}
                  onChange={value => toggle(item.sku_id, p.value, value)} />) : item.providers.map(p => platformNames[p]).join(", ")}
                {canWrite && <Button type="button" variant="ghost" size="compact" onClick={() => patch({
                  items: items.filter(i => i.sku_id !== item.sku_id),
                })}>{m.remove}</Button>}
              </div>
              {item.providers.filter(p => !byId.get(item.sku_id)?.providers.includes(p)).map(p =>
                <span key={p} className="small muted">{m.noOffers} {platformNames[p]}</span>)}
            </div>
          ))}
          {canWrite && <div className="m19-fields-pair">
            <Select label={m.product} value={sku || none.value} options={[none, ...products.filter(p => !items.some(i => i.sku_id === p.id))
              .map(p => ({ value: p.id, label: p.name }))]} onChange={value => setSku(value === none.value ? "" : value)} />
            <Button type="button" disabled={!sku} onClick={() => {
              patch({ items: [...items, { sku_id: sku, providers: byId.get(sku)?.providers.length
                ? byId.get(sku)!.providers : ["wb", "ozon"] }] });
              setSku("");
            }}>{m.addProduct}</Button>
          </div>}
        </div>
      </fieldset>
      {canWrite && <Button type="submit" variant="primary" disabled={save.isPending || !body.creator_id || items.some(i => !i.providers.length)}>{m.save}</Button>}
    </form>
    {!!row?.links.length && <div className="m19-fields">
      <h3>{m.links}</h3>
      {row.links.map(link => <div className="m19-detail-row" key={link.id}>
        <span>{link.sku_name} · {platformNames[link.provider]} · {link.active ? link.code : m.inactive}</span>
        {link.active && <Button size="compact" onClick={() => void copyLink(link.url)}>{m.copy}</Button>}
      </div>)}
    </div>}
    {row && <div className="m19-fields">
      <h3>{m.paidOf(money(row.paid), money(row.planned_cost))}</h3>
      {row.expenses.map(expense => <div className="m19-detail-row" key={expense.id}>
        <a className="text-link" href={expense.journal_href ?? undefined}>
          {date(expense.day)} · {expense.counterparty || m.journal} · {money(expense.amount_share)}
        </a>
        {canWrite && finance && <Button size="compact" onClick={() => detach.mutate(expense.id)} disabled={detach.isPending}>{m.detach}</Button>}
      </div>)}
      {canWrite && finance && <ButtonGroup><Button onClick={() => findExpense(row.id)}>{m.manualAttach}</Button></ButtonGroup>}
    </div>}
  </div>;
}

export function LinkEditor({
  products, placements, close,
}: { products: MarketingProduct[]; placements: Placement[]; close: () => void }) {
  const [body, setBody] = useState<Schema["MarketingLinkInput"]>({ sku_id: "", provider: "wb", label: "", placement_id: null });
  const save = useMarketingAction(() => read(api.POST("/v3/marketing/links", { body })), close);
  const product = products.find(p => p.id === body.sku_id);
  return <Inspector open title={m.createLink} onOpenChange={open => !open && close()}>
    <form className="m19-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <p className="small muted">{m.linkDescription}</p>
      <Select label={m.product} value={body.sku_id || none.value} options={[none, ...products.map(p => ({ value: p.id, label: p.name }))]}
        onChange={sku_id => setBody({ ...body, sku_id: sku_id === none.value ? "" : sku_id })} />
      <Select label={m.provider} value={body.provider} options={options(platformNames)}
        onChange={provider => setBody({ ...body, provider: provider as Provider })} />
      {product && !product.providers.includes(body.provider) && <span className="small muted">{m.noOffers} {platformNames[body.provider]}</span>}
      <Select label={m.editPlacement} value={body.placement_id ?? none.value} options={[none, ...placements.map(p => ({ value: p.id, label: p.title }))]}
        onChange={placement_id => setBody({ ...body, placement_id: placement_id === none.value ? null : placement_id })} />
      <Input label={m.label} value={body.label} maxLength={300} onChange={e => setBody({ ...body, label: e.target.value })} />
      <Button type="submit" variant="primary" disabled={save.isPending || !product?.providers.includes(body.provider)}>{m.save}</Button>
    </form>
  </Inspector>;
}
