import { useState } from "react";
import { Columns3, GripVertical, X } from "lucide-react";
import * as Modal from "@radix-ui/react-dialog";
import { Button, Checkbox, Select, IconButton } from "./primitives";
import { useScreenActive } from "../experience/address";
import { tableCopy as t } from "./table-copy";
import {
  moveColumn,
  type TableColumn,
  type TableSettings,
} from "./table-settings";

export function TableView({
  columns,
  settings,
  update,
  reset,
}: {
  columns: TableColumn[];
  settings: ReturnType<typeof import("./table-settings").resolveTableSettings>;
  update: (patch: TableSettings) => void;
  reset: () => void;
}) {
  const [open, setOpen] = useState(false),
    [drag, setDrag] = useState<string | null>(null);
  const visible = useScreenActive();
  const change = (patch: Partial<TableSettings>) =>
    update({ ...settings, ...patch });
  const move = (id: string, delta: number) =>
    change({ order: moveColumn(settings.order, id, delta) });
  return (
    <Modal.Root open={open && visible} onOpenChange={setOpen}>
      <Modal.Trigger asChild>
        <Button type="button" size="compact" icon={<Columns3 size={16} />}>
          {t.view}
        </Button>
      </Modal.Trigger>
      <Modal.Portal>
        <Modal.Overlay className="overlay" />
        <Modal.Content className="dialog" data-screen-active={visible}>
          <div className="row-between">
            <Modal.Title>{t.view}</Modal.Title>
            <Modal.Close asChild>
              <IconButton label={t.close}>
                <X size={18} />
              </IconButton>
            </Modal.Close>
          </div>
          <Modal.Description className="muted">{t.help}</Modal.Description>
          <div className="table-view stack">
            <fieldset>
              <legend>{t.columns}</legend>
              <ul className="table-view-columns">
                {settings.order.map((id, index) => {
                  const column = columns.find((c) => c.id === id)!;
                  const checked = settings.visible[id];
                  return (
                    <li
                      key={id}
                      draggable
                      onDragStart={(e) => {
                        setDrag(id);
                        e.dataTransfer.setData("text/plain", id);
                      }}
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.preventDefault();
                        if (drag)
                          move(drag, index - settings.order.indexOf(drag));
                        setDrag(null);
                      }}
                    >
                      <button
                        type="button"
                        className="table-move"
                        aria-label={column.label}
                        title={t.help}
                        onKeyDown={(e) => {
                          if (
                            e.altKey &&
                            ["ArrowUp", "ArrowDown"].includes(e.key)
                          ) {
                            e.preventDefault();
                            move(id, e.key === "ArrowUp" ? -1 : 1);
                          }
                        }}
                      >
                        <GripVertical size={16} />
                      </button>
                      <label className="row">
                        <Checkbox
                          label={column.label}
                          checked={checked}

                          onChange={(value) => {
                            if (
                              !column.required &&
                              (value ||
                                Object.values(settings.visible).filter(Boolean)
                                  .length > 1)
                            )
                              change({
                                visible: { ...settings.visible, [id]: value },
                              });
                          }}
                        />
                        <span>{column.label}</span>
                      </label>
                      <Button
                        type="button"
                        size="compact"
                        variant="ghost"
                        aria-label={`${t.up}: ${column.label}`}
                        disabled={index === 0}
                        onClick={() => move(id, -1)}
                      >
                        ↑
                      </Button>
                      <Button
                        type="button"
                        size="compact"
                        variant="ghost"
                        aria-label={`${t.down}: ${column.label}`}
                        disabled={index === settings.order.length - 1}
                        onClick={() => move(id, 1)}
                      >
                        ↓
                      </Button>
                    </li>
                  );
                })}
              </ul>
            </fieldset>
            <label className="row">
              <Checkbox
                label={t.first}
                checked={settings.pinned.first}
                onChange={(first) =>
                  change({ pinned: { ...settings.pinned, first } })
                }
              />
              {t.first}
            </label>
            <label className="row">
              <Checkbox
                label={t.actions}
                checked={settings.pinned.actions}
                onChange={(actions) =>
                  change({ pinned: { ...settings.pinned, actions } })
                }
              />
              {t.actions}
            </label>
            <Select
              label={t.density}
              value={settings.density ?? "global"}
              onChange={(density) =>
                change({
                  density:
                    density === "global"
                      ? null
                      : (density as TableSettings["density"]),
                })
              }
              options={["global", "compact", "comfort", "spacious"].map(
                (value) => ({ value, label: t[value as "global"] }),
              )}
            />
            <Select
              label={t.wrap}
              value={String(settings.wrap)}
              onChange={(wrap) => change({ wrap: Number(wrap) as 1 | 2 })}
              options={[
                { value: "1", label: t.one },
                { value: "2", label: t.two },
              ]}
            />
            <Button type="button" onClick={reset}>
              {t.reset}
            </Button>
          </div>
        </Modal.Content>
      </Modal.Portal>
    </Modal.Root>
  );
}
