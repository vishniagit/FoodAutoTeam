import { DryRunBanner } from "../../ui/DataWarning";
import { DateValue } from "../../ui/Operations";
import { decisionName, confirmLabel } from "../autopilot/decision-preview";
import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { useExplain } from "../../explain/context";
import { fixedPeriod, type ExplainRequest } from "../../explain/model";
import { useAddressTab } from "../../experience/Navigation";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import DecisionPreview from "../autopilot/DecisionPreview";
import { decisionResult, DecisionError } from "../autopilot/decision-result";
import { useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { snapshotRefresh } from "../../api/resilience";
import type { components } from "../../api/schema";
import { result, type Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, EmptyState, Input,
  MarketplaceTag,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DataTable } from "../../ui/data";
import { date } from "../../lib/format";
import { sales as t } from "./copy";
import Chart from "./Chart";
import { SalesGaps } from "./DataQuality";
import { numeric, providerName, actionPayload, type Filters } from "./model";
import { Value, Missing } from "./shared";
import Competition from "./Competition";
import { EconomicsRates } from "./EconomicsRates";
import { ratesCopy } from "./economics-model";
import { MarketPromos, PriceFloors, priceRules, displayMoney, oneDecimal } from "./PriceRules";
import { Tabs } from "../../ui/ContentTabs";
import { p17 } from "./p17-copy";
type Price = components["schemas"]["PriceItem"];
type Action = components["schemas"]["Action-Output"];
const priceTabs = [
  { value: "own", label: p17.prices, period: true, compare: true, export: true },
  { value: "competition", label: p17.competitors, period: true, compare: true, export: false },
  { value: "promos", label: priceRules.promo, period: false, compare: false, export: false },
  { value: "floors", label: priceRules.floors, period: true, compare: false, export: false },
  { value: "economics", label: ratesCopy.tab, period: false, compare: false, export: false },
] as const;

export function usePriceTab(me: Me) {
  const items = priceTabs.filter(item => item.value !== "economics" || me.permissions.includes("price_economics.read"));
  const [value, select] = useAddressTab(items.map(item => item.value), "own", "priceTab");
  return { items, select, active: items.find(item => item.value === value) ?? priceTabs[0] };
}

export default function Prices({ filters, me, tabs }: { filters: Filters; me: Me; tabs: ReturnType<typeof usePriceTab> }) {
  const explain = useExplain();
  const tab = tabs.active.value;
  const [edit, setEdit] = useState<{
      row: Price;
      kind: "price" | "promo_join";
    } | null>(null),
    [queue, setQueue] = useState(false);
  const query = useQuery({
      ...snapshotRefresh,
      queryKey: ["platform", "sales", "prices", filters],
      queryFn: ({ signal }) =>
        result(
          api.GET("/v3/sales/prices", { params: { query: filters }, signal }),
        ),
      enabled: tab === "own" || tab === "floors",
      staleTime: 60_000,
    }),
    data = query.data;
  const effects = useAttentionFilter(data?.effects ?? [], (row) => !!row.attention);
  const effectRequest = (metric: string, row: (typeof effects.rows)[number]): ExplainRequest | undefined =>
    data?.period ? { source: "sales_analysis", metric, period: data.period,
      filters: { view: "price_effect", provider: row.provider, sku: row.id, day: row.day } } : undefined;
  const request = (metric: string, offer?: string): ExplainRequest | undefined => data?.period && offer ? ({
    source: "sales_summary", metric, period: fixedPeriod(data.period),
    filters: { view: "prices", provider: filters.provider ?? "all", offer },
  }) : undefined;
  const canWrite = me.permissions.includes("mp_actions.write");
  const filtered = useAttentionFilter(data?.items ?? [], (row) => !!row.attention);
  return (
    <ScreenLayout page={`sales:prices:${tab}`} className="stack dashboard-gap">
      <DryRunBanner liveWrites={me.live_writes} />
      <Tabs
        label={t.prices}
        value={tab}
        onChange={(value) => tabs.select(value as typeof tab)}
        items={tabs.items.map(item => ({ ...item }))}
      />
      {tab === "economics" ? (
        <EconomicsRates key={filters.provider} provider={filters.provider} />
      ) : tab === "competition" ? (
        <Competition filters={filters} />
      ) : tab === "promos" ? (
        <ScreenBlock id="promo-calendar" title={blockTitle(priceRules.promo, layoutCopy.details)}>
          <MarketPromos provider={filters.provider} />
        </ScreenBlock>
      ) : tab === "floors" ? (
        <ScreenBlock id="price-floors" title={blockTitle(priceRules.floors, layoutCopy.details)}>
          <QueryState query={query} />
          {data && <PriceFloors options={data.items.flatMap(({ id, name, provider }) =>
            provider === "wb" || provider === "ozon" || provider === "ym" ? [{ id, name, provider }] : [],
          )} />}
        </ScreenBlock>
      ) : (
        <>
          <Button onClick={() => setQueue((v) => !v)} aria-pressed={queue}>
            {t.queue}
          </Button>
          {queue && <Queue filters={filters} canWrite={canWrite} />}
          <QueryState query={query} />
          {data && (
            <>
              <p className="p5-note">{data.computed_at && <>{t.pricesCalculated} <DateValue value={data.computed_at} time zone="Europe/Moscow" />. </>}{t.pricePeriod}</p>
              <ScreenBlock
                id="details"
                title={blockTitle(t.prices, layoutCopy.details)}
              >
                <Card title={t.prices}>
                {data.items.some(row => numeric(row.buyer_price) === null) && <SalesGaps details={t.priceGaps} />}
                <Chart
                  id="sales.prices"
                  label={t.buyerChart}
                  type="bar"
                  valueLabels="all"
                  labels={data.items.map(
                    (r) => `${r.name} · ${providerName(r.provider)}`,
                  )}
                  pointIds={data.items.map((r) => r.offer_id)}
                  pointAttention={(point) => data.items.find((row) => row.offer_id === point.pointId)?.attention}
                  onPointClick={(point) => {
                    const payload = request("buyer_price", point.pointId);
                    if (payload) explain?.(payload);
                  }}
                  values={data.items.map((r) => numeric(r.buyer_price))}
                  unit={t.rubles}
                  aggregation="none"
                  basis={t.buyerChartSource}
                />
                <AttentionFilter {...filtered.controls} />
                {data.items.length ? (
                  <DataTable
                      defaultVisible={(ids) => ids.slice(0, 6)} tableId="sales.prices.1"
                    data={filtered.rows}
                    caption={t.prices}
                    columns={[
                      { accessorKey: "name", header: t.product },
                      {
                        accessorKey: "provider",
                        header: t.provider,
                        cell: ({ row }) => (
                            <MarketplaceTag market={row.original.provider} />
                          ),
                        },
                      {
                        id: "price",
                        header: t.price,
                        accessorFn: (r) => numeric(r.price),
                        cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.price) === null ? undefined : request("price", row.original.offer_id)} attention={row.original.attention}><Value value={row.original.price} currency /></ExplainValue>
                        ),
                      },
                      {
                        id: "buyer",
                        meta: { numeric: true },
                          header: t.buyer,
                        accessorFn: (r) => numeric(r.buyer_price),
                        cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.buyer_price) === null ? undefined : request("buyer_price", row.original.offer_id)}><Value value={row.original.buyer_price} currency /></ExplainValue>
                        ),
                      },
                      {
                        id: "index",
                        meta: { numeric: true },
                          header: t.index,
                        accessorFn: (r) => numeric(r.index),
                        cell: ({ row }) => (
                            <ExplainValue request={numeric(row.original.index) === null ? undefined : request("index", row.original.offer_id)}><Value value={row.original.index} /></ExplainValue>
                          ),
                        },
                      {
                        id: "promotion",
                        header: t.promotion,
                        cell: ({ row }) =>
                          row.original.promotion || (
                            <Missing reason={data.promotion_reason} />
                          ),
                      },
                      {
                        id: "actions",
                        header: t.preview,
                        cell: ({ row }) => (
                          <div className="p5-action-buttons">
                            <Button
                              disabled={
                                !canWrite || !row.original.action_context
                              }
                              onClick={() =>
                                setEdit({ row: row.original, kind: "price" })
                              }
                            >
                              {t.priceChange}
                            </Button>
                            <Button
                              disabled={
                                !canWrite || !row.original.action_context
                              }
                              onClick={() =>
                                setEdit({
                                  row: row.original,
                                  kind: "promo_join",
                                })
                              }
                            >
                              {t.promoJoin}
                            </Button>
                          </div>
                        ),
                      },
                    ]}
                  />
                ) : (
                  <EmptyState
                    title={t.noData}
                    reason={data.reason || t.noContext}
                  />
                )}
              </Card>
              </ScreenBlock>
              <ScreenBlock
                id="details-1"
                title={blockTitle(t.promotion, layoutCopy.details)}
              >
                <Card title={t.promotion}>
                  <Button onClick={() => tabs.select("promos")}>{priceRules.promoSelect}</Button>
                </Card>
              </ScreenBlock>
              <ScreenBlock
                id="details-2"
                title={blockTitle(t.priceEffect, layoutCopy.details)}
              >
                <Card title={t.priceEffect}>
                <AttentionFilter {...effects.controls} />
                {data.effects.length ? (
                  <DataTable
                      defaultVisible={(ids) => ids.slice(0, 6)} tableId="sales.prices.2"
                    caption={t.priceEffect}
                    data={effects.rows}
                    columns={[
                      { accessorKey: "name", header: t.product },
                      {
                        accessorKey: "provider",
                        header: t.provider,
                        cell: ({ row }) => (
                            <MarketplaceTag market={row.original.provider} />
                          ),
                        },
                      {
                        accessorKey: "day",
                        header: t.date,
                        cell: ({ row }) => date(row.original.day),
                      },
                      {
                        id: "before",
                        meta: { numeric: true },
                        header: t.before,
                        cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.before) === null ? undefined : effectRequest("before", row.original)}><Value value={row.original.before} currency /></ExplainValue>
                        ),
                      },
                      {
                        id: "after",
                        meta: { numeric: true },
                        header: t.observedAfter,
                        cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.after) === null ? undefined : effectRequest("after", row.original)}><Value value={row.original.after} currency /></ExplainValue>
                        ),
                      },
                      {
                        id: "units_change",
                        meta: { numeric: true },
                        header: t.deltaUnits,
                        cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.units_change) === null ? undefined : effectRequest("units_change", row.original)} attention={row.original.attention}><Value value={row.original.units_change} percent /></ExplainValue>
                        ),
                      },
                      {
                        id: "revenue_change",
                        meta: { numeric: true },
                        header: t.deltaRevenue,
                        cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.revenue_change) === null ? undefined : effectRequest("revenue_change", row.original)}><Value value={row.original.revenue_change} percent /></ExplainValue>
                        ),
                      },
                      { accessorKey: "conclusion", header: t.conclusion },
                    ]}
                  />
                ) : (
                  <EmptyState
                    title={t.noData}
                    reason={data.effect_reason || t.noRows}
                  />
                )}
              </Card>
              </ScreenBlock>
            </>
          )}
          {edit && (
            <Draft
              edit={edit}
              close={() => setEdit(null)}
              done={() => {
                setEdit(null);
                setQueue(true);
              }}
            />
          )}
        </>
      )}
    </ScreenLayout>
  );
}
export function Draft({
  edit,
  close,
  done,
}: {
  edit: { row: Price; kind: "price" | "promo_join" };
  close: () => void;
  done: () => void;
}) {
  const client = useQueryClient(),
    { row, kind } = edit,
    context = (row.action_context || {}) as Record<string, unknown>,
    before = context.before as Record<string, unknown> | undefined;
  const [price, setPrice] = useState(String(before?.price ?? "")),
    [discount, setDiscount] = useState(String(before?.discount ?? "0")),
    [promoId, setPromoId] = useState(""),
    [actionPrice, setActionPrice] = useState(""),
    [business, setBusiness] = useState("");
  const payload = actionPayload(
    context,
    kind,
    price,
    discount,
    promoId,
    actionPrice,
    business,
  );
  const [created, setCreated] = useState<Action>();
  const mutation = useMutation({
    mutationFn: () =>
      decisionResult(
        api.POST("/v3/actions", {
          body: {
            provider: row.provider as "wb" | "ozon" | "ym",
            kind,
            subject: row.name,
            payload: {
              ...payload,
              sku_id: row.id,
              price_before: kind === "promo_join" ? before : undefined,
              before: kind === "promo_join" ? { joined: false } : before,
            },
          },
        }),
      ),
    onSuccess: async (data) => {
      await client.invalidateQueries({
        queryKey: ["platform", "sales", "actions"],
      });
      toast.success(t.created);
      setCreated(data.items[0]);
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !mutation.isPending) close();
      }}
      title={kind === "price" ? t.priceChange : t.promoJoin}
      description={`${row.name} · ${providerName(row.provider)}. ${t.draftDescription}`}
    >
      <form
        className="stack"
        onChangeCapture={() => setCreated(undefined)}
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Input
          label={row.provider === "wb" ? t.wbPrice : t.newPrice}
          type="number"
          required
          min={row.provider === "wb" ? "1" : "0.01"}
          max="1000000000"
          step={row.provider === "wb" ? "1" : "0.01"}
          value={price}
          onChange={(e) => setPrice(e.target.value)}
        />
        {row.provider === "wb" && kind === "price" && (
          <Input
            label={t.discount}
            type="number"
            min="0"
            max="99"
            step="1"
            required
            value={discount}
            onChange={(e) => setDiscount(e.target.value)}
          />
        )}
        {row.provider === "ym" && (
          <Input
            label={t.businessId}
            inputMode="numeric"
            pattern="[0-9]+"
            required
            value={business}
            onChange={(e) => setBusiness(e.target.value)}
          />
        )}
        {kind === "promo_join" && (
          <>
            <Input
              label={t.promoId}
              required
              value={promoId}
              onChange={(e) => setPromoId(e.target.value)}
            />
            <Input
              label={t.actionPrice}
              type="number"
              required
              min="0.01"
              step="0.01"
              value={actionPrice}
              onChange={(e) => setActionPrice(e.target.value)}
            />
            <p className="p5-note">{t.promoBefore}</p>
          </>
        )}
        <Preview
          before={kind === "price" ? before : undefined}
          after={
            kind === "price"
              ? { price, ...(row.provider === "wb" ? { discount } : {}) }
              : { joined: true, promo_id: promoId, action_price: actionPrice }
          }
        />
        {created && (
          <>
            <DecisionPreview preview={created.preview} subject={row.name} />
            {Array.isArray(created.preview.validation_errors) &&
              created.preview.validation_errors.length > 0 && (
                <p role="alert">
                  {created.preview.validation_errors.map(String).join(" · ")}
                </p>
              )}
            <Button type="button" onClick={done}>
              {t.queue}
            </Button>
          </>
        )}
        {mutation.isError && (
          <p role="alert">
            {mutation.error instanceof DecisionError
              ? mutation.error.message
              : t.failed}
          </p>
        )}
        <Button
          type="submit"
          variant="primary"
          disabled={mutation.isPending || !!created}
        >
          {t.draft}
        </Button>
      </form>
    </Dialog>
  );
}
function Preview({ before, after }: { before: unknown; after: unknown }) {
  function values(value: unknown) {
    if (!value || typeof value !== "object" || !Object.keys(value).length)
      return <Missing reason={t.noPromoContext} />;
    return (
      <dl>
        {Object.entries(value).map(([key, entry]) => (
          <div key={key}>
            <dt>
              {t.previewFields[key as keyof typeof t.previewFields] ?? key}
            </dt>
            <dd>
              {entry == null ? (
                <Missing reason={t.actionUnavailable} />
              ) : typeof entry === "boolean" ? (
                entry ? (
                  t.yes
                ) : (
                  t.no
                )
              ) : (
                ["price", "action_price"].includes(key) && String(entry) !== "" ? displayMoney(String(entry))
                  : key === "discount" && String(entry) !== "" ? `${oneDecimal(String(entry))}\u00a0%`
                  : entry === "" ? "—" : String(entry)
              )}
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  return (
    <div className="p5-preview">
      <div>
        <h3>{t.before}</h3>
        {values(before)}
      </div>
      <div>
        <h3>{t.after}</h3>
        {values(after)}
      </div>
    </div>
  );
}

function Queue({ filters, canWrite }: { filters: Filters; canWrite: boolean }) {
  const client = useQueryClient();
  const query = useInfiniteQuery({
    queryKey: ["platform", "sales", "actions", filters.provider],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ signal, pageParam }) =>
      result(
        api.GET("/v3/actions", {
          params: {
            query: {
              ...(filters.provider !== "all"
                ? { provider: filters.provider }
                : {}),
              limit: 100,
              cursor: pageParam,
            },
          },
          signal,
        }),
      ),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    refetchInterval: 3000,
  });
  const mutation = useMutation({
    mutationFn: ({ row, cancel }: { row: Action; cancel: boolean }) =>
      result(
        cancel
          ? api.POST("/v3/actions/{identity}/cancel", {
              params: { path: { identity: row.id } },
              body: { version: row.version },
            })
          : api.POST("/v3/actions/{identity}/confirm", {
              params: { path: { identity: row.id } },
              body: { version: row.version },
            }),
      ),
    onSettled: () =>
      client.invalidateQueries({ queryKey: ["platform", "sales", "actions"] }),
  });
  const rows =
    query.data?.pages
      .flatMap((page) => page.items)
      .filter((r) => ["price", "promo_join"].includes(r.kind)) ?? [];
  return (
    <Card title={t.queue} aside={<a href="/autopilot?tab=queue">{t.queueAutopilot}</a>}>
      <QueryState query={query} />
      {mutation.isError && <p role="alert">{t.failed}</p>}
      {rows.map((row) => {
        const errors =
          (row.preview.validation_errors as string[] | undefined) ?? [];
        return (
          <article
            className="p5-queue-row"
            data-action-id={row.id}
            key={row.id}
          >
            <div className="row-between">
              <strong>
                {decisionName(row.preview, row.subject)} · {providerName(row.provider)}
              </strong>
              <Badge tone={row.status === "dry_run_ok" ? "info" : "neutral"}>
                {t.statuses[row.status]}
              </Badge>
            </div>
            <Preview before={row.preview.before} after={row.preview.after} />
            {errors.length > 0 && (
              <p className="p5-note">
                {t.validation}: {errors.join("; ")}
              </p>
            )}
            {row.error && <p role="alert">{row.error}</p>}
            <div className="p5-action-buttons">
              {row.status === "draft" && canWrite && (
                <Button
                  disabled={mutation.isPending || errors.length > 0}
                  onClick={() => mutation.mutate({ row, cancel: false })}
                >
                  {confirmLabel([row])}
                </Button>
              )}
              {row.can_cancel === true && (
                <Button
                  disabled={mutation.isPending}
                  onClick={() => mutation.mutate({ row, cancel: true })}
                >
                  {t.cancel}
                </Button>
              )}
            </div>
          </article>
        );
      })}
      {query.data && !rows.length && <p className="muted">{t.noActions}</p>}
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {t.more}
        </Button>
      )}
    </Card>
  );
}
