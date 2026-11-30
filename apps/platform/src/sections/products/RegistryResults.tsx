import { ExplainValue } from "../../explain/ExplainValue";
import { ScreenBlock } from "../../experience/ScreenLayout";
import { Button, Checkbox, EmptyState } from "../../ui/primitives";
import { ProductTable } from "./ProductTable";
import { p } from "./copy";
import { productRef, type Product } from "./model";
import { Channels, Photo, Trend, Value } from "./shared";
import { StatusBadge } from "./ProductStatus";
import { isOff } from "./status-model";
import { ContextMenu, ContextMenuButton } from "../../ui/ContextMenu";
import { p24 } from "../../i18n/p24";
import { productDrag, useObjectFileDrop } from "../../ui/DragDrop";
import { useProductRegistry } from "./useProductRegistry";

export function renderRegistryResults({
  inspect,
  prefs,
  statusReason,
  productTitle,
  filters,
  selected,
  customFilters,
  shift,
  openProduct,
  listing,
  rows,
  explain,
  chosenColumns,
  toggle,
  actions,
  columns,
}: Pick<ReturnType<typeof useProductRegistry>,
  "inspect" | "prefs" | "statusReason" | "productTitle" | "filters" | "selected" | "customFilters" | "shift" | "openProduct" | "listing" | "rows" | "explain" | "chosenColumns" | "toggle" | "actions" | "columns"
>) {
  return (
    <ScreenBlock id="registry" title={p.registry}>
      {!listing.isPending &&
    !listing.isError &&
    (rows.length || customFilters?.length ? (
      prefs.layout === "table" ? (
        <ProductTable
          data={rows}
          selected={selected}
          sorting={{ id: filters.sort, direction: filters.direction,
              }}
          onOpen={(r) => openProduct(r)}
          actions={actions}
          initialColumns={[
            "select",
            "name",
            ...chosenColumns,
            "actions",
          ]}
          columns={[
            ...columns,
            {
              id: "actions",
              size: 48,
              // Icon-only 48 px column: the name stays for screen readers.
              header: () => (
                <span className="sr-only">{p24.actions}</span>
              ),
              cell: () => <ContextMenuButton />,
            },
          ]}
        />
      ) : (
        <div className="p4-tiles">
          {rows.map((r) => (
            <ContextMenu key={r.id} label={r.name}
                  actions={actions(r)}
                >
                  <ProductTile
                product={r}
                data-selected={selected.includes(r.id)}
                data-sku-off={isOff(r.status)}
                onClickCapture={(e) => {
                  shift.current = e.shiftKey;
                }}
              >
                <ContextMenuButton
                  label={`${p24.actions}: ${r.name}`}
                />
                <Checkbox
                  label={`${p.select} ${r.name}`}
                  checked={selected.includes(r.id)}
                  onChange={(v) => toggle(r.id, v)}
                />
                <button
                  className="p4-tile-photo"
                  onClick={() => inspect(productRef(r))}
                >
                  <Photo product={r} large />
                </button>
                <strong title={productTitle(r)}>{r.name}</strong>
                <small>{r.code}</small>
                <ExplainValue request={explain("revenue", r)} label={p.revenue}><Value interactive={false} value={r.revenue} currency /></ExplainValue>
                <Trend product={r} />
                <Channels product={r} />
                <span>
                  {p.stock}:{" "}
                  <ExplainValue request={explain("stock", r)} attention={r.attention} label={p.stock}><Value interactive={false} value={r.stock} snapshotAt={r.stock_as_of} /></ExplainValue>
                </span>
                <StatusBadge product={r} reason={statusReason(r)} />
                <Button
                  data-action="open"
                  onClick={() => openProduct(r)}
                >
                  {p.open}
                </Button>
              </ProductTile>
            </ContextMenu>
          ))}
        </div>
      )
    ) : (
      <EmptyState title={p.empty} reason={p.emptyReason} />
    ))}
    </ScreenBlock>
  );
}

function ProductTile({
  product,
  children,
  ...props
}: {
  product: Product;
  children: import("react").ReactNode;
} & import("react").HTMLAttributes<HTMLElement>) {
  const files = useObjectFileDrop("product", product.id);
  return (
    <article
      {...props}
      {...files.handlers}
      data-interaction-row
      className="card p4-tile"
      draggable
      onDragStart={(e) => productDrag(e, product)}
    >
      {children}
      {files.state}
    </article>
  );
}
