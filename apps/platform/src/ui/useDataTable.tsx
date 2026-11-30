import { BlockMenu } from "./BlockMenu";
import { msg } from "../i18n/ru";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type HTMLAttributes, type ReactNode, type ReactElement } from "react";
import { getCoreRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Button } from "./primitives";
import { ContextMenuButton, objectActions, type ContextAction } from "./ContextMenu";
import { p24 } from "../i18n/p24";
import { columnKind, type ColumnKind } from "./table-meta";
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
import { q9 } from "../i18n/q9";
import { Select } from "./primitives";
import { tableCopy as t } from "./table-copy";
import { type DataRowProps } from "./data";

const VIRTUAL_MIN_ROWS = 200;

const EMPTY_SORTING: SortingState = [];

/** V25: a column's sample value; display columns without an accessor fall back to the row object's field. */
function sampleOf<T>(rows: { getValue: (id: string) => unknown; original: T }[], id: string) {
  for (const row of rows) {
    const value = row.getValue(id) ?? (row.original as Record<string, unknown> | null)?.[id];
    if (value != null) return value;
  }
  return undefined;
}

// Fixed-layout (virtual) tables need a width per fitted kind; text kinds share the rest.
const KIND_WIDTH: Partial<Record<ColumnKind, number>> = {
  number: 104,
  money: 136,
  percent: 88,
  date: 112,
  code: 148,
  actions: 168,
};

export const KIND_MIN: Partial<Record<ColumnKind, number>> = {
  text: 140,
  longtext: 260,
};

/** F21: room for the longest header word (≈9 px a letter plus cell padding), so headers never break inside a word. */
export function headingWordWidth(header: unknown) {
  if (typeof header !== "string") return 0;
  const longest = Math.max(0, ...header.split(/\s+/).map((word) => word.length));
  return longest * 9 + 24;
}

/** Phone cards: the first page, then «Показать ещё (N)». */
export const CARD_PAGE = 10;

export function useDataTable<T>({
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
  return {
    data,
    caption,
    onOpen,
    virtual,
    rowProps,
    renderRow,
    openOnDoubleClick,
    manualSorting,
    cellProps,
    emptyState,
    phone,
    cardCount,
    setCardCount,
    preferences,
    groupBy,
    descriptors,
    settings,
    table,
    ref,
    visibleColumns,
    groups,
    rows,
    kindOf,
    minColumnWidth,
    fixedWidth,
    window,
    pinned,
    autoSize,
    context,
    hasActions,
    wrapper,
  };
}
