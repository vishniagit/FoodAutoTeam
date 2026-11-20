import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionLabel } from "../../explain/AttentionLabel";
import type { ExplainRequest } from "../../explain/model";
import { FormSection } from "../../ui/primitives";
import { useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Button, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import {
  choices,
  display,
  editable,
  editText,
  parseCell,
  type Column,
  type Edit,
  type Row,
} from "./model";
import type { GridEntry } from "./adaptive";
import { t } from "./copy";
import { u22 } from "../../i18n/u22";
import { t24 } from "../../i18n/t24";
import { AiShimmer } from "../../ui/AiProgress";
export default function RowCards({
  entries,
  columns,
  list,
  writable,
  write,
  more,
  loadMore,
  toggleGroup,
  collapsed,
  select,
  selected,
  pending,
  explainGroup,
}: {
  entries: GridEntry[];
  explainGroup?: (key: string) => ExplainRequest;
  columns: Column[];
  list: boolean;
  writable: boolean;
  write: (edits: Edit[]) => void;
  more: boolean;
  loadMore: () => void;
  toggleGroup: (key: string) => void;
  collapsed: string[];
  select: (ids: string[]) => void;
  selected: string[];
  /** U22: "row:column" → run status of cells the AI is filling. */
  pending?: Map<string, string>;
}) {
  const region = useRef<HTMLDivElement>(null);
  const [cell, setCell] = useState<{ row: Row; column: Column } | null>(null);
  const virtual = useVirtualizer({
    count: entries.length + (more ? 1 : 0),
    getScrollElement: () => region.current,
    estimateSize: () => (list ? 100 : 220),
    overscan: 4,
    getItemKey: (index) => {
      const entry = entries[index];
      return entry ? ("row" in entry ? entry.row.id : entry.group.key) : "more";
    },
  });
  return (
    <>
      <div
        className={`p26-row-cards ${list ? "is-list" : ""}`}
        ref={region}
        role="region"
        aria-label={list ? t.list : t.cards}
      >
        <div
          className="p26-virtual-space"
          style={{ height: virtual.getTotalSize() }}
        >
          {virtual.getVirtualItems().map((item) => {
            const entry = entries[item.index];
            return (
              <div
                className="p26-virtual-item"
                key={item.key}
                data-index={item.index}
                ref={virtual.measureElement}
                style={{ transform: `translateY(${item.start}px)` }}
              >
                {!entry ? (
                  <Button onClick={loadMore}>{t.more}</Button>
                ) : "group" in entry ? (
                  <div className="row">
                    <Button onClick={() => toggleGroup(entry.group.key)} aria-expanded={!collapsed.includes(entry.group.key)}>
                      {display({}, entry.group.value)}
                    </Button>
                    <ExplainValue request={explainGroup?.(entry.group.key)} attention={entry.group.attention}>
                      {entry.group.count}
                    </ExplainValue>
                  </div>
                ) : (
                  <article className="p26-row-card">
                    <AttentionLabel signal={entry.row.attention} />
                    <label className="p26-checkbox">
                      <input
                        type="checkbox"
                        checked={selected.includes(entry.row.id)}
                        aria-label={`${t.selected}: ${item.index + 1}`}
                        onChange={(e) =>
                          select(
                            e.target.checked
                              ? [...selected, entry.row.id]
                              : selected.filter((id) => id !== entry.row.id),
                          )
                        }
                      />
                      {item.index + 1}
                    </label>
                    {entry.row.gone_on && (
                      <span className="t24-stale" title={t24.goneHint(entry.row.gone_on.split("-").reverse().join("."))}>
                        {t24.gone}
                      </span>
                    )}
                    <dl>
                      {columns.map((column) => (
                        <div key={column.key}>
                          <dt>{column.title}</dt>
                          <dd>
                            <button
                              type="button"
                              onClick={() =>
                                setCell({ row: entry.row, column })
                              }
                              title={entry.row.missing?.[column.key]}
                            >
                              {pending?.get(`${entry.row.id}:${column.id}`) ? (
                                pending.get(`${entry.row.id}:${column.id}`) === "deferred" ? (
                                  u22.ai.deferred
                                ) : (
                                  <AiShimmer />
                                )
                              ) : entry.row.stale?.includes(column.key) ? (
                                <>
                                  {display(column, entry.row.cells[column.key])}{" "}
                                  <span className="t24-stale" title={t24.staleHint}>{t24.stale}</span>
                                </>
                              ) : (
                                display(column, entry.row.cells[column.key])
                              )}
                            </button>
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </article>
                )}
              </div>
            );
          })}
        </div>
      </div>
      {cell && (
        <CellSheet
          key={`${cell.row.id}:${cell.column.key}`}
          row={cell.row}
          column={cell.column}
          writable={writable}
          write={write}
          close={() => setCell(null)}
        />
      )}
    </>
  );
}
function CellSheet({
  row,
  column,
  writable,
  write,
  close,
}: {
  row: Row;
  column: Column;
  writable: boolean;
  write: (edits: Edit[]) => void;
  close: () => void;
}) {
  const [value, setValue] = useState(editText(column, row.cells[column.key])),
    [error, setError] = useState("");
  const enabled = writable && editable(column);
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
      title={column.title}
      description={enabled ? t.editCell : t.readonly}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          try {
            write([
              {
                row_id: row.id,
                key: column.key,
                value: parseCell(column, value),
              },
            ]);
            close();
          } catch (error) {
            setError(error instanceof Error ? error.message : t.inputError);
          }
        }}
      >
        <FormSection>
          {column.type === "date" ? (
            <PeriodPicker
              label={t.editCell}
              mode="date"
              value={
                /^\d{4}-/.test(value)
                  ? value
                  : value.split(".").reverse().join("-")
              }
              onChange={setValue}
              disabled={!enabled}
            />
          ) : column.type === "select" || column.type === "multiselect" ? (
            <label className="field">
              <span>{t.editCell}</span>
              <select
                disabled={!enabled}
                aria-label={t.editCell}
                multiple={column.type === "multiselect"}
                value={
                  column.type === "multiselect" ? value.split(", ") : value
                }
                onChange={(e) =>
                  setValue(
                    Array.from(e.target.selectedOptions)
                      .map((o) => o.value)
                      .join(", "),
                  )
                }
              >
                <option value="">{t.noValue}</option>
                {choices(column).map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
          ) : column.type === "checkbox" ? (
            <label className="p26-checkbox">
              <input
                type="checkbox"
                disabled={!enabled}
                checked={value === "true"}
                onChange={(e) => setValue(String(e.target.checked))}
              />
              {t.editCell}
            </label>
          ) : (
            <Input
              label={t.editCell}
              value={value}
              disabled={!enabled}
              onChange={(e) => setValue(e.target.value)}
            />
          )}
          {error && <p role="alert">{error}</p>}
          {row.missing?.[column.key] && (
            <p className="muted">{row.missing[column.key]}</p>
          )}
          {enabled && <Button variant="primary">{t.save}</Button>}
        </FormSection>
      </form>
    </Dialog>
  );
}
