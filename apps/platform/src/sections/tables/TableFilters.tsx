import { useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { Button, Input, Select } from "../../ui/primitives";
import { t } from "./copy";
import { parseCell, type Column, type Filter, type Sort, valueType } from "./model";
import { response } from "./shared";
import { useTableContent } from "./useTableContent";

export function renderTableFilters({
  table,
  id,
  action,
  viewsWritable,
  kind,
  viewName,
  filters,
  sorts,
  group,
  setViewName,
  setFilters,
  setSorts,
  setGroup,
  photo,
  setPhoto,
  advanced,
  setAdvanced,
  setSelected,
  view,
  options,
  chooseView,
  saveView,
}: Pick<ReturnType<typeof useTableContent>,
  "table" | "id" | "action" | "viewsWritable" | "kind" | "viewName" | "filters" | "sorts" | "group" | "setViewName" | "setFilters" | "setSorts" | "setGroup" | "photo" | "setPhoto" | "advanced" | "setAdvanced" | "setSelected" | "view" | "options" | "chooseView" | "saveView"
>) {
  return (
    <details
      className="p89-view-settings"
      onToggle={(e) => setAdvanced(e.currentTarget.open)}
    >
      <summary>{t.advanced}</summary>
      {advanced && (
        <>
          <div className="p89-controls">
            <Input
              label={t.viewName}
              value={viewName}
              onChange={(e) => setViewName(e.target.value)}
            />
            <Select
              label={t.group}
              value={group || "none"}
              onChange={(v) => setGroup(v === "none" ? "" : v)}
              options={[{ value: "none", label: t.noGroup }, ...options]}
            />
            {kind === "gallery" && (
              <Select
                label={t.photoColumn}
                value={photo || "none"}
                onChange={(v) => setPhoto(v === "none" ? "" : v)}
                options={[{ value: "none", label: t.noPhoto }, ...options]}
              />
            )}{" "}
            {viewsWritable && (
              <>
                <Button
                  disabled={action.busy || !viewName}
                  onClick={saveView}
                >
                  {t.saveView}
                </Button>
                {view && (
                  <Button
                    disabled={action.busy}
                    onClick={() =>
                      void action.run(
                        () =>
                          response(
                            api.DELETE(
                              "/v3/tables/{identity}/views/{view_id}",
                              {
                                params: {
                                  path: { identity: id, view_id: view.id },
                                },
                                body: { version: view.version },
                              },
                            ),
                          ),
                        () => chooseView(""),
                      )
                    }
                  >
                    {t.deleteView}
                  </Button>
                )}
              </>
            )}
          </div>
          <Filters
            columns={table.columns}
            filters={filters}
            sorts={sorts}
            change={(value) => {
              setFilters(value);
              setSelected([]);
            }}
            sort={(value) => {
              setSorts(value);
              setSelected([]);
            }}
          />
        </>
      )}
    </details>
  );
}

function Filters({
  columns,
  filters,
  sorts,
  change,
  sort,
}: {
  columns: Column[];
  filters: Filter[];
  sorts: Sort[];
  change: (value: Filter[]) => void;
  sort: (value: Sort[]) => void;
}) {
  const [key, setKey] = useState(""),
    [chosen, setOp] = useState<Filter["op"] | null>(null),
    [value, setValue] = useState("");
  const column = columns.find((c) => c.key === (key || columns[0]?.key));
  if (!column) return null;
  // «Содержит» works for text only; numbers, dates and choices start with «Равно».
  const op = chosen ?? (valueType(column) === "text" ? "contains" : "eq");
  return (
    <div className="stack">
      <div className="p89-controls">
        <Select
          label={t.filterColumn}
          value={column.key}
          onChange={(v) => {
            setKey(v);
            setOp(null);
          }}
          options={columns.map((c) => ({ value: c.key, label: c.title }))}
        />
        <Select
          label={t.filter}
          value={op ?? "contains"}
          onChange={(v) => setOp(v as Filter["op"])}
          options={Object.entries(t.ops).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <Input
          label={t.filterValue}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <Button
          disabled={filters.length >= 20}
          onClick={() => {
            try {
              change([
                ...filters,
                {
                  key: column.key,
                  op,
                  value:
                    op === "empty" || op === "not_empty"
                      ? null
                      : op === "in"
                        ? value
                            .split(",")
                            .map((v) => parseCell(column, v.trim()))
                        : parseCell(column, value),
                },
              ]);
            } catch (e) {
              toast.error(e instanceof Error ? e.message : t.inputError);
            }
          }}
        >
          {t.addFilter}
        </Button>
        <Button
          disabled={sorts.length >= 5}
          onClick={() =>
            sort([
              ...sorts.filter((s) => s.key !== column.key),
              { key: column.key, direction: "asc" },
            ])
          }
        >
          {t.sort}
        </Button>
        <Button
          onClick={() => {
            change([]);
            sort([]);
          }}
        >
          {t.reset}
        </Button>
      </div>
      <div className="p89-column-list">
        {filters.map((f, i) => (
          <Button
            key={i}
            size="compact"
            onClick={() => change(filters.filter((_, n) => n !== i))}
          >
            {columns.find((c) => c.key === f.key)?.title} ·{" "}
            {t.ops[f.op ?? "eq"]} {String(f.value ?? "")} ×
          </Button>
        ))}
        {sorts.map((s, i) => (
          <Button
            key={i}
            size="compact"
            onClick={() =>
              sort(
                sorts.map((old, n) =>
                  n === i
                    ? {
                        ...old,
                        direction: s.direction === "asc" ? "desc" : "asc",
                      }
                    : old,
                ),
              )
            }
          >
            {columns.find((c) => c.key === s.key)?.title} ·{" "}
            {s.direction === "asc" ? t.asc : t.desc}
          </Button>
        ))}
      </div>
    </div>
  );
}
