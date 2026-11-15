import { useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result, type Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, EmptyState, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DataTable } from "../../ui/data";
import { date } from "../../lib/format";
import { sales as t } from "./copy";
import Chart from "./Chart";
import { numeric, providerName, actionPayload, type Filters } from "./model";
import { Value, Missing } from "./shared";
import Competition from "./Competition";
import { Tabs } from "../../ui/overlays";
import { p17 } from "./p17-copy";
type Price = components["schemas"]["PriceItem"];
type Action = components["schemas"]["Action-Output"];
export default function Prices({ filters, me }: { filters: Filters; me: Me }) {
  const [tab, setTab] = useState("own");
  const [edit, setEdit] = useState<{
      row: Price;
      kind: "price" | "promo_join";
    } | null>(null),
    [queue, setQueue] = useState(false);
  const query = useQuery({
      queryKey: ["platform", "sales", "prices", filters],
      queryFn: ({ signal }) =>
        result(
          api.GET("/v3/sales/prices", { params: { query: filters }, signal }),
        ),
      staleTime: 60_000,
    }),
    data = query.data;
  const canWrite = me.permissions.includes("mp_actions.write");
  return (
    <div className="stack dashboard-gap">
      <Tabs
        label={t.prices}
        value={tab}
        onChange={setTab}
        items={[
          { value: "own", label: p17.prices },
          { value: "competition", label: p17.competitors },
        ]}
      />
      {tab === "competition" ? (
        <Competition filters={filters} />
      ) : (
        <>
          <Button onClick={() => setQueue((v) => !v)} aria-pressed={queue}>
            {t.queue}
          </Button>
          {queue && <Queue filters={filters} canWrite={canWrite} />}
          <QueryState
            pending={query.isPending}
            error={query.error}
            retry={() => void query.refetch()}
          />
          {data && (
            <>
              <p className="p5-note">{data.snapshot_reason}</p>
              <Card title={t.prices}>
                {data.items.length ? (
                  <DataTable
                    data={data.items}
                    caption={t.prices}
                    columns={[
                      { accessorKey: "name", header: t.product },
                      {
                        accessorKey: "provider",
                        header: t.provider,
                        cell: ({ row }) => providerName(row.original.provider),
                      },
                      {
                        id: "price",
                        header: t.price,
                        accessorFn: (r) => numeric(r.price),
                        cell: ({ row }) => (
                          <Value value={row.original.price} currency />
                        ),
                      },
                      {
                        id: "buyer",
                        header: t.buyer,
                        accessorFn: (r) => numeric(r.buyer_price),
                        cell: ({ row }) => (
                          <Value value={row.original.buyer_price} currency />
                        ),
                      },
                      {
                        id: "index",
                        header: t.index,
                        accessorFn: (r) => numeric(r.index),
                        cell: ({ row }) => <Value value={row.original.index} />,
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
              <Card title={t.promotion}>
                <p className="muted">{data.promotion_reason}</p>
              </Card>
              <Card title={t.priceEffect}>
                {data.effects.length ? (
                  <DataTable
                    caption={t.priceEffect}
                    data={data.effects}
                    columns={[
                      { accessorKey: "name", header: t.product },
                      {
                        accessorKey: "provider",
                        header: t.provider,
                        cell: ({ row }) => providerName(row.original.provider),
                      },
                      {
                        accessorKey: "day",
                        header: t.date,
                        cell: ({ row }) => date(row.original.day),
                      },
                      {
                        id: "before",
                        header: t.before,
                        cell: ({ row }) => (
                          <Value value={row.original.before} currency />
                        ),
                      },
                      {
                        id: "after",
                        header: t.observedAfter,
                        cell: ({ row }) => (
                          <Value value={row.original.after} currency />
                        ),
                      },
                      {
                        id: "units_change",
                        header: t.deltaUnits,
                        cell: ({ row }) => (
                          <Value value={row.original.units_change} percent />
                        ),
                      },
                      {
                        id: "revenue_change",
                        header: t.deltaRevenue,
                        cell: ({ row }) => (
                          <Value value={row.original.revenue_change} percent />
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
          <p className="p5-note">{data.snapshot_reason}</p>
          <Card title={t.prices}>
            <Chart
              id="sales.prices"
              label={t.prices}
              type="bar"
              labels={data.items.map(
                (r) => `${r.name} · ${providerName(r.provider)}`,
              )}
              values={data.items.map((r) => numeric(r.price))}
              unit={t.rubles}
              aggregation="none"
              basis={data.snapshot_reason ?? undefined}
            {data.items.length ? (
              <DataTable
                data={data.items}
                caption={t.prices}
                columns={[
                  { accessorKey: "name", header: t.product },
                  {
                    accessorKey: "provider",
                    header: t.provider,
                    cell: ({ row }) => providerName(row.original.provider),
                  },
                  {
                    id: "price",
                    header: t.price,
                    accessorFn: (r) => numeric(r.price),
                    cell: ({ row }) => (
                      <Value value={row.original.price} currency />
                    ),
                  },
                  {
                    id: "buyer",
                    header: t.buyer,
                    accessorFn: (r) => numeric(r.buyer_price),
                    cell: ({ row }) => (
                      <Value value={row.original.buyer_price} currency />
                    ),
                  },
                  {
                    id: "index",
                    header: t.index,
                    accessorFn: (r) => numeric(r.index),
                    cell: ({ row }) => <Value value={row.original.index} />,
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
                          disabled={!canWrite || !row.original.action_context}
                          onClick={() =>
                            setEdit({ row: row.original, kind: "price" })
                          }
                        >
                          {t.priceChange}
                        </Button>
                        <Button
                          disabled={!canWrite || !row.original.action_context}
                          onClick={() =>
                            setEdit({ row: row.original, kind: "promo_join" })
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
          <Card title={t.promotion}>
            <p className="muted">{data.promotion_reason}</p>
          </Card>
          <Card title={t.priceEffect}>
            {data.effects.length ? (
              <DataTable
                caption={t.priceEffect}
                data={data.effects}
                columns={[
                  { accessorKey: "name", header: t.product },
                  {
                    accessorKey: "provider",
                    header: t.provider,
                    cell: ({ row }) => providerName(row.original.provider),
                  },
                  {
                    accessorKey: "day",
                    header: t.date,
                    cell: ({ row }) => date(row.original.day),
                  },
                  {
                    id: "before",
                    header: t.before,
                    cell: ({ row }) => (
                      <Value value={row.original.before} currency />
                    ),
                  },
                  {
                    id: "after",
                    header: t.observedAfter,
                    cell: ({ row }) => (
                      <Value value={row.original.after} currency />
                    ),
                  },
                  {
                    id: "units_change",
                    header: t.deltaUnits,
                    cell: ({ row }) => (
                      <Value value={row.original.units_change} percent />
                    ),
                  },
                  {
                    id: "revenue_change",
                    header: t.deltaRevenue,
                    cell: ({ row }) => (
                      <Value value={row.original.revenue_change} percent />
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
        </>
      )}
    </div>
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
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/actions", {
          body: {
            provider: row.provider as "wb" | "ozon" | "ym",
            kind,
            subject: row.name,
            payload,
          },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: ["platform", "sales", "actions"],
      });
      toast.success(t.created);
      done();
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
        {mutation.isError && <p role="alert">{t.failed}</p>}
        <Button type="submit" variant="primary" disabled={mutation.isPending}>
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
                String(entry)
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
    <Card title={t.queue}>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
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
                {row.subject} · {providerName(row.provider)}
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
                  {t.confirm}
                </Button>
              )}
              {["draft", "confirmed"].includes(row.status) && canWrite && (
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
