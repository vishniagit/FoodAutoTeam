import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { attentionOf, type ExplainRequest } from "../../explain/model";
import { snapshotPeriod } from "../../explain/screen";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import OnecMatching from "./OnecMatching";
import { ff } from "./fulfillment-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import { Badge, Button, Card, EmptyState } from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { DateValue, State, Table, Value, numeric, record, rows, text, type Row } from "../../ui/Operations";
import { filterRows } from "./model";
import { warehouseQuery } from "./queries";
import WarehouseImport, { MatchingTask } from "./WarehouseImport";
import { DataWarning } from "../../ui/DataWarning";
import { terms } from "../../i18n/terms";
import { supplyUx as ux } from "./ux-copy";
import { StockReceipt } from "../settings/OnecStatus";
import { p27 } from "../../i18n/p27";

export function Warehouse({
  search,
  select,
  me,
  embedded = false,
}: {
  search: string;
  me: Me;
  select: (item: SearchItem) => void;
  embedded?: boolean;
}) {
  const query = useQuery(warehouseQuery);
  const data = record(query.data?.data),
    warehouses = rows(data.warehouses),
    products = filterRows(rows(data.products).map((row) => ({
      ...row, name: [text(row.name_1c, ""), text(record(row.sku).name, "")].join(" "),
    })), search);
  const marked = useAttentionFilter(products, (row) => !!attentionOf(record(row).attention));
  const stockRequest = (row?: Row, store?: string): ExplainRequest => ({
    source: "supply", metric: "stock", period: snapshotPeriod(record(data.snapshot).as_of),
    filters: { view: "warehouse", ...(row && record(row.sku).id ? { sku: text(record(row.sku).id) } : {}),
      ...(store ? { warehouse: store } : {}) },
  });
  const [matchCode, setMatchCode] = useState<string>();
  const matchingPanel = useRef<HTMLDivElement>(null);
  const canReview = me.permissions.includes("procurement.write");
  const columns: ColumnDef<Row>[] = [
    {
      id: "name",
      header: t.name,
      cell: ({ row: { original: r } }) =>
        record(r.sku).id ? (
          <button
            className="p12-product"
            onClick={() =>
              select({
                kind: "product",
                id: text(record(r.sku).id),
                title: text(record(r.sku).name),
              })
            }
          >
            {text(record(r.sku).name)}
            <small>{text(r.code)}</small>
            {numeric(record(r.sku).stock) !== null && (
              <small>{terms.fulfillmentStock.label} <Value value={record(r.sku).stock} /></small>
            )}
          </button>
        ) : (
          <span>
            {text(r.name_1c, "") || text(r.code)}
            <small>
              {text(r.code)} · {t.unlinked}
            </small>
          </span>
        ),
    },
    {
      id: "match",
      header: p27.linked,
      cell: ({ row: { original: r } }) => {
        if (record(r.sku).id) return <Badge tone="success">{p27.linked}</Badge>;
        if (embedded) return <Badge tone="warning">{t.unlinked}</Badge>;
        if (canReview) {
          return r.has_decision ? (
            <a className="p27-link" href="/supply?tab=fulfillment">{p27.matchArticle}</a>
          ) : (
            <Button onClick={() => {
              setMatchCode(text(r.code));
              matchingPanel.current?.scrollIntoView({ block: "start" });
              matchingPanel.current?.focus({ preventScroll: true });
            }}>
              {p27.matchArticle}
            </Button>
          );
        }
        return me.permissions.includes("tasks.write")
          ? <MatchingTask code={text(r.code)} />
          : <Badge tone="warning">{t.unlinked}</Badge>;
      },
    },
    {
      id: "total",
      accessorFn: (r) => numeric(r.total),
      header: t.total,
      cell: ({ row: { original: r } }) => (
        <ExplainValue request={record(r.sku).id ? stockRequest(r) : undefined} attention={attentionOf(r.attention)} label={t.total}>
          <Value value={r.total} />
        </ExplainValue>
      ),
    },
    {
      id: "warehouses",
      header: t.warehouses,
      cell: ({ row: { original: r } }) =>
        Object.entries(record(r.warehouses)).map(([name, value]) => (
          <div key={name}>
            {name} · <Value value={value} />
          </div>
        )),
    },
  ];
  const productTable = query.data && <><AttentionFilter {...marked.controls} />{marked.rows.length ? (
    <DataTable
      defaultVisible={(ids) => ids.slice(0, 6)}
      tableId="supply.warehouse"
      caption={p27.byProduct}
      data={marked.rows}
      columns={columns}
      virtual={products.length > 40}
    />
  ) : (
    <EmptyState
      title={t.empty}
      reason={search ? t.noMatches : (query.data.reason ?? t.emptyReason)}
    />
  )}</>;
  if (embedded) {
    return (
      <Card title={p27.title} footer={<a className="p27-link" href="/supply?tab=warehouse">{p27.openWarehouse}</a>}>
        <State query={query} />
        {data.snapshot != null && <div className="p27-body"><StockReceipt value={data.freshness} /></div>}
        {productTable}
      </Card>
    );
  }
  return (
    <ScreenLayout page="supply:warehouse">
      <ScreenBlock id="details" title={blockTitle(t.warehouse, layoutCopy.details)}>
        <Card title={p27.byWarehouse}>
          <State query={query} />
          {query.data && (
            <div className="p27-body">
              {warehouses.length ? (
                <>
                  <p>
                    {ux.receivedWarehouse} <DateValue value={record(data.freshness).loaded_at} time zone="Europe/Moscow" /> МСК
                    {" · "}<Value value={record(data.snapshot).total} /> {ux.units}
                    {" · "}{ux.stockDate} <DateValue value={record(data.freshness).as_of} />.
                    {data.automatic_status === "unconfigured" && <> {ux.noAutomaticWarehouse}
                      {record(data.freshness).stock_fresh !== false && <> {canReview
                        ? <a href="#warehouse-upload">{ux.uploadWarehouse}</a> : ux.requestWarehouse}</>}
                    </>}
                  </p>
                  {record(data.freshness).stock_fresh === false && <DataWarning
                    title={ux.needsRefresh} impact={ux.refreshImpact}
                    action={canReview ? <a href="#warehouse-upload">{ux.uploadWarehouse}</a> : ux.requestWarehouse} />}
                  <Table label={p27.byWarehouse} headings={[p27.warehouseName, p27.positions, p27.units]}>
                    {warehouses.map((row) => (
                      <tr key={text(row.name)}>
                        <th scope="row">{text(row.name)}</th>
                        <td><Value value={row.articles} /></td>
                        <td><ExplainValue request={stockRequest(undefined, text(row.name))} label={p27.units}><Value value={row.total} /></ExplainValue></td>
                      </tr>
                    ))}
                  </Table>
                </>
              ) : <DataWarning title={p27.noWarehouseData} impact={p27.noWarehouseImpact}
                action={canReview ? <a href="#warehouse-upload">{ux.uploadWarehouse}</a> : ux.requestWarehouse} />}
            </div>
          )}
        </Card>
        <Card
          title={p27.byProduct}
          footer={me.permissions.includes("procurement.read")
            && <a className="p27-link" href="/supply?tab=fulfillment">{ff.open}</a>}
        >
          {productTable}
        </Card>
      </ScreenBlock>
      <div id="warehouse-upload">
        <WarehouseImport me={me} data={data} />
      </div>
      {me.permissions.includes("procurement.read") && (
        <div ref={matchingPanel} id="warehouse-article-matching" tabIndex={-1}>
          <OnecMatching me={me} warehouse={data} focusCode={matchCode} onClearFocus={() => setMatchCode(undefined)} />
        </div>
      )}
    </ScreenLayout>
  );
}
