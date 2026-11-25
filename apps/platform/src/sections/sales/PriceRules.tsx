import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ExplainValue } from "../../explain/ExplainValue";
import { snapshotPeriod } from "../../explain/operational";
import { date, money, oneDecimal } from "../../lib/format";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { DataTable } from "../../ui/data";
import { Dialog } from "../../ui/overlays";
import { Button, Card, Checkbox, EmptyState, Input, MarketplaceTag, Select, Toolbar } from "../../ui/primitives";
import { decisionResult } from "../autopilot/decision-result";
import { exactAmount } from "../finance/model";
import { providerName } from "./model";
import { useScreenParams } from "../../experience/Navigation";
import { rateSource, ratesCopy } from "./economics-model";
import "./price-rules.css";

type Floor = components["schemas"]["FloorRow"];
type Provider = Floor["provider"];
type Option = { id: string; name: string; provider?: Provider };
type PromoSku = components["schemas"]["PromoSKU"];
type Promo = components["schemas"]["Promo"];
export const priceRules = {
  floors: "Минимумы цен",
  minimum: "Действует",
  channelMinimum: "Для площадки",
  defaultMinimum: "Общий минимум",
  minimumHint: "Действует больший из общего минимума и минимума для площадки",
  edit: "Изменить минимум",
  fromMargin: "Заполнить из маржи",
  margin: "Целевая маржа, %",
  set: "Минимум, ₽",
  apply: "Сохранить",
  reset: "Сбросить настройку площадки",
  selected: "Выбрано",
  saved: "Минимумы сохранены",
  product: "Товар",
  provider: "Площадка",
  filter: "Поиск по товарам",
  empty: "Нет данных",
  noProducts: "Нет товаров для выбранных фильтров.",
  next: "Следующие товары",
  previous: "Предыдущие товары",
  promo: "Акции",
  promoSelect: "Акция из календаря",
  promoEmpty: "В локальном календаре нет действующих и будущих акций.",
  promoPricesEmpty: "В снимке календаря нет цен акции по SKU.",
  participation: "Участие",
  joined: "Участвует",
  notJoined: "Не участвует",
  actionPrice: "Цена в акции",
  planDiscount: "Рекомендуемая скидка",
  maxActionPrice: "Максимальная цена",
  profit: "Прибыль",
  marginValue: "Маржа",
  captured: "Данные акции на",
  capturePending: "Получена одна из двух выборок площадки.",
  financeRequired: "Цены, прибыль и маржа доступны с правом на финансы.",
  previousPromoPage: "Предыдущие SKU",
  nextPromoPage: "Следующие SKU",
  period: "Период",
  noSettings: "Нет настройки",
};
const t = priceRules;
const PAGE = 30;

export const displayMoney = (value?: string | number | null) =>
  value == null ? t.empty : money(Number(value));

export { oneDecimal };

const promoClock = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Moscow", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
});

export function promoFreshness(joined?: string | null, candidates?: string | null) {
  const dates = [joined, candidates].flatMap((value) => value ? [Date.parse(value)] : []).filter(Number.isFinite);
  if (!dates.length) return null;
  return { stamp: promoClock.format(Math.min(...dates)).replace(",", ""), partial: dates.length === 1 };
}

function promoMoney(value: string | null, currency: string | null) {
  if (value == null || !currency) return t.empty;
  if (currency === "RUB") return displayMoney(value);
  return new Intl.NumberFormat("ru-RU", { style: "currency", currency, minimumFractionDigits: 2 }).format(Number(value));
}

function key(row: Floor) {
  return `${row.sku_id}:${row.provider}`;
}

