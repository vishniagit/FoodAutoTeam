import { Children, cloneElement, isValidElement, type ReactNode } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { isOff } from "./status-model";
import { p } from "./copy";
import type { Product } from "./model";
import type { ContextAction } from "../../ui/ContextMenu";
import { productDrag, useObjectFileDrop } from "../../ui/DragDrop";
import { DataTable, type DataRowProps } from "../../ui/data";

export function ProductTable({
  data,
  columns,
  onOpen,
  sorting,
  actions,
  selected = [],
  initialColumns,
}: {
  data: Product[];
  columns: ColumnDef<Product>[];
  onOpen: (row: Product) => void;
  sorting: { id: string; direction: "asc" | "desc" };
  actions: (row: Product) => ContextAction[];
  selected?: string[];
  initialColumns?: string[];
}) {
  return (
    <DataTable
      tableId="products.registry"
      serverCustomFilters
      caption={p.registry}
      data={data}
      columns={columns}
      defaultVisible={
        initialColumns ?? [
          "select",
          "name",
          "revenue",
          "change",
          "stock",
          "status",
          "actions",
        ]
      }
      defaultWrap={2}
      virtual
      onOpen={onOpen}
      actions={actions}
      manualSorting
      sorting={[{ id: sorting.id, desc: sorting.direction === "desc" }]}
      rowProps={(product) =>
        ({
          draggable: true,
          onDragStart: (event) => productDrag(event, product),
          "data-selected": selected.includes(product.id),
        }) as DataRowProps
      }
      renderRow={(product, props, cells) => (
        <RegistryRow key={product.id} product={product} rowProps={props}>
          {cells}
        </RegistryRow>
      )}
    />
  );
}
function RegistryRow({
  product,
  rowProps,
  children,
}: {
  product: Product;
  rowProps: DataRowProps;
  children: ReactNode;
}) {
  const files = useObjectFileDrop("product", product.id);
  return (
    <tr
      {...rowProps}
      {...files.handlers}
      data-interaction-row
      data-sku-off={isOff(product.status)}
    >
      {Children.map(children, (cell, index) =>
        index === 0 && isValidElement<{ children: ReactNode }>(cell)
          ? cloneElement(
              cell,
              {},
              <>
                {cell.props.children}
                {files.state}
              </>,
            )
          : cell,
      )}
    </tr>
  );
}
