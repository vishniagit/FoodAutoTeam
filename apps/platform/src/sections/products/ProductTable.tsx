import {
  useEffect,
  useRef,
  useState,
  type HTMLAttributes,
  type ReactNode,
} from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { p } from "./copy";
import type { Product } from "./model";
import { ContextMenu, type ContextAction } from "../../ui/ContextMenu";
import { productDrag, useObjectFileDrop } from "../../ui/DragDrop";
import { isNumericColumn } from "../../ui/table-meta";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { DataTable } from "../../ui/data";
const widths: Record<string, number> = {
  select: 56,
  name: 320,
  actions: 48,
  revenue: 140,
  change: 110,
  trend: 110,
  channels: 110,
  stock: 110,
  status: 120,
};

/** Server sorts; fixed row sizes keep scroll layout stable in each density. */
export function ProductTable({
  data,
  columns,
  onOpen,
  sorting,
  actions,
  selected = [],
}: {
  data: Product[];
  columns: ColumnDef<Product>[];
  onOpen: (row: Product) => void;
  sorting: { id: string; direction: "asc" | "desc" };
  actions: (row: Product) => ContextAction[];
  selected?: string[];
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const phone = usePhoneLayout();
  const height = () =>
    document.documentElement.dataset.density === "spacious"
      ? 88
      : document.documentElement.dataset.density === "compact"
        ? 76
        : 80;
  const [rowHeight, setRowHeight] = useState(height);
  useEffect(() => {
    const observer = new MutationObserver(() => setRowHeight(height()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-density"],
    });
    return () => observer.disconnect();
  }, []);
  const table = useReactTable({
    data,
    columns,
    getRowId: (r) => r.id,
    getCoreRowModel: getCoreRowModel(),
  });
  const rows = table.getRowModel().rows;
  const window = useVirtualizer({
    count: phone ? 0 : rows.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => rowHeight,
    getItemKey: (i) => rows[i].id,
    overscan: 8,
  });
  const visible = phone
    ? rows.map((row, index) => ({
        index,
        start: index * rowHeight,
        end: (index + 1) * rowHeight,
        key: row.id,
      }))
    : window.getVirtualItems();
  if (phone)
    return (
      <div className="p4-grid">
        <DataTable
          data={data}
          columns={columns.filter((column) => column.id !== "actions")}
          caption={p.registry}
          onOpen={onOpen}
          actions={actions}
        />
      </div>
    );
  return (
    <div
      ref={scroll}
      className={`table-scroll ${phone ? "" : "virtual-table"} p4-grid`}
      tabIndex={0}
      aria-label={p.registry}
      data-row-count={data.length}
    >
      <table aria-rowcount={rows.length + 1}>
        <caption className="sr-only">{p.registry}</caption>
        <colgroup>
          {table.getVisibleLeafColumns().map((column) => (
            <col
              key={column.id}
              style={{
                width:
                  column.id === "name"
                    ? `max(320px, calc(100% - ${table
                        .getVisibleLeafColumns()
                        .filter((c) => c.id !== "name")
                        .reduce(
                          (sum, c) => sum + (widths[c.id] ?? 120),
                          0,
                        )}px))`
                    : (widths[column.id] ?? 120),
              }}
            />
          ))}
        </colgroup>
        <thead>
          {table.getHeaderGroups().map((g) => (
            <tr key={g.id}>
              {g.headers.map((h) => (
                <th
                  key={h.id}
                  scope="col"
                  className={
                    h.column.id === "select"
                      ? "selection-cell"
                      : isNumericColumn(h.column.columnDef, h.column.id)
                        ? "numeric"
                        : undefined
                  }
                  aria-sort={
                    h.column.id === sorting.id
                      ? sorting.direction === "asc"
                        ? "ascending"
                        : "descending"
                      : undefined
                  }
                >
                  {flexRender(h.column.columnDef.header, h.getContext())}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {visible.length > 0 && (
            <tr aria-hidden="true">
              <td
                colSpan={columns.length}
                style={{ height: visible[0].start, padding: 0 }}
              />
            </tr>
          )}
          {visible.map((v) => {
            const row = rows[v.index];
            return (
              <ContextMenu
                key={row.id}
                label={row.original.name}
                actions={actions(row.original)}
              >
                <RegistryRow
                  product={row.original}
                  key={row.id}
                  data-index={v.index}
                  style={{ height: rowHeight }}
                  aria-rowindex={v.index + 2}
                  tabIndex={0}
                  data-interaction-row
                  data-clickable
                  data-selected={selected.includes(row.original.id)}
                  draggable
                  onDragStart={(e) => productDrag(e, row.original)}
                  onClick={(event) => {
                    if (
                      event.target instanceof Element &&
                      event.target.closest(
                        'button,a,input,select,textarea,[role="button"],[role="checkbox"]',
                      )
                    )
                      return;
                    onOpen(row.original);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && e.currentTarget === e.target)
                      onOpen(row.original);
                  }}
                >
                  {(state) =>
                    row.getVisibleCells().map((c) => (
                      <td
                        key={c.id}
                        className={
                          c.column.id === "select"
                            ? "selection-cell"
                            : isNumericColumn(c.column.columnDef, c.column.id)
                              ? "numeric"
                              : undefined
                        }
                      >
                        {flexRender(c.column.columnDef.cell, c.getContext())}
                        {c.column.id === "actions" && state}
                      </td>
                    ))
                  }
                </RegistryRow>
              </ContextMenu>
            );
          })}
          {!phone && visible.length > 0 && (
            <tr aria-hidden="true">
              <td
                colSpan={columns.length}
                style={{
                  height: Math.max(
                    0,
                    window.getTotalSize() - visible[visible.length - 1].end,
                  ),
                  padding: 0,
                }}
              />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
function RegistryRow({
  product,
  children,
  ...props
}: { product: Product; children: (state: ReactNode) => ReactNode } & Omit<
  HTMLAttributes<HTMLTableRowElement>,
  "children"
>) {
  const files = useObjectFileDrop("product", product.id);
  return (
    <tr {...props} {...files.handlers}>
      {children(files.state)}
    </tr>
  );
}
