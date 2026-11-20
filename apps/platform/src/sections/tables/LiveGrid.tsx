import { explainCopy } from "../../explain/copy";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import DataEditor, {
  CompactSelection,
  GridCellKind,
  type GridCell,
  type GridSelection,
  type Item,
  type ProvideEditorCallback,
  type TextCell,
  type Theme,
} from "@glideapps/glide-data-grid";
import "@glideapps/glide-data-grid/dist/index.css";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { canvasColor } from "../../ui/canvas-color";
import PeriodPicker from "../../ui/PeriodPicker";
import {
  contentWidth,
  fitWidths,
  rowHeight,
  gridHeight,
  availableGridHeight,
  type GridEntry,
  type Layout,
  type Summary,
} from "./adaptive";
import { t } from "./copy";
import { u22 } from "../../i18n/u22";
import { t24 } from "../../i18n/t24";
import {
  choices,
  display,
  editable,
  editText,
  parseCell,
  type Column,
  type Edit,
  type Row,
  type Run,
  valueType,
} from "./model";
import { response } from "./shared";
// Canvas color conversion allocates a readback context. Reuse token values
// across mounts and resizes, so opening a cached 10k-row view stays cheap.
const colorCache = new Map<string, string>();
function tokenColor(value: string): string {
  const known = colorCache.get(value);
  if (known) return known;
  const color = canvasColor(value);
  colorCache.set(value, color);
  return color;
}
type TypedCell = TextCell & { column: Column };
const editor: ProvideEditorCallback<GridCell> = (cell) => {
  if (cell.kind !== GridCellKind.Text || !("column" in cell)) return undefined;
  const column = (cell as TypedCell).column;
  return {
    editor: function CellEditor({ value, onChange, onFinishedEditing }) {
      if (value.kind !== GridCellKind.Text) return null;
      const change = (text: string) =>
        onChange({ ...value, data: text, displayData: text });
      return (
        <div className="p89-editor">
          {column.type === "date" ? (
            <PeriodPicker
              mode="date"
              label={t.editCell}
              value={
                /^\d{4}-/.test(value.data)
                  ? value.data
                  : value.data.split(".").reverse().join("-")
              }
              onChange={change}
            />
          ) : column.type === "select" || column.type === "multiselect" ? (
            <label className="field">
              <span>{t.editCell}</span>
              <select
                aria-label={t.editCell}
                autoFocus
                multiple={column.type === "multiselect"}
                value={
                  column.type === "multiselect"
                    ? value.data.split(", ")
                    : value.data
                }
                onChange={(e) => {
                  const text =
                    column.type === "multiselect"
                      ? Array.from(e.target.selectedOptions)
                          .map((o) => o.value)
                          .join(", ")
                      : e.target.value;
                  if (column.type === "select")
                    onFinishedEditing(
                      { ...value, data: text, displayData: text },
                      [0, 0],
                    );
                  else change(text);
                }}
              >
                <option value="">{t.noValue}</option>
                {choices(column).map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
          ) : column.type === "link" &&
            ["product", "sku"].includes(String(column.config?.target)) ? (
            <ProductEditor value={value.data} change={change} />
          ) : (
            <label className="field">
              <span>{t.editCell}</span>
              <input
                aria-label={t.editCell}
                autoFocus
                value={value.data}
                inputMode={
                  ["money", "number", "percent"].includes(column.type ?? "")
                    ? "decimal"
                    : "text"
                }
                onChange={(e) => change(e.target.value)}
              />
            </label>
          )}
        </div>
      );
    },
  };
};
function ProductEditor({
  value,
  change,
}: {
  value: string;
  change: (value: string) => void;
}) {
  const [search, setSearch] = useState("");
  const query = useQuery({
    queryKey: ["platform", "tables", "product-search", search],
    queryFn: () =>
      response(api.GET("/v3/search", { params: { query: { q: search } } })),
    enabled: search.length >= 2,
  });
  return (
    <div className="stack">
      <label className="field">
        <span>{t.productSearch}</span>
        <input
          aria-label={t.productSearch}
          autoFocus
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </label>
      <label className="field">
        <span>{t.chooseProduct}</span>
        <select
          aria-label={t.chooseProduct}
          value={value}
          onChange={(e) => change(e.target.value)}
        >
          <option value="">{t.noValue}</option>
          {value && <option value={value}>{value}</option>}
          {query.data?.items
            .filter((v) => v.kind === "product" && v.id !== value)
            .map((v) => (
              <option value={v.id} key={v.id}>
                {v.title}
              </option>
            ))}
        </select>
      </label>
    </div>
  );
}
export default function LiveGrid({
  columns,
  rows,
  writable,
  write,
  more,
  loadMore,
  selection,
  setSelection,
  inspect,
  resize,
  runs,
  name,
  fill = false,
  entries,
  layout,
  summary,
  toggleGroup,
  explainAggregate,
  autoSize,
  widths,
  reorder,
  remove,
}: {
  entries: GridEntry[];
  layout: Required<Layout>;
  summary?: Summary;
  toggleGroup: (key: string) => void;
  explainAggregate?: (column?: string, groupKey?: string) => void;
  autoSize: number;
  widths: (value: Record<string, number>) => void;
  reorder: (keys: string[]) => void;
  remove?: (row: Row) => void;
  columns: Column[];
  rows: Row[];
  writable: boolean;
  write: (edits: Edit[]) => void;
  more: boolean;
  loadMore: () => void;
  selection: string[];
  setSelection: (rows: string[]) => void;
  inspect: (row: Row, column: Column) => void;
  resize: (column: Column, width: number) => void;
  runs: Run[];
  /** Table name for the grid's accessible label. */
  name?: string;
  /** Fullscreen: fill the workspace instead of sizing to the rows. */
  fill?: boolean;
}) {
  const [contextId, setContextId] = useState<string | null>();
  const [menuOpen, setMenuOpen] = useState(false);
  const contextRow = entries.find(
    (entry) =>
      "row" in entry && (contextId === undefined || entry.row.id === contextId),
  );
  const row = contextRow && "row" in contextRow ? contextRow.row : undefined;
  const [themeRevision, refreshTheme] = useState(0);
  const region = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 1, height: 1 });
  const visible = useRef({ y: 0, height: 30 });
  const widthsCallback = useRef(widths);
  const currentColumns = useRef(columns);
  const currentRows = useRef(rows);
  useLayoutEffect(() => {
    widthsCallback.current = widths;
    currentColumns.current = columns;
    currentRows.current = rows;
  });
  useLayoutEffect(() => {
    if (!region.current) return;
    setSize({
      width: Math.max(1, region.current.clientWidth),
      height: Math.max(1, region.current.clientHeight),
    });
    const observer = new ResizeObserver(([entry]) => {
      const next = {
        width: Math.max(1, Math.floor(entry.contentRect.width)),
        height: Math.max(1, Math.floor(entry.contentRect.height)),
      };
      setSize((old) =>
        old.width === next.width && old.height === next.height ? old : next,
      );
    });
    observer.observe(region.current);
    return () => observer.disconnect();
  }, []);
  const scale = layout.zoom / 100;
  const gridRowHeight = Math.max(
    48,
    rowHeight(
      layout.row_density,
      document.documentElement.dataset.density ?? "comfort",
      layout.zoom,
    ),
  );
  const gridHeaderHeight = Math.max(48, Math.round(40 * scale));
  const [viewportHeight, setViewportHeight] = useState(() => window.innerHeight);
  useEffect(() => {
    const resize = () => setViewportHeight(window.innerHeight);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  const ownHeight = gridHeight({
    rows: entries.length + (more ? 1 : 0) + (layout.summary !== "none" ? 1 : 0),
    rowHeight: gridRowHeight,
    headerHeight: gridHeaderHeight,
    available: availableGridHeight(viewportHeight, viewportHeight < 600 ? 120 : 200),
  });
  const markerWidth = Math.max(56, Math.round(56 * scale));
  const fit = useMemo(
    () =>
      layout.width_mode === "fit"
        ? fitWidths(columns, (size.width - markerWidth - 16) / scale)
        : {},
    [columns, layout.width_mode, size.width, scale, markerWidth],
  );
  const gridColumns = useMemo(
    () =>
      columns.map((c) => ({
        id: c.key,
        title: c.title,
        width: Math.max(
          c.type === "checkbox" ? 56 : 0,
          Math.round((fit[c.key] ?? c.width ?? 160) * scale),
        ),
      })),
    [columns, fit, scale],
  );
  const fitFingerprint = JSON.stringify(fit);
  useEffect(() => {
    if (layout.width_mode === "fit" && Object.keys(fit).length)
      widthsCallback.current(fit);
    // Values, rather than object identity, prevent autosave/resize loops.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitFingerprint, layout.width_mode]);
  useEffect(() => {
    if (!autoSize) return;
    const canvas = document.createElement("canvas"),
      context = canvas.getContext("2d");
    if (!context) return;
    context.font = `${parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--density-text")) || 14}px Inter Variable`;
    const sample = currentRows.current.slice(
      visible.current.y,
      visible.current.y + Math.max(1, visible.current.height),
    );
    widthsCallback.current(
      Object.fromEntries(
        currentColumns.current.map((c) => [
          c.key,
          contentWidth(c, sample, (value) => context.measureText(value).width),
        ]),
      ),
    );
  }, [autoSize]);
  const [current, setCurrent] = useState<GridSelection>({
    columns: CompactSelection.empty(),
    rows: CompactSelection.empty(),
  });
  useEffect(() => {
    const observer = new MutationObserver(() => refreshTheme((v) => v + 1));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "data-density", "data-accent"],
    });
    let disposed = false;
    void document.fonts
      .load('400 14px "Inter Tabular"', "0123456789")
      .then(() => {
        if (!disposed) refreshTheme((v) => v + 1);
      });
    return () => {
      disposed = true;
      observer.disconnect();
    };
  }, []);
  const color = (key: string) =>
    tokenColor(
      getComputedStyle(document.documentElement).getPropertyValue(key).trim(),
    );
  const theme = useMemo(() => {
    // Token mutations happen outside React; this revision invalidates the palette.
    void themeRevision;
    const styles = getComputedStyle(document.documentElement);
    const color = (key: string) =>
      tokenColor(styles.getPropertyValue(key).trim());
    return {
      accentColor: color("--accent"),
      accentLight: color("--accent-soft"),
      textDark: color("--text"),
      textMedium: color("--muted"),
      textLight: color("--muted"),
      textHeader: color("--text"),
      bgCell: color("--surface"),
      bgCellMedium: color("--surface"),
      bgHeader: color("--sidebar"),
      bgHeaderHasFocus: color("--accent-soft"),
      bgHeaderHovered: color("--surface-hover"),
      borderColor: color("--border"),
      fontFamily: styles.getPropertyValue("--font").trim(),
      baseFontStyle: `${(parseFloat(styles.getPropertyValue("--density-text")) || 14) * scale}px`,
      headerFontStyle: `600 ${14 * scale}px`,
      checkboxMaxSize: 18,
      cellHorizontalPadding: 8,
      cellVerticalPadding: 8,
    } satisfies Partial<Theme>;
  }, [themeRevision, scale]);
  const suggestions = useMemo(
    () =>
      new Map(
        runs
          .filter((r) => r.status === "done")
          .map((r) => [`${r.row_id}:${r.column_id}`, r]),
      ),
    [runs],
  );
  // U22: cells the AI is filling show their state and pulse (canvas has no CSS shimmer).
  const pendingRuns = useMemo(
    () =>
      new Map(
        runs
          .filter((r) => ["queued", "running", "deferred"].includes(r.status))
          .map((r) => [`${r.row_id}:${r.column_id}`, r.status]),
      ),
    [runs],
  );
  const [pulse, setPulse] = useState(false);
  const animating = [...pendingRuns.values()].some((s) => s !== "deferred");
  useEffect(() => {
    if (!animating || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const timer = setInterval(() => setPulse((v) => !v), 700);
    return () => clearInterval(timer);
  }, [animating]);
  const getCellContent = ([x, y]: Item): GridCell => {
    const column = columns[x];
    const entry = entries[y];
    const total =
      y === entries.length + (more ? 1 : 0) && layout.summary !== "none";
    if (column && (total || (entry && "group" in entry))) {
      const group = entry && "group" in entry ? entry.group : undefined;
      const aggregate = (group?.columns ?? summary?.columns)?.[column.key];
      const operation = layout.summary === "none" ? "sum" : layout.summary;
      const raw = aggregate?.[operation];
      const formatted =
        raw == null
          ? "—"
          : operation === "count"
            ? String(raw)
            : display(column, raw);
      const heading = group
        ? `${layout.collapsed_groups.includes(group.key) ? "▸" : "▾"} ${display({}, group.value)} · ${group.count}`
        : `${operation === "sum" ? t.sum : operation === "avg" ? t.avg : t.count} · ${summary?.count ?? "—"}`;
      const value =
        x === 0
          ? aggregate
            ? `${heading} · ${formatted}`
            : heading
          : formatted;
      return {
        kind: GridCellKind.Text,
        data: value,
        displayData: value,
        allowOverlay: false,
        readonly: true,
        themeOverride: { bgCell: theme.bgHeader, textDark: theme.textDark },
        contentAlign: x === 0 ? "left" : "right",
      };
    }
    const row = entry && "row" in entry ? entry.row : undefined;
    if (!row || !column)
      return { kind: GridCellKind.Loading, allowOverlay: false };
    const value = row.cells[column.key];
    if (column.type === "checkbox")
      return {
        kind: GridCellKind.Boolean,
        data: typeof value === "boolean" ? value : null,
        allowOverlay: false,
        readonly: !writable,
      };
    const suggestion = suggestions.get(`${row.id}:${column.id}`);
    const pendingState = pendingRuns.get(`${row.id}:${column.id}`);
    const numeric = ["number", "money", "percent"].includes(valueType(column));
    if (pendingState)
      return {
        kind: GridCellKind.Text,
        data: editText(column, value),
        displayData:
          pendingState === "deferred"
            ? u22.ai.deferred
            : pendingState === "running"
              ? u22.ai.cellPending
              : u22.tables.cellQueued,
        allowOverlay: false,
        readonly: true,
        copyData: editText(column, value),
        contentAlign: "left",
        themeOverride: {
          textDark: color("--muted"),
          bgCell:
            pendingState === "deferred"
              ? color("--fill-tertiary")
              : pulse
                ? color("--accent-soft")
                : theme.bgCell,
        },
      } as TypedCell;
    // The grid's accessible table reads `data`: read-only cells carry the formatted
    // value (₽, groups, marketplace names); editable cells keep the edit text.
    const readOnlyCell = !writable || !editable(column);
    // T24: an accepted AI value whose input changed since — «устарело».
    const stale = !suggestion && !!row.stale?.includes(column.key);
    // The refreshing source no longer has this row: muted, the first column says so.
    const gone = !!row.gone_on;
    const goneMark = gone && x === 0 ? ` · ${t24.gone}` : "";
    const attentionMark = x === 0 && row.attention ? ` · ${explainCopy[row.attention.level]}` : "";
    return {
      kind: GridCellKind.Text,
      column,
      data: readOnlyCell ? display(column, value) : editText(column, value),
      displayData: suggestion
        ? `${t.done}: ${display(column, suggestion.output?.value)}`
        : stale
          ? `${display(column, value)} · ${t24.stale}${goneMark}`
          : `${display(column, value)}${goneMark}${attentionMark}`,
      allowWrapping: layout.wrap_columns.includes(column.key),
      allowOverlay: writable && editable(column),
      readonly: !writable || !editable(column),
      copyData: editText(column, value),
      contentAlign: numeric ? "right" : "left",
      themeOverride: {
        ...(numeric ? { fontFamily: "Inter Tabular, monospace" } : {}),
        ...(suggestion
          ? { bgCell: theme.accentLight }
          : stale
            ? { bgCell: color("--warning-soft") }
          : String(value).startsWith("#ОШИБКА")
            ? { textDark: color("--danger"), bgCell: color("--danger-soft") }
            : gone
              ? { textDark: color("--muted"), bgCell: color("--fill-tertiary") }
              : x === 0 && row.attention
                ? { bgCell: color(row.attention.level === "critical" ? "--danger-soft" : "--warning-soft") }
                : {}),
      },
    } as TypedCell;
  };
  function commit(edits: () => Edit[]) {
    if (!writable) return;
    try {
      write(edits());
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t.inputError);
    }
  }
  const onSelection = useCallback(
    (value: GridSelection) => {
      setCurrent(value);
      setSelection(
        value.rows
          .toArray()
          .map((index) => {
            const entry = entries[index];
            return entry && "row" in entry ? entry.row.id : undefined;
          })
          .filter((id): id is string => !!id),
      );
    },
    [entries, setSelection],
  );
  return (
    <ContextMenu
      label={row?.id ?? t.title}
      open={menuOpen}
      onOpenChange={setMenuOpen}
      actions={[
        ...objectActions({
          preview:
            row && columns[0] ? () => inspect(row, columns[0]) : undefined,
          edit:
            writable && row && columns[0]
              ? () => inspect(row, columns[0])
              : undefined,
          code: row ? JSON.stringify(row.cells) : undefined,
          href: location.pathname + location.search,
        }),
        ...(writable && remove && row
          ? [
              {
                id: "remove",
                label: t.deleteRows,
                danger: true,
                run: () => remove(row),
              },
            ]
          : []),
      ]}
    >
      <div
        className="p89-grid"
        onContextMenu={(event) => event.preventDefault()}
      >
        <ContextMenuButton />
        <div
          ref={region}
          className="canvas-grid"
          role="region"
          aria-label={name ? `${t.title}: ${name}` : t.title}
          style={fill ? undefined : { height: ownHeight }}
          data-rows={entries.length + (more ? 1 : 0)}
          data-row-height={gridRowHeight}
          data-header-height={gridHeaderHeight}
        >
          {size.width > 1 && (
            <DataEditor
              width={size.width}
              height={fill && size.height > 1 ? size.height : ownHeight}
              columns={gridColumns}
              rows={
                entries.length +
                (more ? 1 : 0) +
                (layout.summary !== "none" ? 1 : 0)
              }
              getCellContent={getCellContent}
              theme={theme}
              rowHeight={gridRowHeight}
              headerHeight={gridHeaderHeight}
              freezeColumns={Math.min(layout.freeze_columns, columns.length)}
              freezeTrailingRows={layout.summary !== "none" ? 1 : 0}
              rowMarkerWidth={markerWidth}
              rowMarkers="both"
              gridSelection={{
                ...current,
                rows: CompactSelection.fromArray(
                  entries.flatMap((e, i) =>
                    "row" in e && selection.includes(e.row.id) ? [i] : [],
                  ),
                ),
              }}
              onGridSelectionChange={onSelection}
              onCellContextMenu={([, y], event) => {
                event.preventDefault();
                const entry = entries[y];
                if (entry && "row" in entry) {
                  setContextId(entry.row.id);
                  setMenuOpen(true);
                }
              }}
              provideEditor={editor}
              getCellsForSelection
              onCellsEdited={(values) => {
                commit(() =>
                  values.flatMap(({ location: [x, y], value }) => {
                    const col = columns[x],
                      entry = entries[y],
                      row = entry && "row" in entry ? entry.row : undefined;
                    if (!row || !col || !editable(col)) return [];
                    return [
                      {
                        row_id: row.id,
                        key: col.key,
                        value: parseCell(
                          col,
                          "data" in value ? value.data : null,
                        ),
                      },
                    ];
                  }),
                );
                return true;
              }}
              onPaste={(target, values) => {
                commit(() => {
                  const edits: Edit[] = [];
                  values.forEach((part, dy) =>
                    part.forEach((value, dx) => {
                      const entry = entries[target[1] + dy],
                        col = columns[target[0] + dx];
                      if (entry && "row" in entry && col && editable(col))
                        edits.push({
                          row_id: entry.row.id,
                          key: col.key,
                          value: parseCell(col, value),
                        });
                    }),
                  );
                  if (edits.length > 2000) throw new Error(t.blockLimit);
                  return edits;
                });
                return false;
              }}
              keybindings={{ downFill: true, rightFill: true }}
              fillHandle={writable}
              onVisibleRegionChanged={(range) => {
                visible.current = range;
                if (more && range.y + range.height >= entries.length - 20)
                  loadMore();
              }}
              onCellClicked={([x, y], event) => {
                const entry = entries[y];
                setContextId(entry && "row" in entry ? entry.row.id : null);
                const column = columns[x];
                // Glide draws an 18px boolean but only hits that same square.
                // Keep the drawing and use a centred 32px target through the
                // existing versioned write path, with no second native toggle.
                if (
                  entry &&
                  "row" in entry &&
                  column?.type === "checkbox" &&
                  writable &&
                  editable(column) &&
                  event.button === 0 &&
                  Math.abs(
                    event.localEventX - Math.floor(event.bounds.width / 2),
                  ) <= 16 &&
                  Math.abs(
                    event.localEventY - Math.floor(event.bounds.height / 2),
                  ) <= 16
                ) {
                  event.preventDefault();
                  commit(() => [
                    {
                      row_id: entry.row.id,
                      key: column.key,
                      value: entry.row.cells[column.key] !== true,
                    },
                  ]);
                  return;
                }
                if (entry && "group" in entry) {
                  if (x > 0 && column && entry.group.columns[column.key]?.count) explainAggregate?.(column.key, entry.group.key);
                  else toggleGroup(entry.group.key);
                } else if (entry && "row" in entry && column) {
                  inspect(entry.row, column);
                } else if (y === entries.length + (more ? 1 : 0) && layout.summary !== "none") {
                  if (column && summary?.columns[column.key]?.count) explainAggregate?.(column.key);
                  else if (x === 0) explainAggregate?.();
                }
              }}
              onColumnResize={(_, width, index) => {
                if (columns[index])
                  resize(
                    columns[index],
                    Math.max(
                      columns[index].type === "checkbox"
                        ? Math.ceil(56 / scale)
                        : 40,
                      Math.min(2000, Math.round(width / scale)),
                    ),
                  );
              }}
              onColumnMoved={(start, end) => {
                const order = columns.map((c) => c.key),
                  [key] = order.splice(start, 1);
                order.splice(end, 0, key);
                reorder(order);
              }}
              minColumnWidth={Math.round(40 * scale)}
              maxColumnWidth={Math.round(2000 * scale)}
              maxColumnAutoWidth={Math.round(600 * scale)}
              smoothScrollY
              onItemHovered={(event) => {
                if (!region.current) return;
                const [x, y] = event.location;
                const col = columns[x],
                  entry = entries[y],
                  row = entry && "row" in entry ? entry.row : undefined;
                region.current.title =
                  event.kind === "cell" && col && row
                    ? (row.missing?.[col.key] ??
                      (row.cells[col.key] == null
                        ? t.empty
                        : String(row.cells[col.key])))
                    : "";
              }}
            />
          )}
        </div>
        <p className="small muted">{t.instructions}</p>
      </div>
    </ContextMenu>
  );
}
