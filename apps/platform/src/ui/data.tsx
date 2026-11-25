import { BlockMenu } from "./BlockMenu";
import { msg } from "../i18n/ru";
import {
  Fragment,
  useContext,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type HTMLAttributes,
  type ReactNode,
  type ReactElement,
  type Ref,
  type ComponentProps,
} from "react";
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";

const VIRTUAL_MIN_ROWS = 200;
const EMPTY_SORTING: SortingState = [];
import { ArrowUpDown } from "lucide-react";
import { EmptyState, Badge, Button } from "./primitives";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
  type ContextAction,
} from "./ContextMenu";
import { p24 } from "../i18n/p24";
import {
  FIT_KINDS,
  NUMERIC_KINDS,
  columnKind,
  type ColumnKind,
} from "./table-meta";
import { usePhoneLayout } from "./usePhoneLayout";
import { tableRowKeys } from "./table-row-keys";
import { TableView } from "./TableView";
import {
  clampWidth,
  resolveTableSettings,
  tableCsv,
  type TableSettings,
} from "./table-settings";
import {
  useRegistryTableState,
  useTablePreferences,
} from "./table-preferences";
import { QueryClientContext } from "@tanstack/react-query";
import {
  CustomFieldFilters,
  CustomFieldValue,
  useCustomFields,
  useCustomValues,
  matchesCustomFilters,
} from "./CustomFields";
import { entityForTable, objectId } from "./custom-field-model";
import type { Entity } from "./customization-api";
import { q9 } from "../i18n/q9";
import { Select } from "./primitives";
import "./customization.css";
import { tableCopy as t } from "./table-copy";
import "./table-settings.css";

export type DataRowProps = HTMLAttributes<HTMLTableRowElement> & {
  ref?: Ref<HTMLTableRowElement>;
};
const cellClasses = (source: string | undefined, kind: string | undefined) =>
  [...new Set([...(source?.split(/\s+/) ?? []), ...(kind?.split(" ") ?? [])])]
    .filter(Boolean)
    .join(" ") || undefined;
/** V25: a column's sample value; display columns without an accessor fall back to the row object's field. */
function sampleOf<T>(rows: { getValue: (id: string) => unknown; original: T }[], id: string) {
  for (const row of rows) {
    const value = row.getValue(id) ?? (row.original as Record<string, unknown> | null)?.[id];
    if (value != null) return value;
  }
  return undefined;
}
/** H18: classes that size and align a column by its kind. */
const kindClasses = (kind: ColumnKind | "select") =>
  kind === "select"
    ? "selection-cell"
    : [
        `col-${kind}`,
        FIT_KINDS.has(kind) ? "col-fit" : "",
        NUMERIC_KINDS.has(kind) ? "numeric" : "",
      ]
        .filter(Boolean)
        .join(" ");
