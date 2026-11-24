import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { QueryState } from "../../shell/Screens";
import { Button, Card, EmptyState } from "../../ui/primitives";
import { Data, response as result } from "../tables/shared";
import { money } from "./p17-model";
import { record, text } from "../finance/model";
import { ExportButton } from "../reports/ExportPrint";
import { providerName, type Filters } from "./model";
import { p17 as t } from "./p17-copy";
import { DataTable } from "../../ui/data";
export default function Competition({ filters }: { filters: Filters }) {
  const [watch, setWatch] = useState(""),
    [selected, setSelected] = useState("");
  const query = useQuery({
    queryKey: ["platform", "sales", "competition", filters.provider],
    queryFn: () =>
      result(
        api.GET("/v3/sales/competition", {
          params: { query: { provider: filters.provider } },
        }),
      ),
    staleTime: 60_000,
  });
  const history = useQuery({
    queryKey: ["platform", "sales", "competition-history", watch],
    queryFn: () =>
      result(
        api.GET("/v3/sales/competition/{identity}/history", {
          params: { path: { identity: watch } },
        }),
      ),
    enabled: !!watch,
  });
  return (
    <ScreenLayout page="sales:prices:competition" className="stack">
      <p className="muted">{t.snapshot}</p>
      <ExportButton
        run={() =>
          result(
            api.POST("/v3/sales/export", {
              body: {
                ...filters,
                q: "",
                sort: "source",
                breakdown: "sku",
                tab: "competition",
              },
            }),
          )
        }
      />
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {!query.data?.items.length && !query.isPending && (
        <EmptyState reason={t.noRows} />
      )}
      {query.data && (
        <div className="p17-grid p17-competition-grid">
          <ScreenBlock
            id="registry"
            title={blockTitle(t.competitors, layoutCopy.registry)}
          >
            <DataTable
              defaultVisible={(ids) => ids.slice(0, 6)} tableId="sales.competition.1"
            caption={t.competitors}
            data={query.data.items}
            virtual
            onOpen={(r) => setSelected(r.offer_id)}
            columns={[
              { accessorKey: "name", header: t.name },
              {
                accessorKey: "provider",
                header: t.sku,
                meta: { kind: "text" },
                cell: ({ row: { original: r } }) =>
                  `${providerName(r.provider)} · ${r.external_sku}`,
              },
              {
                id: "price",
                header: t.currentPrice,
                cell: ({ row }) => money(row.original.current_price),
              },
              {
                id: "benchmark",
                meta: { numeric: true },
                header: t.benchmarkShort,
                cell: ({ row }) => money(row.original.benchmark.price),
              },
              {
                id: "status",
                header: t.status,
                cell: ({ row }) => (row.original.fresh ? t.fresh : t.stale),
              },
              {
                id: "detail",
                header: t.detail,
                meta: { actions: true },
                cell: ({ row }) => (
                  <Button className="button-wrap" onClick={() => setSelected(row.original.offer_id)}>
                    {t.detail} · {row.original.watches.length}
                  </Button>
                ),
              },
            ]}
          />
          </ScreenBlock>
        </div>
      )}
      {query.data?.items
        .filter((r) => r.offer_id === selected)
        .map((row) => (
          <ScreenBlock
            id={`details-${String(row.offer_id).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
            key={row.offer_id}
            title={blockTitle(
              `${row.name} · ${providerName(row.provider)}`,
              layoutCopy.details,
            )}
          >
            <Card
            key={row.offer_id}
            title={`${row.name} · ${providerName(row.provider)}`}
          >
            <p>
              {t.prices}: {money(row.current_price)} · {t.benchmark}:{" "}
              {money(text(row.benchmark.price))}
            </p>
            {!row.fresh && <p className="muted">{t.stale}</p>}
            {row.signals.map((s, i) => (
              <p key={i}>{text(s.title)}</p>
            ))}
            {row.watches.length ? (
              <Data tableId="sales.competition.watches"
                caption={t.competitors}
                headings={[
                  t.rival,
                  t.region,
                  t.equivalent,
                  t.gap,
                  t.status,
                  t.history,
                ]}
              >
                {row.watches.map((w, i) => (
                  <tr key={text(w.id, String(i))}>
                    <th scope="row">{text(w.seller)}</th>
                    <td>{text(w.region)}</td>
                    <td>{money(text(w.equivalent_price))}</td>
                    <td>{text(w.gap_percent)}</td>
                    <td>{w.comparable ? t.comparable : t.stale}</td>
                    <td>
                      <Button onClick={() => setWatch(text(w.id))}>
                        {t.history}
                      </Button>
                    </td>
                  </tr>
                ))}
              </Data>
            ) : (
              <EmptyState reason={t.noRows} />
            )}
          </Card>
          </ScreenBlock>
        ))}
      {watch && (
        <ScreenBlock
          id="details-1"
          title={blockTitle(t.history, layoutCopy.details)}
        >
          <Card title={t.history}>
          <Button onClick={() => setWatch("")}>{t.close}</Button>
          <QueryState
            pending={history.isPending}
            error={history.error}
            retry={() => void history.refetch()}
          />
          {Array.isArray(record(history.data).items) && (
            <Data tableId="sales.competition.history"
              caption={t.history}
              headings={[t.updated, t.equivalent, t.note]}
            >
              {(record(history.data).items as unknown[]).map((item, i) => {
                const r = record(item);
                return (
                  <tr key={i}>
                    <td>
                      {new Date(text(r.observed_at)).toLocaleString("ru-RU")}
                    </td>
                    <td>{money(text(r.price))}</td>
                    <td>{text(r.note)}</td>
                  </tr>
                );
              })}
            </Data>
          )}
        </Card>
        </ScreenBlock>
      )}
    </ScreenLayout>
  );
}
