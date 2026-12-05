import { msg } from "../i18n/ru";
import { Fragment, type HTMLAttributes, type ReactNode, type ReactElement } from "react";
import { flexRender, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { ArrowUpDown } from "lucide-react";
import { EmptyState } from "./primitives";
import { ContextMenu, type ContextAction } from "./ContextMenu";
import { type ColumnKind } from "./table-meta";
import { clampWidth } from "./table-settings";
import { q9 } from "../i18n/q9";
import { tableCopy as t } from "./table-copy";
import { type DataRowProps } from "./data";
import { KIND_MIN, headingWordWidth, useDataTable } from "./useDataTable";
import { cellClasses, kindClasses } from "./table-cells";
import { renderRegistryCards } from "./RegistryCards";

export function BaseDataTable<T>({
  data,
  columns,
  caption,
  tableId = `preview.${caption.replace(/[^\p{L}\p{N}]/gu, "_")}`,
  defaultVisible,
  defaultWrap = 2,
  onOpen,
  virtual: requestedVirtual = false,
  actions,
  rowProps,
  renderRow,
  openOnDoubleClick = false,
  manualSorting = false,
  sorting: controlledSorting,
  toolbar,
  exportable = false,
  cellProps,
  emptyState,
  columnGroups,
  wide = false,
  scrollOnPhone = false,
}: {
  data: T[];
  columns: ColumnDef<T>[];
  caption: string;
  tableId?: string;
  defaultVisible?: string[] | ((ids: string[]) => string[]);
  defaultWrap?: 1 | 2;
  onOpen?: (row: T) => void;
  virtual?: boolean;
  actions?: (row: T) => ContextAction[];
  rowProps?: (row: T) => HTMLAttributes<HTMLTableRowElement>;
  renderRow?: (row: T, props: DataRowProps, cells: ReactNode) => ReactElement;
  openOnDoubleClick?: boolean;
  manualSorting?: boolean;
  sorting?: SortingState;
  toolbar?: ReactNode;
  exportable?: boolean;
  cellProps?: (
    row: T,
    columnId: string,
  ) => HTMLAttributes<HTMLTableCellElement>;
  emptyState?: ReactNode;
  columnGroups?: Record<string, string>;
  /** A genuinely wide analytical table: scrolls inside itself, product column sticky. */
  wide?: boolean;
  scrollOnPhone?: boolean;
}) {
  const view = useDataTable({ data, columns, caption, tableId, defaultVisible, defaultWrap, onOpen, virtual: requestedVirtual, actions, rowProps, renderRow, openOnDoubleClick, manualSorting, sorting: controlledSorting, toolbar, exportable, cellProps, emptyState, columnGroups, wide });
  const {
    phone, preferences, groupBy, descriptors, settings, table, ref, visibleColumns, groups,
    rows, kindOf, minColumnWidth, fixedWidth, window, pinned, autoSize, context,
    hasActions, wrapper, virtual,
  } = view;
  if (!rows.length && !data.length && emptyState) return wrapper(emptyState);
  if (!rows.length)
    return wrapper(
      <EmptyState
        title={msg("nichego_ne_naideno")}
        reason={msg("poprobuite_izmenit_filtry_ili_poiskovyi_zapros")}
      />,
    );
  if (phone && !scrollOnPhone)
    return wrapper(
      renderRegistryCards<T>(view),
    );
  const items = virtual
    ? window
        .getVirtualItems()
        .map((i) => ({ row: rows[i.index], index: i.index }))
    : rows.map((row, index) => ({ row, index }));
  const virtualItems = window.getVirtualItems();
  return wrapper(
    <div
      className={`table-scroll ${virtual ? "virtual-table" : ""}`}
      ref={ref}
      tabIndex={0}
      aria-label={caption}
    >
      <table
        data-has-rows="true"
        data-layout={virtual ? "fixed" : "auto"}
        style={
          virtual
            ? {
                tableLayout: "fixed",
                minWidth: visibleColumns.reduce(
                  (sum, c) =>
                    sum +
                    (fixedWidth(c.id) ??
                      Math.max(
                        KIND_MIN[kindOf(c.id) as ColumnKind] ?? 120,
                        c.columnDef.minSize ?? 0,
                        headingWordWidth(c.columnDef.header),
                      )),
                  0,
                ),
              }
            : undefined
        }
      >
        <caption className="sr-only">{caption}</caption>
        <colgroup>
          {visibleColumns.map((c) => (
            <col
              key={c.id}
              data-column={c.id}
              style={
                virtual
                  ? { width: fixedWidth(c.id) }
                  : settings.widths[c.id] || c.id === "select"
                    ? { width: c.getSize() }
                    : undefined
              }
            />
          ))}
        </colgroup>
        <thead>
          {groups.some((group) => group.label) && <tr>
            {groups.map((group, index) => <th key={index} colSpan={group.span} className="small muted">{group.label}</th>)}
          </tr>}
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((h) => (
                <th
                  key={h.id}
                  scope="col"
                  data-column={h.column.id}
                  style={pinned(h.column.id)}
                  className={kindClasses(kindOf(h.column.id))}
                  aria-sort={
                    h.column.getIsSorted() === "asc"
                      ? "ascending"
                      : h.column.getIsSorted() === "desc"
                        ? "descending"
                        : undefined
                  }
                >
                  <div className="data-table-heading" style={{ minInlineSize: virtual ? undefined : minColumnWidth(h.column.id) }}>
                    {!manualSorting && h.column.getCanSort() ? (
                      <button
                        type="button"
                        className="sort-button"
                        onClick={h.column.getToggleSortingHandler()}
                        title={
                          descriptors.find((c) => c.id === h.column.id)?.label
                        }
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
                  </div>
                  <div
                    role="separator"
                    aria-orientation="vertical"
                    tabIndex={0}
                    aria-label={`${t.resize}: ${descriptors.find((c) => c.id === h.column.id)?.label}`}
                    aria-valuemin={minColumnWidth(h.column.id) ?? 48}
                    aria-valuemax={1200}
                    aria-valuenow={h.column.getSize()}
                    title={t.resizeHelp}
                    className="table-resize"
                    onMouseDown={h.getResizeHandler()}
                    onTouchStart={h.getResizeHandler()}
                    onDoubleClick={() => autoSize(h.column.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        autoSize(h.column.id);
                      }
                      if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                        e.preventDefault();
                        preferences.save({
                          ...settings,
                          widths: {
                            ...settings.widths,
                            [h.column.id]: Math.max(
                              minColumnWidth(h.column.id) ?? 48,
                              clampWidth(h.column.getSize() + (e.key === "ArrowRight" ? 16 : -16)),
                            ),
                          },
                        });
                      }
                    }}
                  />
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {virtual && virtualItems.length > 0 && (
            <tr aria-hidden="true">
              <td
                colSpan={visibleColumns.length}
                style={{ height: virtualItems[0].start, padding: 0 }}
              />
            </tr>
          )}
          {items.map(({ row, index }) => {
            const props: DataRowProps = {
              ref: virtual ? window.measureElement : undefined,
              "data-index": virtual ? index : undefined,
              tabIndex: onOpen ? 0 : undefined,
              className: onOpen ? "clickable" : undefined,
              onDoubleClick: () => {
                if (openOnDoubleClick) onOpen?.(row.original);
              },
              onClick: (e) => {
                if (
                  !openOnDoubleClick &&
                  (!(e.target instanceof Element) ||
                    !e.target.closest(
                      "button,a,input,select,textarea,[role=checkbox],[role=combobox],[role=menuitem],[data-row-action]",
                    ))
                )
                  onOpen?.(row.original);
              },
              onKeyDown: (e) => {
                if (e.target !== e.currentTarget) return;
                if (e.key === "Enter") onOpen?.(row.original);
                if (e.key === "j" || e.key === "k") {
                  e.preventDefault();
                  const next = (
                    e.key === "j"
                      ? e.currentTarget.nextElementSibling
                      : e.currentTarget.previousElementSibling
                  ) as HTMLElement | null;
                  next?.focus();
                }
              },
              ...rowProps?.(row.original),
            } as DataRowProps;
            const cells = row.getVisibleCells().map((cell) => (
              <td
                key={cell.id}
                {...cellProps?.(row.original, cell.column.id)}
                data-column={cell.column.id}
                style={{
                  ...cellProps?.(row.original, cell.column.id)?.style,
                  ...pinned(cell.column.id),
                }}
                className={cellClasses(
                  cellProps?.(row.original, cell.column.id)?.className,
                  kindClasses(kindOf(cell.column.id)),
                )}
              >
                <div
                  className="data-table-cell"
                  style={{ minInlineSize: virtual ? undefined : minColumnWidth(cell.column.id) }}
                  ref={(element) => {
                    if (element) {
                      const value = cell.getValue();
                      element.title =
                        (typeof value === "string" ||
                          typeof value === "number") &&
                        value !== ""
                          ? String(value)
                          : (element.textContent ?? "");
                    }
                  }}
                  title={
                    typeof cell.getValue() === "object"
                      ? undefined
                      : String(cell.getValue() ?? "")
                  }
                >
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </div>
              </td>
            ));
            const element = renderRow ? (
              renderRow(row.original, props, cells)
            ) : (
              <tr {...props} data-interaction-row>
                {cells}
              </tr>
            );
            const rendered = hasActions ? (
              <ContextMenu
                key={row.id}
                label={caption}
                actions={context(row.original)}
              >
                {element}
              </ContextMenu>
            ) : (
              <RowKey key={row.id}>{element}</RowKey>
            );
            const firstInGroup =
              groupBy &&
              (!index ||
                String(rows[index - 1]?.getValue(groupBy)) !==
                  String(row.getValue(groupBy)));
            return (
              <Fragment key={row.id}>
                {firstInGroup && (
                  <tr className="q9-group-row">
                    <th scope="rowgroup" colSpan={visibleColumns.length}>
                      {descriptors.find((c) => c.id === groupBy)?.label}:{" "}
                      {String(row.getValue(groupBy) ?? q9.empty)}
                    </th>
                  </tr>
                )}
                {rendered}
              </Fragment>
            );
          })}
          {virtual && virtualItems.length > 0 && (
            <tr aria-hidden="true">
              <td
                colSpan={visibleColumns.length}
                style={{
                  height: Math.max(
                    0,
                    window.getTotalSize() -
                      virtualItems[virtualItems.length - 1].end,
                  ),
                  padding: 0,
                }}
              />
            </tr>
          )}
        </tbody>
      </table>
    </div>,
  );
}

function RowKey({ children }: { children: ReactNode }) {
  return children;
}
