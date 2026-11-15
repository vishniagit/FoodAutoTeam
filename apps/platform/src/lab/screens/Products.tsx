import { copy2 } from "../../i18n/iteration2";
import { copy3 } from "../../i18n/iteration3";
import { useMemo, useState } from "react";
import { LayoutGrid, List, ArrowUpRight } from "lucide-react";
import { data, type Product, markets } from "../content";
import { useLab } from "../context";
import { c } from "../../i18n/real";
import {
  Badge,
  Button,
  Checkbox,
  Delta,
  Input,
  Money,
  ProductThumb,
  Select,
  Toolbar,
  FilterChip,
} from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import {
  ChannelShares,
  integer,
  ProductTiles,
  ProductTrend,
} from "../insights";
import type { ColumnDef } from "@tanstack/react-table";
export default function Products() {
  const { inspect, openProduct } = useLab();
  const [query, setQuery] = useState(""),
    [market, setMarket] = useState("all"),
    [view, setView] = useState("table"),
    [attention, setAttention] = useState(false),
    [selected, setSelected] = useState<string[]>([]);
  const rows = useMemo(
    () =>
      data.products.filter(
        (p) =>
          (p.name + " " + p.code).toLowerCase().includes(query.toLowerCase()) &&
          (market === "all" || (p.marketplaces as string[]).includes(market)) &&
          (!attention || p.tone !== "success"),
      ),
    [query, market, attention],
  );
  const columns = useMemo<ColumnDef<Product>[]>(
    () => [
      {
        id: "select",
        header: "",
        cell: ({ row }) => (
          <Checkbox
            label={copy2.f9(row.original.name)}
            checked={selected.includes(row.original.id)}
            onChange={(checked) =>
              setSelected((old) =>
                checked
                  ? [...old, row.original.id]
                  : old.filter((id) => id !== row.original.id),
              )
            }
          />
        ),
      },
      {
        accessorKey: "name",
        header: c.products,
        cell: ({ row: { original: p } }) => (
          <button
            className="product-cell"
            title={`${p.name} · ${p.code}`}
            onClick={() => inspect(p)}
          >
            <ProductThumb name={p.name} photo={p.photo} transitionId={p.id} />
            <span>
              <strong>{p.name}</strong>
              <small>{p.code}</small>
            </span>
          </button>
        ),
      },
      {
        accessorKey: "revenue",
        header: copy2.s137,
        cell: ({ row }) => (
          <span
            title={row.original.revenue === null ? c.noSalesPeriod : undefined}
          >
            <Money value={row.original.revenue} />
          </span>
        ),
      },
      {
        accessorKey: "change",
        header: copy2.s138,
        cell: ({ row }) => <Delta value={row.original.change} />,
      },
      {
        id: "trend",
        header: c.trendWeeks,
        cell: ({ row }) => <ProductTrend product={row.original} />,
      },
      {
        id: "channels",
        header: copy2.s139,
        cell: ({ row }) => <ChannelShares product={row.original} />,
      },
      {
        accessorKey: "stock",
        header: () => <span title={copy2.s140}>{copy3.stock}</span>,
        cell: ({ row }) => (
          <span title={row.original.stock === null ? c.noStock : undefined}>
            {integer(row.original.stock)}
          </span>
        ),
      },
      {
        accessorKey: "status",
        header: copy2.s141,
        cell: ({ row }) => (
          <Badge tone={row.original.tone as "warning" | "success" | "danger"}>
            {row.original.status}
          </Badge>
        ),
      },
    ],
    [selected, inspect],
  );
  const selling = rows.filter((p) => p.revenue !== null && p.revenue > 0);
  const withoutSales = rows.filter((p) => p.revenue === null || p.revenue <= 0);
  return (
    <div className="stack products-page">
      <div className="catalog-summary">
        <div>
          <span className="eyebrow">{copy2.s142}</span>
          <strong>
            {data.products.length}
            {copy2.s143}
          </strong>
        </div>
        <span className="small muted">{copy2.s144}</span>
      </div>
      <Toolbar>
        <Input
          label={copy2.s145}
          placeholder={copy2.s146}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <Select
          label={copy2.s147}
          value={market}
          onChange={setMarket}
          options={markets}
        />
        <FilterChip active={attention} onClick={() => setAttention((v) => !v)}>
          {copy2.s148}
        </FilterChip>
        <span className="grow" />
        <Button
          variant={view === "table" ? "secondary" : "ghost"}
          onClick={() => setView("table")}
          icon={<List size={16} />}
        >
          {copy2.s149}
        </Button>
        <Button
          variant={view === "tiles" ? "secondary" : "ghost"}
          onClick={() => setView("tiles")}
          icon={<LayoutGrid size={16} />}
        >
          {copy2.s150}
        </Button>
      </Toolbar>
      <div className="row-between">
        <small className="muted">
          {rows.length}
          {copy2.s151}
          {data.products.length} · 15.10–13.11.2026
        </small>
        {selected.length > 0 && (
          <Button
            onClick={() => {
              const p = data.products.find((p) => p.id === selected[0]);
              if (p) openProduct(p);
            }}
          >
            {copy2.s152}
            <ArrowUpRight size={16} />
          </Button>
        )}
      </div>
      {(selling.length > 0 || withoutSales.length === 0) &&
        (view === "table" ? (
          <DataTable
            data={selling}
            columns={columns}
            caption={copy2.s153}
            onOpen={openProduct}
          />
        ) : (
          <ProductTiles products={selling} />
        ))}
      {withoutSales.length > 0 && (
        <details className="no-sales-group">
          <summary>
            {copy3.noSales} · {withoutSales.length}
          </summary>
          <p>{copy3.noSalesReason}</p>
          {view === "table" ? (
            <DataTable
              data={withoutSales}
              columns={columns}
              caption={copy3.noSales}
              onOpen={openProduct}
            />
          ) : (
            <ProductTiles products={withoutSales} />
          )}
        </details>
      )}
    </div>
  );
}
