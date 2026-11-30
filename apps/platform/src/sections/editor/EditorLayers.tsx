import { Eye, EyeOff, LockKeyhole, UnlockKeyhole, Image as ImageIcon, Type, Shapes, Tag, Sparkles } from "lucide-react";
import { Button, Card } from "../../ui/primitives";
import { e } from "./copy";
import { useEditorWorkspace } from "./useEditorWorkspace";

export function renderLayers({
  selected,
  setSelected,
  busy,
  doc,
  active,
  readonly,
  change,
  patch,
  add,
  duplicate,
  remove,
  order,
}: Pick<ReturnType<typeof useEditorWorkspace>,
  "selected" | "setSelected" | "busy" | "doc" | "active" | "readonly" | "change" | "patch" | "add" | "duplicate" | "remove" | "order"
>) {
  return (
    <Card title={e.layers}>
      <div className="stack p10b-layer-list">
        <div role="list" aria-label={e.layers}>
          {[...doc.layers].reverse().map((l) => (
            <div
              key={l.id}
              role="listitem"
              className="p10b-layer-row"
              draggable={!readonly && !l.locked}
              onDragStart={(event) =>
                event.dataTransfer.setData("text/plain", l.id)
              }
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault();
                if (readonly) return;
                const from = doc.layers.findIndex(
                  (item) =>
                    item.id === event.dataTransfer.getData("text/plain"),
                );
                const to = doc.layers.findIndex((item) => item.id === l.id);
                if (from < 0 || doc.layers[from].locked) return;
                const layers = [...doc.layers];
                const [item] = layers.splice(from, 1);
                layers.splice(to, 0, item);
                change({ ...doc, layers });
              }}
            >
              <Button
                className="p10b-layer-name"
                title={l.name}
                variant={selected === l.id ? "primary" : "ghost"}
                aria-pressed={selected === l.id}
                onClick={() => setSelected(l.id)}
              >
                {(() => {
                  const Icon = {
                    text: Type,
                    photo: ImageIcon,
                    shape: Shapes,
                    badge: Tag,
                    icon: Sparkles,
                  }[l.kind];
                  return <Icon size={16} aria-hidden />;
                })()}
                <span>{l.name}</span>
              </Button>
              {!readonly && (
                <div className="p10b-layer-controls">
                  <Button
                    size="compact"
                    aria-label={`${l.visible ? e.hide : e.show} ${l.name}`}
                    title={`${l.visible ? e.hide : e.show} ${l.name}`}
                    onClick={() => patch({ ...l, visible: !l.visible })}
                  >
                    {l.visible ? <Eye size={14} /> : <EyeOff size={14} />}
                  </Button>
                  <Button
                    size="compact"
                    aria-label={`${l.locked ? e.unlock : e.lock} ${l.name}`}
                    title={`${l.locked ? e.unlock : e.lock} ${l.name}`}
                    onClick={() => patch({ ...l, locked: !l.locked })}
                  >
                    {l.locked ? (
                      <LockKeyhole size={14} />
                    ) : (
                      <UnlockKeyhole size={14} />
                    )}
                  </Button>
                </div>
              )}
            </div>
          ))}
        </div>
        {!readonly && (
          <>
            <div className="p10b-grid">
              {(["text", "shape", "badge", "icon"] as const).map((k, i) => (
                <Button
                  key={k}
                  aria-label={`${e.addLayer}: ${[e.addText, e.addShape, e.addBadge, e.addIcon][i]}`}
                  disabled={busy || doc.layers.length >= 60}
                  onClick={() => add(k)}
                >
                  {[e.addText, e.addShape, e.addBadge, e.addIcon][i]}
                </Button>
              ))}
            </div>
            <Button disabled={!active || active.locked} onClick={duplicate}>
              {e.duplicate}
            </Button>
            <div className="p10b-grid">
              <Button
                disabled={!active || active.locked}
                onClick={() => order(1)}
              >
                {e.up}
              </Button>
              <Button
                disabled={!active || active.locked}
                onClick={() => order(-1)}
              >
                {e.down}
              </Button>
            </div>
            <Button disabled={!active || active.locked} onClick={remove}>
              {e.remove}
            </Button>
          </>
        )}
      </div>
    </Card>
  );
}
