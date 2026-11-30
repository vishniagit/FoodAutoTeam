import { Button, Card, Input, Select } from "../../ui/primitives";
import { e } from "./copy";
import { align, exportPalette, resize, template, type Document, type Format, type Layer } from "./model";
import TemplatePreview from "./TemplatePreview";
import { useEditorWorkspace } from "./useEditorWorkspace";

export function renderLayerProperties({
  name,
  fileInput,
  setSelected,
  sourceFailed,
  title,
  setTitle,
  busy,
  rights,
  setRights,
  workspaceData,
  doc,
  active,
  readonly,
  initialPhoto,
  change,
  patch,
  mutate,
  addPhoto,
  upload,
}: Pick<ReturnType<typeof useEditorWorkspace>,
  "name" | "fileInput" | "setSelected" | "sourceFailed" | "title" | "setTitle" | "busy" | "rights" | "setRights" | "doc" | "active" | "readonly" | "initialPhoto" | "change" | "patch" | "mutate" | "addPhoto" | "upload"
> & { workspaceData: NonNullable<ReturnType<typeof useEditorWorkspace>["workspace"]["data"]> }) {
  return (
    <Card title={e.properties}>
      <div className="stack">
        <fieldset disabled={readonly || busy} className="p10b-fieldset">
          <Input
            label={e.titleField}
            value={title}
            maxLength={200}
            onChange={(ev) => setTitle(ev.target.value)}
          />
          <Select
            label={e.templates}
            value={doc.template ?? "benefits"}
            options={Object.entries(e.templateNames).map(
              ([value, label]) => ({ value, label }),
            )}
            onChange={(v) => {
              const next = resize(
                template(v as NonNullable<Document["template"]>, name),
                doc.format,
              );
              const photos = doc.layers.filter((l) => l.kind === "photo");
              change({ ...next, layers: [...next.layers, ...photos] });
              setSelected("");
            }}
          />
          {!readonly && (
            <div
              className="p10b-templates"
              role="group"
              aria-label={e.templates}
            >
              {Object.entries(e.templateNames).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={doc.template === key}
                  onClick={() => {
                    const next = resize(
                      template(
                        key as NonNullable<Document["template"]>,
                        name,
                      ),
                      doc.format,
                    );
                    change({
                      ...next,
                      layers: [
                        ...next.layers,
                        ...doc.layers.filter((l) => l.kind === "photo"),
                      ],
                    });
                    setSelected("");
                  }}
                >
                  <TemplatePreview
                    name={key as NonNullable<Document["template"]>}
                    title={name}
                    photo={initialPhoto}
                  />
                  <span>{label}</span>
                </button>
              ))}
            </div>
          )}
          <Select
            label={e.format}
            value={doc.format}
            options={e.formats}
            onChange={(v) => change(resize(doc, v as Format))}
          />
          <div className="p10b-background">
            <Input
              label={e.background}
              type="color"
              value={doc.background}
              onChange={(ev) =>
                change({ ...doc, background: ev.target.value })
              }
            />
            <Input
              key={doc.background}
              label={e.backgroundHex}
              defaultValue={doc.background}
              pattern="#[a-fA-F0-9]{6}"
              onChange={(ev) => {
                if (/^#[a-fA-F0-9]{6}$/.test(ev.target.value))
                  change({ ...doc, background: ev.target.value });
              }}
            />
          </div>
          <div className="p10b-palette" role="group" aria-label={e.palette}>
            {exportPalette.map((color) => (
              <button
                key={color}
                type="button"
                style={{ background: color }}
                aria-label={`${e.background}: ${color}`}
                title={color}
                aria-pressed={doc.background === color}
                onClick={() => change({ ...doc, background: color })}
              />
            ))}
          </div>
          {active ? (
            <fieldset disabled={active.locked} className="p10b-fieldset">
              <Input
                label={e.name}
                value={active.name}
                maxLength={100}
                onChange={(ev) =>
                  patch({ ...active, name: ev.target.value })
                }
              />
              {["text", "badge", "icon"].includes(active.kind) && (
                <Input
                  label={e.text}
                  value={active.text}
                  maxLength={800}
                  onChange={(ev) =>
                    patch({ ...active, text: ev.target.value })
                  }
                />
              )}
              <div className="p10b-grid">
                {(
                  [
                    "x",
                    "y",
                    "width",
                    "height",
                    "rotation",
                    "font_size",
                    "opacity",
                  ] as const
                ).map((k, i) => (
                  <Input
                    key={k}
                    label={
                      [
                        e.x,
                        e.y,
                        e.width,
                        e.height,
                        e.rotation,
                        e.fontSize,
                        e.opacity,
                      ][i]
                    }
                    type="number"
                    step={k === "opacity" ? 0.1 : 1}
                    min={
                      k === "opacity"
                        ? 0
                        : ["width", "height"].includes(k)
                          ? 1
                          : k === "font_size"
                            ? 8
                            : undefined
                    }
                    max={
                      k === "opacity"
                        ? 1
                        : k === "font_size"
                          ? 300
                          : k === "rotation"
                            ? 360
                            : 4000
                    }
                    value={Math.round((active[k] ?? 0) * 100) / 100}
                    onChange={(ev) => {
                      const n = Number(ev.target.value);
                      if (Number.isFinite(n)) patch({ ...active, [k]: n });
                    }}
                  />
                ))}
              </div>
              <Input
                label={e.fill}
                type="color"
                value={active.fill}
                onChange={(ev) =>
                  patch({ ...active, fill: ev.target.value })
                }
              />
              {active.kind === "shape" && (
                <Select
                  label={e.shape}
                  value={active.shape ?? "rect"}
                  options={e.shapes}
                  onChange={(v) =>
                    patch({ ...active, shape: v as Layer["shape"] })
                  }
                />
              )}
              <div className="p10b-grid">
                {(
                  [
                    "left",
                    "center",
                    "right",
                    "top",
                    "middle",
                    "bottom",
                  ] as const
                ).map((k) => (
                  <Button
                    key={k}
                    onClick={() => patch(align(active, doc, k))}
                  >
                    {e[k]}
                  </Button>
                ))}
              </div>
            </fieldset>
          ) : (
            <p className="small muted">{e.nothingSelected}</p>
          )}
          <Input
            label={e.rights}
            name="photo_rights"
            hint={e.rightsHint}
            value={rights}
            onChange={(ev) => setRights(ev.target.value)}
          />
          <input
            ref={fileInput}
            aria-label={e.upload}
            type="file"
            hidden
            accept="image/png,image/jpeg"
            disabled={readonly || busy || rights.trim().length < 3}
            onChange={(ev) => {
              const file = ev.target.files?.[0];
              if (file) void mutate(() => upload(file));
              ev.target.value = "";
            }}
          />
          <Button
            disabled={rights.trim().length < 3}
            onClick={() => fileInput.current?.click()}
          >
            {e.upload}
          </Button>
          <div className="p10b-assets" role="group" aria-label={e.assets}>
            {workspaceData.assets.slice(0, 12).map((a) => (
              <button
                key={a.id}
                type="button"
                title={a.name}
                aria-label={`${e.assets}: ${a.name}`}
                onClick={() => addPhoto(a)}
              >
                <img src={a.image_url} alt={a.name} loading="lazy" />
              </button>
            ))}
          </div>
        </fieldset>
        {sourceFailed && (
          <p className="small muted">{e.sourceUnavailable}</p>
        )}
      </div>
    </Card>
  );
}
