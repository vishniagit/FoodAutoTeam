import { useCallback, useEffect, useRef, useState } from "react";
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
import { usePhone } from "../../ui/SidePanel";
import { t } from "./copy";
import {
  blockEdits,
  choices,
  display,
  editable,
  editText,
  parseCell,
  type Column,
  type Edit,
  type Row,
  type Run,
} from "./model";
import { response } from "./shared";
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
  remove,
}: {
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
  remove?: (row: Row) => void;
}) {
  const phone = usePhone();
  const [contextRow, setContextRow] = useState(0),
    [menuOpen, setMenuOpen] = useState(false);
  const row = rows[contextRow];
  const [, refreshTheme] = useState(0);
  const region = useRef<HTMLDivElement>(null);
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
  const styles = getComputedStyle(document.documentElement);
  const color = (key: string) =>
    canvasColor(styles.getPropertyValue(key).trim());
  const theme: Partial<Theme> = {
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
    fontFamily: "Inter Variable, sans-serif",
    baseFontStyle: styles.getPropertyValue("--density-text").trim(),
  };
  const suggestions = new Map(
    runs
      .filter((r) => r.status === "done")
      .map((r) => [`${r.row_id}:${r.column_id}`, r]),
  );
  const getCellContent = ([x, y]: Item): GridCell => {
    const row = rows[y],
      column = columns[x];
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
    const numeric = ["number", "money", "percent"].includes(
      String(column.type === "ai" ? column.config?.result_type : column.type),
    );
    return {
      kind: GridCellKind.Text,
      column,
      data: editText(column, value),
      displayData: suggestion
        ? `${t.done}: ${display(column, suggestion.output?.value)}`
        : display(column, value),
      allowOverlay: writable && editable(column),
      readonly: !writable || !editable(column),
      copyData: editText(column, value),
      contentAlign: numeric ? "right" : "left",
      themeOverride: {
        ...(numeric ? { fontFamily: "Inter Tabular, monospace" } : {}),
        ...(suggestion
          ? { bgCell: theme.accentLight }
          : String(value).startsWith("#ОШИБКА")
            ? { textDark: color("--danger"), bgCell: color("--danger-soft") }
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
          .map((index) => rows[index]?.id)
          .filter((id): id is string => !!id),
      );
    },
    [rows, setSelection],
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
        ...(remove && row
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
      <div className="p89-grid">
        <ContextMenuButton />
        <div
          ref={region}
          className="canvas-grid"
          role="region"
          aria-label={t.title}
        >
          <DataEditor
            width="100%"
            height={440}
            columns={columns.map((c) => ({
              id: c.key,
              title: c.title,
              width: c.width ?? 160,
            }))}
            rows={rows.length + (more ? 1 : 0)}
            getCellContent={getCellContent}
            theme={theme}
            rowHeight={
              phone ? 44 : parseFloat(styles.getPropertyValue("--row")) || 40
            }
            headerHeight={phone ? 44 : 40}
            freezeColumns={phone ? 1 : 0}
            rowMarkers="both"
            gridSelection={{
              ...current,
              rows: CompactSelection.fromArray(
                rows.flatMap((r, i) => (selection.includes(r.id) ? [i] : [])),
              ),
            }}
            onGridSelectionChange={onSelection}
            onCellContextMenu={([, y], event) => {
              event.preventDefault();
              if (rows[y]) {
                setContextRow(y);
                setMenuOpen(true);
              }
            }}
            provideEditor={editor}
            getCellsForSelection
            onCellsEdited={(values) => {
              commit(() =>
                values.flatMap(({ location: [x, y], value }) => {
                  const col = columns[x],
                    row = rows[y];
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
              commit(() => blockEdits(columns, rows, target, values));
              return false;
            }}
            keybindings={{ downFill: true, rightFill: true }}
            fillHandle={writable}
            onVisibleRegionChanged={(range) => {
              if (more && range.y + range.height >= rows.length - 20)
                loadMore();
            }}
            onCellClicked={([x, y]) => {
              setContextRow(y);
              if (rows[y] && columns[x]) inspect(rows[y], columns[x]);
            }}
            onColumnResize={(_, width, index) => {
              if (writable && columns[index])
                resize(columns[index], Math.round(width));
            }}
            smoothScrollY
            onItemHovered={(event) => {
              if (!region.current) return;
              const [x, y] = event.location;
              const col = columns[x],
                row = rows[y];
              region.current.title =
                event.kind === "cell" && col && row
                  ? (row.missing?.[col.key] ??
                    (row.cells[col.key] == null
                      ? t.empty
                      : String(row.cells[col.key])))
                  : "";
            }}
          />
        </div>
        <p className="small muted">{t.instructions}</p>
      </div>
    </ContextMenu>
  );
}