export function PriceFloors({ options }: { options: Option[] }) {
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [edit, setEdit] = useState<Floor | "margin" | null>(null);
  const [value, setValue] = useState("");
  const names = new Map(options.map((row) => [row.id, row.name]));
  const matching = options.filter((row) => row.name.toLocaleLowerCase("ru").includes(search.trim().toLocaleLowerCase("ru")));
  const ids = Array.from(new Set(matching.map((row) => row.id)));
  const skuIds = ids.slice(page * PAGE, (page + 1) * PAGE);
  const queryKey = ["platform", "marketplace-price-floors", skuIds];
  const query = useQuery({
    queryKey,
    enabled: skuIds.length > 0,
    queryFn: ({ signal }) => result(api.GET("/v3/sales/price-floors", { params: { query: { sku_ids: skuIds } }, signal })),
  });
  const rows = query.data?.items.filter((item) =>
    matching.some((row) => row.id === item.sku_id && (!row.provider || row.provider === item.provider))) ?? [];
  const checked = rows.filter((row) => selected.includes(key(row)));
  const amount = exactAmount(value);
  const canSave = amount !== null && (edit === "margin"
    ? Number(amount) >= 0 && Number(amount) < 100
    : Number(amount) > 0);
  const save = useMutation({
    mutationFn: (clear: boolean) => {
      const changing = edit === "margin" ? checked : edit ? [edit] : [];
      return decisionResult(api.PUT("/v3/sales/price-floors", {
        body: {
          items: changing.map((row) => ({
            sku_id: row.sku_id, provider: row.provider, expected_amount: row.amount,
            amount: edit === "margin" || clear ? null : amount,
          })),
          ...(edit === "margin" ? { margin_pct: amount } : {}),
        },
      }));
    },
    onSuccess: async (value) => {
      setEdit(null);
      setSelected([]);
      const sources = [...new Set(value.items.filter((row) => row.economics_source).map((row) => rateSource(row.economics_source)))];
      toast.success(t.saved, sources.length ? { description: sources.join(" · ") } : undefined);
      await client.invalidateQueries({ queryKey: ["platform", "marketplace-price-floors"] });
    },
  });
  function open(row: Floor | "margin") {
    save.reset();
    const amount = row === "margin" ? query.data?.default_margin_pct : row.amount;
    const [rubles, kopecks = ""] = amount?.split(".") ?? [];
    setValue(rubles === undefined ? "" : `${rubles},${kopecks.padEnd(2, "0")}`);
    setEdit(row);
  }

  if (!options.length) return <EmptyState title={t.empty} reason={t.noProducts} />;
  return (
    <Card title={t.floors} subtitle={t.minimumHint} className="ms2-price-rules">
      {names.size > PAGE && <Input label={t.filter} placeholder={t.filter} value={search}
        onChange={(event) => {
          setSearch(event.target.value);
          setPage(0);
          setSelected([]);
        }} />}
      {query.data?.can_write && <Toolbar>
        <Button disabled={!checked.length} onClick={() => open("margin")}>
          {t.fromMargin}{checked.length > 0 && ` · ${checked.length}`}
        </Button>
      </Toolbar>}
      {skuIds.length > 0 && <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />}
      {!skuIds.length && <EmptyState title={t.empty} reason={t.noProducts} />}
      {rows.length > 0 && <DataTable
        tableId="sales.marketplace-price-floors"
        caption={t.floors}
        data={rows}
        columns={[
          ...(query.data?.can_write ? [{
            id: "select",
            header: t.selected,
            cell: ({ row }: { row: { original: Floor } }) => {
              const id = key(row.original);
              return <Checkbox label={`${t.selected} · ${names.get(row.original.sku_id)} · ${providerName(row.original.provider)}`}
                checked={selected.includes(id)} onChange={(on) => setSelected((old) => on ? [...old, id] : old.filter((item) => item !== id))} />;
            },
          }] : []),
          { id: "name", header: t.product, accessorFn: (row) => names.get(row.sku_id) },
          { id: "provider", header: t.provider, cell: ({ row }) => <MarketplaceTag market={row.original.provider} /> },
          { id: "default", header: t.defaultMinimum, meta: { numeric: true }, cell: ({ row }) => displayMoney(row.original.default_amount) },
          { id: "minimum", header: t.minimum, meta: { numeric: true }, cell: ({ row }) => displayMoney(row.original.effective) },
          { id: "channel", header: t.channelMinimum, cell: ({ row }) => {
            const item = row.original;
            const amount = item.amount == null ? t.noSettings : displayMoney(item.amount);
            return query.data?.can_write
              ? <Button variant="ghost" aria-label={`${t.edit} · ${names.get(item.sku_id)} · ${providerName(item.provider)}`}
                  onClick={() => open(item)}>{amount}</Button>
              : amount;
          }},
        ]}
      />}
      {ids.length > PAGE && <Toolbar>
        <Button disabled={!page} onClick={() => { setPage(page - 1); setSelected([]); }}>{t.previous}</Button>
        <Button disabled={(page + 1) * PAGE >= ids.length} onClick={() => { setPage(page + 1); setSelected([]); }}>{t.next}</Button>
      </Toolbar>}

      {edit && <Dialog open onOpenChange={(open) => { if (!open && !save.isPending) setEdit(null); }}
        title={edit === "margin" ? t.fromMargin : t.edit}
        description={edit === "margin" ? `${t.selected} · ${checked.length}` : `${names.get(edit.sku_id)} · ${providerName(edit.provider)}`}>
        <form className="live-form" onSubmit={(event) => {
          event.preventDefault();
          if (canSave && !save.isPending) save.mutate(false);
        }}>
          <Input label={edit === "margin" ? t.margin : t.set} inputMode="decimal" required value={value}
            onChange={(event) => setValue(event.target.value)} />
          {save.error && <p role="alert">{save.error.message}</p>}
          <Toolbar>
            <Button variant="primary" type="submit"
              disabled={save.isPending || !canSave}>
              {t.apply}
            </Button>
            {edit !== "margin" && edit.amount != null && <Button type="button" disabled={save.isPending}
              onClick={() => save.mutate(true)}>{t.reset}</Button>}
          </Toolbar>
        </form>
      </Dialog>}
    </Card>
  );
}

