import { useMotionDisabled } from "../experience/Motion";
import { msg } from "../i18n/ru";
import { useCallback, useRef, useState, type ReactNode } from "react";
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowUpDown } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { EmptyState, Badge, Button } from "./primitives";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
  type ContextAction,
} from "./ContextMenu";
import { p24 } from "../i18n/p24";
import { isNumericColumn } from "./table-meta";
import { usePhoneLayout } from "./usePhoneLayout";
import { tableRowKeys } from "./table-row-keys";

export function DataTable<T>({
  data,
  columns,
  caption,
  onOpen,
  virtual = false,
  actions,
}: {
  data: T[];
  columns: ColumnDef<T>[];
  caption: string;
  onOpen?: (row: T) => void;
  virtual?: boolean;
  actions?: (row: T) => ContextAction[];
}) {
  const disabled = useMotionDisabled();
  const phone = usePhoneLayout();
  virtual = virtual && !phone;
  const [sorting, setSorting] = useState<SortingState>([]);
  const rowKeys = tableRowKeys(data);
  const table = useReactTable({
    data,
    getRowId: (_row, index) => rowKeys[index],
    columns,
    defaultColumn: {
      sortDescFirst: false,
      cell: (info) => {
        const value = info.getValue();
        return typeof value === "number" ? (
          new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(
            value,
          ).replace(/-/g, "−")
        ) : value == null ? (
          <span className="muted">{msg("net_dannyh")}</span>
        ) : (
          String(value)
        );
      },
    },
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });
  const ref = useRef<HTMLDivElement>(null);
  const rows = table.getRowModel().rows;
  const itemKey = useCallback((index: number) => rows[index].id, [rows]);
  const geometry = virtual && typeof document !== "undefined" ? getComputedStyle(document.documentElement) : undefined;
  const estimate = Math.max(48, parseFloat(geometry?.getPropertyValue("--row") ?? "") || 0,
    (parseFloat(geometry?.getPropertyValue("--control") ?? "") || 32) + 16);
  const window = useVirtualizer({
    count: virtual ? rows.length : 0,
    getScrollElement: () => ref.current,
    estimateSize: () => estimate,
    getItemKey: itemKey,
    overscan: 8,
  });
  if (!data.length)
    return (
      <EmptyState
        title={msg("nichego_ne_naideno")}
        reason={msg("poprobuite_izmenit_filtry_ili_poiskovyi_zapros")}
      />
    );
  const items = virtual
    ? window
        .getVirtualItems()
        .map((i) => ({ row: rows[i.index], index: i.index }))
    : rows.map((row, index) => ({ row, index }));
  const visible = window.getVirtualItems();
  if (phone) return <div className="data-cards" role="list" aria-label={caption}>
    {rows.map(row => {
      const card = <div className="data-card" role="listitem" data-interaction-row data-clickable={onOpen ? true : undefined} tabIndex={onOpen ? 0 : undefined}
        onClick={event => {if (!(event.target instanceof Element) || !event.target.closest("button,a,input,select,textarea,[role=checkbox],[role=combobox]")) onOpen?.(row.original);}}
        onKeyDown={event=>{if(event.key === "Enter" && event.target === event.currentTarget) {event.preventDefault();onOpen?.(row.original);}}}>
        <dl>{row.getVisibleCells().map(cell => {
          const label = cell.column.columnDef.meta?.label ?? (typeof cell.column.columnDef.header === "string" ? cell.column.columnDef.header : null);
          return <div key={cell.id} className={isNumericColumn(cell.column.columnDef, cell.column.id, cell.getValue()) ? "numeric" : undefined}>
            {label && <dt>{label}</dt>}<dd>{flexRender(cell.column.columnDef.cell, cell.getContext())}</dd>
          </div>;
        })}</dl>
        {(actions || onOpen) && <ContextMenuButton/>}
      </div>;
      return actions || onOpen ? <ContextMenu key={row.id} label={caption} actions={actions?.(row.original) ?? objectActions({open:()=>onOpen?.(row.original)})}>{card}</ContextMenu> : <div key={row.id}>{card}</div>;
    })}
  </div>;
  return (
    <div
      className={`table-scroll ${virtual ? "virtual-table" : ""}`}
      ref={ref}
      tabIndex={0}
      aria-label={caption}
    >
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead>
          {table.getHeaderGroups().map((g) => (
            <tr key={g.id}>
              {g.headers.map((h) => (
                <th
                  key={h.id}
                  scope="col"
                  className={h.column.id === "select" ? "selection-cell" : isNumericColumn(h.column.columnDef, h.column.id, rows.find(row => row.getValue(h.column.id) != null)?.getValue(h.column.id)) ? "numeric" : undefined}
                >
                  {h.column.getCanSort() ? (
                    <button
                      className="sort-button"
                      onClick={h.column.getToggleSortingHandler()}
                    >
                      {flexRender(h.column.columnDef.header, h.getContext())}
                      <ArrowUpDown size={12} />
                      {h.column.getIsSorted() === "asc"
                        ? " ↑"
                        : h.column.getIsSorted() === "desc"
                          ? " ↓"
                          : ""}
                    </button>
                  ) : (
                    flexRender(h.column.columnDef.header, h.getContext())
                  )}
                </th>
              ))}
              {(actions || onOpen) && <th scope="col">{p24.actions}</th>}
            </tr>
          ))}
        </thead>
        <tbody>
          {virtual && visible.length > 0 && (
            <tr aria-hidden="true">
              <td
                colSpan={columns.length + (actions || onOpen ? 1 : 0)}
                style={{ height: visible[0].start, padding: 0 }}
              />
            </tr>
          )}
          <AnimatePresence initial={false}>
            {" "}
            {items.map(({ row, index }) => {
              const content = (
                <motion.tr
                  ref={virtual ? window.measureElement : undefined}
                  data-index={virtual ? index : undefined}
                  layout={
                    rows.length <= 200 && !virtual && !disabled
                      ? "position"
                      : false
                  }
                  initial={virtual || disabled ? false : { opacity: 0.7 }}
                  animate={{ opacity: 1 }}
                  exit={virtual || disabled ? undefined : { opacity: 0 }}
                  layoutDependency={rows}
                  transition={{
                    duration: disabled ? 0 : 0.16,
                    ease: [0.2, 0, 0, 1],
                  }}
                  key={row.id}
                  data-interaction-row
                  className={onOpen ? "clickable" : undefined}
                  tabIndex={onOpen ? 0 : undefined}
                  onClick={(e) => {
                    if (
                      !(e.target instanceof Element) ||
                      !e.target.closest(
                        "button,a,input,select,textarea,[role=checkbox],[role=combobox],[role=menuitem],[data-row-action]",
                      )
                    )
                      onOpen?.(row.original);
                  }}
                  onKeyDown={(e) => {
                    if (e.target !== e.currentTarget) return;
                    if (e.key === "Enter") onOpen?.(row.original);
                    if (e.key === "j" || e.key === "k") {
                      e.preventDefault();
                      const next =
                        e.key === "j"
                          ? e.currentTarget.nextElementSibling
                          : e.currentTarget.previousElementSibling;
                      (next as HTMLElement | null)?.focus();
                    }
                  }}
                >
                  {row.getVisibleCells().map((c) => (
                    <td
                      key={c.id}
                      className={
                        c.column.id === "select" ? "selection-cell" : isNumericColumn(c.column.columnDef, c.column.id, c.getValue()) ? "numeric" : undefined
                      }
                    >
                      {flexRender(c.column.columnDef.cell, c.getContext())}
                    </td>
                  ))}
                  {(actions || onOpen) && (
                    <td>
                      <ContextMenuButton />
                    </td>
                  )}
                </motion.tr>
              );
              return actions || onOpen ? (
                <ContextMenu
                  key={row.id}
                  label={caption}
                  actions={
                    actions?.(row.original) ??
                    objectActions({
                      open: () => onOpen?.(row.original),
                      preview: () => onOpen?.(row.original),
                    })
                  }
                >
                  {content}
                </ContextMenu>
              ) : (
                content
              );
            })}
          </AnimatePresence>
          {virtual && visible.length > 0 && (
            <tr aria-hidden="true">
              <td
                colSpan={columns.length + (actions || onOpen ? 1 : 0)}
                style={{
                  height:
                    window.getTotalSize() - visible[visible.length - 1].end,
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
export function Kanban<T>({
  items,
  columns,
  groupBy,
  render,
  onMove,
}: {
  items: T[];
  columns: string[];
  groupBy: (item: T) => string;
  render: (item: T) => ReactNode;
  onMove?: (item: T, column: string) => void;
}) {
  return (
    <div className="kanban">
      {columns.map((col) => (
        <section key={col} className="kanban-column">
          <div className="row-between">
            <h3>{col}</h3>
            <Badge>{items.filter((i) => groupBy(i) === col).length}</Badge>
          </div>
          {items
            .filter((i) => groupBy(i) === col)
            .map((item, index) => (
              <div key={index} className="kanban-item">
                {render(item)}
                {onMove && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      onMove(
                        item,
                        columns[(columns.indexOf(col) + 1) % columns.length],
                      )
                    }
                  >
                    {msg("sleduyuschii_status")}
                  </Button>
                )}
              </div>
            ))}
        </section>
      ))}
    </div>
  );
}

/** Keep large task lists interactive while retaining every row through scrolling. */
export function VirtualTaskList<T extends { id: string }>({
  items,
  renderItem,
  label,
}: {
  items: T[];
  renderItem: (item: T) => ReactNode;
  label: string;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 88,
    getItemKey: (index) => items[index].id,
    overscan: 4,
  });
  return (
    <div
      ref={scroll}
      className="virtual-task-list"
      role="list"
      aria-label={label}
      data-row-count={items.length}
      tabIndex={0}
    >
      <div
        className="virtual-task-space"
        style={{ height: virtualizer.getTotalSize() }}
      >
        {virtualizer.getVirtualItems().map((row) => (
          <div
            key={row.key}
            ref={virtualizer.measureElement}
            data-index={row.index}
            role="listitem"
            aria-posinset={row.index + 1}
            aria-setsize={items.length}
            className="virtual-task-row"
            style={{ transform: `translateY(${row.start}px)` }}
          >
            {renderItem(items[row.index])}
          </div>
        ))}
      </div>
    </div>
  );
}