// Fixed-layout (virtual) tables need a width per fitted kind; text kinds share the rest.
const KIND_WIDTH: Partial<Record<ColumnKind, number>> = {
  number: 104,
  money: 136,
  percent: 88,
  date: 112,
  code: 148,
  actions: 168,
};
const KIND_MIN: Partial<Record<ColumnKind, number>> = {
  text: 140,
  longtext: 260,
};
/** F21: room for the longest header word (≈9 px a letter plus cell padding), so headers never break inside a word. */
function headingWordWidth(header: unknown) {
  if (typeof header !== "string") return 0;
  const longest = Math.max(0, ...header.split(/\s+/).map((word) => word.length));
  return longest * 9 + 24;
}
/** Phone cards: the first page, then «Показать ещё (N)». */
const CARD_PAGE = 10;
function BaseDataTable<T>({
  data,
  columns,
  caption,
  tableId = `preview.${caption.replace(/[^\p{L}\p{N}]/gu, "_")}`,
  defaultVisible,
  defaultWrap = 2,
  onOpen,
  virtual = false,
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
}) {
  const phone = usePhoneLayout();
  const [cardCount, setCardCount] = useState(CARD_PAGE);
  // Up to a few hundred rows render in full and scroll with the page;
  // only long lists get a virtual window (which then fills the viewport).
  virtual = virtual && !phone && data.length > VIRTUAL_MIN_ROWS;
  const preferences = useTablePreferences(tableId);
  const viewPrefs = useRegistryTableState(tableId);
  const search = viewPrefs.state.search ?? "";
  const setSearch = (search: string) => viewPrefs.save({ search });
  const sorting = controlledSorting ?? viewPrefs.state.sorting ?? EMPTY_SORTING;
  const setSorting = (
    value: SortingState | ((old: SortingState) => SortingState),
  ) =>
    viewPrefs.save({
      sorting: typeof value === "function" ? value(sorting) : value,
    });
  const groupBy = viewPrefs.state.groupBy ?? "";
  if (groupBy) virtual = false;
  const definitions = useMemo<ColumnDef<T>[]>(() => {
    const result: ColumnDef<T>[] = columns.map((column, index) => {
      const id =
        column.id ??
        ("accessorKey" in column
          ? String(column.accessorKey)
          : typeof column.header === "string"
            ? column.header
            : `column-${index}`);
      return {
        ...column,
        id,
        size: id === "select" ? 48 : (column.size ?? 120),
        maxSize: 1200,
        ...(!("accessorKey" in column) &&
        !("accessorFn" in column) &&
        typeof column.header === "string" &&
        !["select", "actions"].includes(id)
          ? {
              accessorFn: (row: T) =>
                typeof row === "object" && row !== null
                  ? (row as Record<string, unknown>)[id]
                  : undefined,
            }
          : {}),
      };
    });
    if ((actions || onOpen) && !result.some((c) => c.id === "actions"))
      result.push({
        id: "actions",
        header: () => <span className="sr-only">{p24.actions}</span>,
        enableSorting: false,
        size: 64,
        cell: ({ row }) =>
          actions && actions(row.original).length === 0 ? null : (
            <ContextMenuButton />
          ),
      });
    return result;
  }, [columns, actions, onOpen]);
  const descriptors = definitions.map((c) => ({
    id: c.id!,
    label:
      c.meta?.label ??
      (typeof c.header === "string"
        ? c.header
        : c.id === "actions"
          ? p24.actions
          : c.id === "select"
            ? t.select
            : c.id!),
    required: c.enableHiding === false || c.id === "select",
  }));
  const initialVisible = [
    ...((typeof defaultVisible === "function"
      ? defaultVisible(definitions.map((c) => c.id!))
      : defaultVisible) ??
      definitions
        .filter((_, i) => definitions.length <= 8 || i < 7)
        .map((c) => c.id!)),
    ...(definitions.some((c) => c.id === "actions") ? ["actions"] : []),
  ];
  const settings = resolveTableSettings(
    descriptors,
    preferences.stored,
    initialVisible,
  );
  if (!preferences.stored) settings.wrap = defaultWrap;
  for (const column of descriptors)
    if (
      column.id.startsWith("cf_") &&
      preferences.stored?.visible?.[column.id] === undefined &&
      !initialVisible.includes(column.id)
    )
      settings.visible[column.id] = false;
  const density = settings.density ?? preferences.globalDensity;
  const pinnedAction = settings.pinned.actions
    ? definitions.find(
        (column) => column.id === "actions" || column.meta?.actions,
      )?.id
    : undefined;
  const pinnedSelection =
    settings.pinned.first &&
    definitions.some((column) => column.id === "select")
      ? "select"
      : undefined;
  const displayOrder = settings.order.filter(
    (id) => id !== pinnedAction && id !== pinnedSelection,
  );
  if (pinnedSelection) displayOrder.unshift(pinnedSelection);
  if (pinnedAction) displayOrder.push(pinnedAction);
  const rowKeys = useMemo(() => tableRowKeys(data), [data]);
  const table = useReactTable({
    data,
    columns: definitions,
    getRowId: (_row, index) => rowKeys[index],
    defaultColumn: {
      size: 120,
      minSize: 48,
      maxSize: 1200,
      sortDescFirst: false,
      cell: (info) => {
        const value = info.getValue();
        return typeof value === "number" ? (
          new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 })
            .format(value)
            .replace(/-/g, "−")
        ) : value == null ? (
          <span className="muted">{msg("net_dannyh")}</span>
        ) : (
          String(value)
        );
      },
    },
    state: {
      sorting,
      columnVisibility: settings.visible,
      columnOrder: displayOrder,
      columnSizing: settings.widths,
    },
    onSortingChange: setSorting,
    manualSorting,
    columnResizeMode: "onEnd",
    onColumnSizingChange: (updater) => {
      const widths =
        typeof updater === "function" ? updater(settings.widths) : updater;
      preferences.save({
        ...settings,
        widths: Object.fromEntries(
          Object.entries(widths).map(([id, width]) => [id, clampWidth(width)]),
        ),
      });
    },
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });
  const ref = useRef<HTMLDivElement>(null);
  const visibleColumns = table.getVisibleLeafColumns();
  const groups: { label: string; span: number }[] = [];
  if (columnGroups && visibleColumns.length) {
    for (const column of visibleColumns) {
      const label = columnGroups[column.id] || "";
      const previous = groups.at(-1);
      if (previous && previous.label === label) previous.span++;
      else groups.push({ label, span: 1 });
    }
  }
  const modelRows = table.getRowModel().rows;
  const visibleColumnKey = JSON.stringify(
    visibleColumns.map((column) => column.id),
  );
  const rows = useMemo(() => {
    const ids = JSON.parse(visibleColumnKey) as string[];
    const filtered = modelRows.filter(
      (row) =>
        !search ||
        ids.some((id) =>
          String(row.getValue(id) ?? "")
            .toLocaleLowerCase("ru")
            .includes(search.toLocaleLowerCase("ru")),
        ),
    );
    return groupBy && ids.includes(groupBy)
      ? [...filtered].sort((a, b) =>
          String(a.getValue(groupBy) ?? "").localeCompare(
            String(b.getValue(groupBy) ?? ""),
            "ru",
          ),
        )
      : filtered;
  }, [modelRows, search, visibleColumnKey, groupBy]);
  const itemKey = useCallback((index: number) => rows[index].id, [rows]);
  const kinds = new Map<string, ColumnKind | "select">(
    visibleColumns.map((column) => [
      column.id,
      column.id === "select"
        ? "select"
        : columnKind(
            column.columnDef,
            column.id,
            descriptors.find((c) => c.id === column.id)?.label,
            sampleOf(rows, column.id),
          ),
    ]),
  );
  const kindOf = (id: string) => kinds.get(id) ?? "text";
  const minColumnWidth = (id: string) => definitions.find((column) => column.id === id)?.minSize;
  // Virtual tables keep a fixed layout: saved width, then the column's own size, then the kind's.
  const fixedWidth = (id: string) => {
    const minimum = minColumnWidth(id);
    if (settings.widths[id]) return Math.max(settings.widths[id], minimum ?? 0);
    if (id === "select") return 48;
    // 120 is the shared default, not a width the screen asked for.
    const size = definitions.find((c) => c.id === id)?.size;
    const own = size && size !== 120 ? size : undefined;
    const kind = kindOf(id);
    const width = own ?? (kind === "select" ? 48 : KIND_WIDTH[kind]);
    return width === undefined ? minimum : Math.max(width, minimum ?? 0);
  };
  const estimate =
    (density === "compact" ? 40 : density === "spacious" ? 64 : 48) +
    (settings.wrap === 2 ? 20 : 0);
  const window = useVirtualizer({
    count: virtual ? rows.length : 0,
    getScrollElement: () => ref.current,
    estimateSize: () => estimate,
    getItemKey: itemKey,
    overscan: 8,
  });
  const sizingKey = JSON.stringify(settings.widths);
  const viewportWidth = window.scrollRect?.width ?? 0;
  useEffect(() => {
    if (virtual) window.measure();
  }, [
    virtual,
    window,
    density,
    settings.wrap,
    sizingKey,
    visibleColumnKey,
    viewportWidth,
  ]);
  const actionId = visibleColumns.find(
    (c) => c.id === "actions" || c.columnDef.meta?.actions,
  )?.id;
  // Pin the first data column after a selection checkbox, so the product stays identifiable.
  const firstId = visibleColumns.find(
    (c) => c.id !== "select" && c.id !== actionId,
  )?.id;
  function pinned(id: string): CSSProperties | undefined {
    if (id === actionId && settings.pinned.actions)
      return { position: "sticky", right: 0, zIndex: 2 };
    if ((id === firstId || id === "select") && settings.pinned.first)
      return {
        position: "sticky",
        left:
          id === "select"
            ? 0
            : (visibleColumns.find((c) => c.id === "select")?.getSize() ?? 0),
        zIndex: 1,
      };
  }
  function autoSize(id: string) {
    const col = table.getColumn(id);
    if (!col) return;
    const canvas = document.createElement("canvas"),
      ctx = canvas.getContext("2d");
    if (ctx) ctx.font = getComputedStyle(ref.current ?? document.body).font;
    const texts = [
      descriptors.find((c) => c.id === id)?.label ?? id,
      ...rows
        .map((row) => row.getValue(id))
        .filter(
          (value) => typeof value === "string" || typeof value === "number",
        )
        .map(String),
      ...Array.from(
        ref.current?.querySelectorAll<HTMLElement>("[data-column]") ?? [],
      )
        .filter((cell) => cell.dataset.column === id)
        .map((cell) => cell.textContent ?? ""),
    ];
    const width = clampWidth(
      Math.max(
        ...texts.map((text) => ctx?.measureText(text).width ?? text.length * 8),
      ) + 48,
    );
    preferences.save({
      ...settings,
      widths: { ...settings.widths, [id]: width },
    });
  }
  const downloadVisible = () => {
    const csv = tableCsv(
      visibleColumns.map(
        (c) => descriptors.find((d) => d.id === c.id)?.label ?? c.id,
      ),
      rows.map((row) => visibleColumns.map((c) => row.getValue(c.id))),
    );
    const url = URL.createObjectURL(
      new Blob([csv], { type: "text/csv;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = `${tableId}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };
  const toolbarNode = (
    <div className="data-table-toolbar">
      {toolbar}
      <label className="sr-only" htmlFor={`${tableId}-search`}>
        {t.search}: {caption}
      </label>
      <input
        id={`${tableId}-search`}
        className="input table-search"
        placeholder={t.search}
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      <Select
        label={q9.group}
        value={groupBy || "__none"}
        onChange={(groupBy) =>
          viewPrefs.save({ groupBy: groupBy === "__none" ? "" : groupBy })
        }
        options={[
          { value: "__none", label: q9.noGroup },
          ...descriptors
            .filter((c) => !["select", "actions"].includes(c.id))
            .map((c) => ({ value: c.id, label: c.label })),
        ]}
      />
      {exportable && (
        <>
          <Button type="button" size="compact" onClick={downloadVisible}>
            {t.export}
          </Button>
        </>
      )}
      <div className="data-table-view">
        <TableView
          columns={descriptors}
          settings={settings}
          update={(value: TableSettings) => preferences.save(value)}
          reset={() =>
            preferences.save({
              ...resolveTableSettings(descriptors, undefined, initialVisible),
              wrap: defaultWrap,
            })
          }
        />
      </div>
      {preferences.status === "error" && (
        <span role="alert">
          {t.failed}{" "}
          <Button type="button" size="compact" onClick={preferences.retry}>
            {t.retry}
          </Button>
        </span>
      )}
    </div>
  );
  const context = (item: T) =>
    actions?.(item) ??
    objectActions({
      open: () => onOpen?.(item),
      preview: () => onOpen?.(item),
    });
  const hasActions = Boolean(actions || onOpen);
  const wrapper = (children: ReactNode) => (
    <BlockMenu
      title={caption}
      kind="table"
      download={exportable ? downloadVisible : undefined}
    >
      <section
        className="data-table"
        data-table-id={tableId}
        data-table-density={density}
        data-table-wrap={settings.wrap}
        data-table-wide={wide || undefined}
      >
        {toolbarNode}
        {children}
      </section>
    </BlockMenu>
  );
  if (!rows.length && !data.length && emptyState) return wrapper(emptyState);
  if (!rows.length)
    return wrapper(
      <EmptyState
        title={msg("nichego_ne_naideno")}
        reason={msg("poprobuite_izmenit_filtry_ili_poiskovyi_zapros")}
      />,
    );
  if (phone)
    return wrapper(
      <>
      <div className="data-cards" role="list" aria-label={caption}>
        {rows.slice(0, cardCount).map((row) => {
          const card = (
            <div
              className="data-card"
              role="listitem"
              data-interaction-row
              tabIndex={onOpen ? 0 : undefined}
              onKeyDown={(e) => {
                if (e.key === "Enter" && e.target === e.currentTarget)
                  onOpen?.(row.original);
              }}
              onClick={(e) => {
                if (
                  onOpen &&
                  !openOnDoubleClick &&
                  !(e.target as Element).closest(
                    "button,a,input,select,textarea,[role=checkbox],[role=combobox]",
                  )
                )
                  onOpen(row.original);
              }}
              onDoubleClick={() => {
                if (openOnDoubleClick) onOpen?.(row.original);
              }}
            >
              <dl>
                {row.getVisibleCells().map((cell) => (
                  <div
                    key={cell.id}
                    className={kindClasses(kindOf(cell.column.id))}
                  >
                    <dt>
                      {descriptors.find((c) => c.id === cell.column.id)?.label}
                    </dt>
                    <dd>
                      {flexRender(
                        cell.column.columnDef.cell,
                        cell.getContext(),
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          );
          return hasActions ? (
            <ContextMenu
              key={row.id}
              label={caption}
              actions={context(row.original)}
            >
              {card}
            </ContextMenu>
          ) : (
            <div key={row.id}>{card}</div>
          );
        })}
      </div>
      {rows.length > cardCount && (
        <Button
          type="button"
          className="data-cards-more"
          onClick={() => setCardCount((count) => count + CARD_PAGE * 2)}
        >
          {t.more(rows.length - cardCount)}
        </Button>
      )}
      </>,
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
export function Kanban<T>({
  items,
  columns,
  groupBy,
  render,
  onMove,
  count,
}: {
  items: T[];
  columns: string[];
  groupBy: (item: T) => string;
  render: (item: T) => ReactNode;
  count?: (column: string, loaded: number) => ReactNode;
  onMove?: (item: T, column: string) => void;
}) {
  return (
    <div className="kanban">
      {columns.map((col) => (
        <section key={col} className="kanban-column">
          <div className="row-between">
            <h3>{col}</h3>
            {count ? count(col, items.filter((i) => groupBy(i) === col).length)
              : <Badge>{items.filter((i) => groupBy(i) === col).length}</Badge>}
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

export function DataTable<T>({
  serverCustomFilters = false,
  ...props
}: ComponentProps<typeof BaseDataTable<T>> & { serverCustomFilters?: boolean }) {
  const client = useContext(QueryClientContext),
    entity = entityForTable(props.tableId ?? "");
  return client && entity ? (
    <CustomRegistryTable {...props} entity={entity} serverCustomFilters={serverCustomFilters} />
  ) : (
    <BaseDataTable {...props} />
  );
}
function CustomRegistryTable<T>({
  entity,
  serverCustomFilters,
  ...props
}: ComponentProps<typeof BaseDataTable<T>> & { entity: Entity; serverCustomFilters: boolean }) {
  const fields = useCustomFields(entity),
    values = useCustomValues(
      entity,
      props.data.map(objectId),
      !!fields.data?.items.length,
    ),
    prefs = useRegistryTableState(props.tableId!);
  const filters = prefs.state.customFilters ?? [];
  const columns: ColumnDef<T>[] = [
    ...props.columns,
    ...(fields.data?.items ?? []).map((field) => ({
      id: `cf_${field.key}`,
      header: field.label,
      size: 160,
      meta: { numeric: field.type === "number" },
      accessorFn: (row: T) => {
        const value = values.items[objectId(row)]?.[field.key]?.value;
        return field.type === "number" && value != null ? Number(value) : value;
      },
      cell: ({ row }: { row: { original: T } }) => (
        <CustomFieldValue
          field={field}
          entry={values.items[objectId(row.original)]?.[field.key]}
        />
      ),
    })),
  ];
  const data = serverCustomFilters ? props.data : props.data.filter((row) =>
    matchesCustomFilters(
      values.items[objectId(row)] ?? {},
      fields.data?.items ?? [],
      filters,
    ),
  );
  return (
    <BaseDataTable
      {...props}
      data={data}
      columns={columns}
      defaultVisible={
        props.defaultVisible ??
        props.columns
          .slice(0, 7)
          .map(
            (column, index) =>
              column.id ??
              ("accessorKey" in column
                ? String(column.accessorKey)
                : typeof column.header === "string"
                  ? column.header
                  : `column-${index}`),
          )
      }
      toolbar={
        <>
          {props.toolbar}
          <CustomFieldFilters
            fields={fields.data?.items ?? []}
            filters={filters}
            serverFiltered={serverCustomFilters}
            change={(customFilters) => prefs.save({ customFilters })}
          />
          {(fields.error || values.error) && (
            <span role="alert">{(fields.error || values.error)?.message}</span>
          )}
          {values.pending && <span role="status">{q9.pending}</span>}
        </>
      }
    />
  );
}