export function MarketPromos({ provider }: { provider?: Provider | "all" }) {
  const selectedPromo = useScreenParams().get("promo");
  const [identity, setIdentity] = useState(selectedPromo ?? "");
  const calendar = useQuery({
    queryKey: ["platform", "sales", "promos"],
    queryFn: ({ signal }) => result(api.GET("/v3/sales/promos", { signal })),
  });
  const promos = calendar.data?.items.filter((row) => !provider || provider === "all" || provider === row.provider) ?? [];
  const selected = promos.find((row) => row.id === identity) ?? promos[0];
  return (
    <Card title={t.promo} className="ms2-price-rules promo-items">
      <QueryState pending={calendar.isPending} error={calendar.error} retry={() => void calendar.refetch()} />
      {calendar.data && !selected && <EmptyState title={t.empty} reason={t.promoEmpty} />}
      {selected && <>
        <Select label={t.promoSelect} value={selected.id} onChange={setIdentity}
          options={promos.map((row) => ({ value: row.id, label: `${providerName(row.provider)} · ${row.name}` }))} />
        <PromoDetails key={selected.id} selected={selected} />
      </>}
    </Card>
  );
}

function PromoDetails({ selected }: { selected: Promo }) {
  const [offset, setOffset] = useState(0);
  const detail = useQuery({
    queryKey: ["platform", "sales", "promos", selected.id, offset],
    queryFn: ({ signal }) => result(api.GET("/v3/sales/promos", {
      params: { query: { identity: selected.id, offset, limit: PAGE } }, signal,
    })),
  });
  const promo = detail.data?.items[0];
  const financial = detail.data?.financial;
  const fresh = promoFreshness(promo?.joined_at, promo?.candidates_at);
  const explain = (metric: "profit" | "margin_pct", row: PromoSku) => row[metric] == null ? undefined : ({
    source: "promo_margin" as const, metric, period: snapshotPeriod(),
    filters: { identity: selected.id, source_sku: row.source_sku },
  });
  const columns: ColumnDef<PromoSku>[] = [
    { accessorKey: "name", header: t.product, cell: ({ row }) => <>
      {row.original.name}<small className="promo-items-sku">{row.original.external_sku}</small>
    </> },
    { id: "joined", header: t.participation, cell: ({ row }) => row.original.joined ? t.joined : t.notJoined },
  ];
  if (financial) columns.push({
    id: "actionPrice", header: t.actionPrice, meta: { numeric: true },
    cell: ({ row }) => row.original.price_source === "max_action_price" ? <>
      {promoMoney(row.original.seller_price, row.original.currency)}
      <small className="promo-items-reason">{ratesCopy.maximum}</small>
    </> : promoMoney(row.original.action_price, row.original.currency),
  });
  if (promo?.provider === "wb") columns.push({
    id: "planDiscount", header: t.planDiscount, meta: { numeric: true },
    cell: ({ row }) => row.original.plan_discount == null ? t.empty : `${oneDecimal(row.original.plan_discount)}\u00a0%`,
  });
  if (financial && promo?.provider === "ozon") columns.push({
    id: "maxActionPrice", header: t.maxActionPrice, meta: { numeric: true },
    cell: ({ row }) => promoMoney(row.original.max_action_price, row.original.currency),
  });
  if (financial) columns.push(
    { id: "profit", header: t.profit, meta: { numeric: true }, cell: ({ row }) => (
      <ExplainValue request={explain("profit", row.original)} label={t.profit}>{displayMoney(row.original.profit)}</ExplainValue>
    ) },
    { id: "margin", header: t.marginValue, meta: { numeric: true }, cell: ({ row }) => <>
      <ExplainValue request={explain("margin_pct", row.original)} label={t.marginValue} attention={row.original.attention}>
        {row.original.margin_pct == null ? t.empty : `${oneDecimal(row.original.margin_pct)}\u00a0%`}
      </ExplainValue>
      {row.original.economics_source && <small className="promo-items-reason">{rateSource(row.original.economics_source)}</small>}
      {row.original.reason && <small className="promo-items-reason">{row.original.reason}</small>}
    </> },
  );
  return (
    <>
      <p className="promo-items-summary">{t.period} · {date(selected.start)} – {date(selected.end)}</p>
      <QueryState pending={detail.isPending} error={detail.error} retry={() => void detail.refetch()} />
      {fresh && <p className="promo-items-summary">{t.captured} {fresh.stamp}{fresh.partial && <> · {t.capturePending}</>}</p>}
      {promo && financial === false && promo.items.length > 0 && <p className="promo-items-summary">{t.financeRequired}</p>}
      {promo && (promo.items.length
        ? <DataTable<PromoSku> tableId="sales.promo-economics" caption={t.promo} data={promo.items} columns={columns} />
        : <EmptyState title={t.empty} reason={promo.reason ?? t.promoPricesEmpty} />)}
      {promo && (offset > 0 || promo.items_count > PAGE) && <Toolbar>
        {offset > 0 && <Button onClick={() => setOffset(offset - PAGE)}>{t.previousPromoPage}</Button>}
        {offset + PAGE < promo.items_count && <Button onClick={() => setOffset(offset + PAGE)}>{t.nextPromoPage}</Button>}
      </Toolbar>}
    </>
  );
}
