import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  GripVertical,
  Maximize,
  Minimize,
} from "lucide-react";
import { Button, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { orderedColumns, preset, type Draft, type Layout } from "./adaptive";
import type { Column } from "./model";
import { t } from "./copy";

export default function LayoutTools({
  columns,
  draft,
  layout,
  update,
  change,
  fullscreen,
  toggle,
  autoSize,
  narrow,
}: {
  columns: Column[];
  draft: Draft;
  layout: Required<Layout>;
  update: (patch: Partial<Draft>) => void;
  change: (patch: Partial<Layout>) => void;
  fullscreen: boolean;
  toggle: () => void;
  autoSize: () => void;
  narrow: boolean;
}) {
  const [open, setOpen] = useState(false),
    [search, setSearch] = useState("");
  const [drag, setDrag] = useState<string | null>(null);
  const ordered = orderedColumns(columns, layout.column_order);
  function move(key: string, target: string) {
    const order = ordered.map((c) => c.key).filter((k) => k !== key);
    order.splice(Math.max(0, order.indexOf(target)), 0, key);
    change({ column_order: order });
  }
  return (
    <>
      <div className="p26-layout-toolbar" role="group" aria-label={t.adapt}>
        <Button size="compact" onClick={() => change({ width_mode: "fit" })}>
          {t.fit}
        </Button>
        <Button size="compact" onClick={autoSize}>
          {t.contentWidth}
        </Button>
        <Button size="compact" onClick={() => setOpen(true)}>
          {t.columns}
        </Button>
        <Select
          label={t.preset}
          value="custom"
          onChange={(v) =>
            update(preset(v as "compact" | "full" | "print", columns, layout))
          }
          options={[
            { value: "custom", label: t.custom },
            { value: "compact", label: t.compactPreset },
            { value: "full", label: t.fullPreset },
            { value: "print", label: t.printPreset },
          ]}
        />
        {narrow && (
          <Select
            label={t.narrowView}
            value={layout.narrow_kind}
            onChange={(v) =>
              change({ narrow_kind: v as Layout["narrow_kind"] })
            }
            options={[
              { value: "cards", label: t.cards },
              { value: "list", label: t.list },
              { value: "grid", label: t.grid },
            ]}
          />
        )}
        <span className="grow" />
        <Button size="compact" onClick={toggle} aria-pressed={fullscreen}>
          {fullscreen ? <Minimize size={16} /> : <Maximize size={16} />}
          {fullscreen ? t.exitFullscreen : t.fullscreen}
        </Button>
      </div>
      {open && (
        <Dialog
          open
          onOpenChange={setOpen}
          title={t.adapt}
          description={t.autoSaveHint}
        >
          <div className="stack p26-layout-dialog">
            <div className="p89-controls">
              <Select
                label={t.rowDensity}
                value={layout.row_density}
                onChange={(v) =>
                  change({ row_density: v as Layout["row_density"] })
                }
                options={[
                  { value: "shell", label: t.shellDensity },
                  { value: "compact", label: t.compactRows },
                  { value: "normal", label: t.normalRows },
                  { value: "high", label: t.highRows },
                ]}
              />
              <Input
                label={t.freeze}
                type="number"
                min={0}
                max={columns.length}
                value={layout.freeze_columns}
                onChange={(e) =>
                  change({
                    freeze_columns: Math.max(
                      0,
                      Math.min(
                        columns.length,
                        Math.floor(Number(e.target.value)),
                      ),
                    ),
                  })
                }
              />
              <Select
                label={t.summary}
                value={layout.summary}
                onChange={(v) => change({ summary: v as Layout["summary"] })}
                options={[
                  { value: "none", label: t.noSummary },
                  { value: "sum", label: t.sum },
                  { value: "avg", label: t.avg },
                  { value: "count", label: t.count },
                ]}
              />
              <Input
                label={t.zoom}
                type="range"
                min={80}
                max={125}
                step={5}
                value={layout.zoom}
                onChange={(e) => change({ zoom: Number(e.target.value) })}
              />
              <output>{layout.zoom}%</output>
            </div>
            <Input
              label={t.columnSearch}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <div className="p26-column-actions">
              <Button
                size="compact"
                onClick={() => update({ hidden_columns: [] })}
              >
                {t.showAll}
              </Button>
              <Button
                size="compact"
                onClick={() =>
                  update({ hidden_columns: ordered.slice(6).map((c) => c.key) })
                }
              >
                {t.importantOnly}
              </Button>
            </div>
            <div className="p26-columns">
              {ordered
                .filter((c) =>
                  c.title
                    .toLocaleLowerCase("ru")
                    .includes(search.toLocaleLowerCase("ru")),
                )
                .map((column) => {
                  const index = ordered.indexOf(column);
                  return (
                    <div
                      className="p26-column"
                      key={column.key}
                      draggable
                      onDragStart={() => setDrag(column.key)}
                      onDragEnd={() => setDrag(null)}
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.preventDefault();
                        if (drag && drag !== column.key) move(drag, column.key);
                        setDrag(null);
                      }}
                    >
                      <GripVertical size={16} aria-hidden="true" />
                      <label className="p26-checkbox">
                        <input
                          type="checkbox"
                          checked={!draft.hidden_columns?.includes(column.key)}
                          onChange={(e) =>
                            update({
                              hidden_columns: e.target.checked
                                ? draft.hidden_columns?.filter(
                                    (key) => key !== column.key,
                                  )
                                : [...(draft.hidden_columns ?? []), column.key],
                            })
                          }
                        />
                        {column.title}
                      </label>
                      <label className="p26-checkbox">
                        <input
                          type="checkbox"
                          aria-label={`${t.wrap}: ${column.title}`}
                          checked={layout.wrap_columns.includes(column.key)}
                          onChange={(e) =>
                            change({
                              wrap_columns: e.target.checked
                                ? [...layout.wrap_columns, column.key]
                                : layout.wrap_columns.filter(
                                    (key) => key !== column.key,
                                  ),
                            })
                          }
                        />
                        {t.wrap}
                      </label>
                      <Button
                        size="compact"
                        aria-label={`${t.moveUp}: ${column.title}`}
                        disabled={index === 0}
                        onClick={() => move(column.key, ordered[index - 1].key)}
                      >
                        <ArrowUp size={16} />
                      </Button>
                      <Button
                        size="compact"
                        aria-label={`${t.moveDown}: ${column.title}`}
                        disabled={index === ordered.length - 1}
                        onClick={() => move(ordered[index + 1].key, column.key)}
                      >
                        <ArrowDown size={16} />
                      </Button>
                    </div>
                  );
                })}
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
