import { useEffect, useRef, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { p } from "./copy";
import type { Product } from "./model";
const widths: Record<string, number> = {
  select: 40,
  name: 280,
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
}: {
  data: Product[];
  columns: ColumnDef<Product>[];
  onOpen: (row: Product) => void;
  sorting: { id: string; direction: "asc" | "desc" };
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const height = () =>
    document.documentElement.dataset.density === "spacious"
      ? 64
      : document.documentElement.dataset.density === "compact"
        ? 44
        : 52;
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
    count: rows.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => rowHeight,
    getItemKey: (i) => rows[i].id,
    overscan: 8,
  });
  const visible = window.getVirtualItems();
  return (
    <div
      ref={scroll}
      className="table-scroll virtual-table p4-grid"
      tabIndex={0}
      aria-label={p.registry}
      data-row-count={data.length}
    >
      <table aria-rowcount={rows.length + 1}>
        <caption className="sr-only">{p.registry}</caption>
        <colgroup>
          {table.getVisibleLeafColumns().map((column) => (
            <col key={column.id} style={{ width: widths[column.id] ?? 120 }} />
          ))}
        </colgroup>
        <thead>
          {table.getHeaderGroups().map((g) => (
            <tr key={g.id}>
              {g.headers.map((h) => (
                <th
                  key={h.id}
                  scope="col"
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
              <tr
                key={row.id}
                data-index={v.index}
                style={{ height: rowHeight }}
                aria-rowindex={v.index + 2}
                tabIndex={0}
                onDoubleClick={() => onOpen(row.original)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && e.currentTarget === e.target)
                    onOpen(row.original);
                }}
              >
                {row.getVisibleCells().map((c) => (
                  <td
                    key={c.id}
                    className={
                      ["revenue", "change", "stock"].includes(c.column.id)
                        ? "numeric"
                        : undefined
                    }
                  >
                    {flexRender(c.column.columnDef.cell, c.getContext())}
                  </td>
                ))}
              </tr>
            );
          })}
          {visible.length > 0 && (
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
