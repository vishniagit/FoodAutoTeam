import { SearchSelect } from "../../ui/SearchSelect";
import Start from "./Start";
import { rememberProjects } from "./recent";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  Eye,
  EyeOff,
  LockKeyhole,
  UnlockKeyhole,
  Image as ImageIcon,
  Type,
  Shapes,
  Tag,
  Sparkles,
  MoreHorizontal,
} from "lucide-react";
import { api } from "../../api/client";
import { result, factoryReturn, type Me } from "../../shell/model";
import { ProductDrop } from "../../ui/DragDrop";
import { Menu } from "../../ui/overlays";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  PageHeader,
  Select,
  Skeleton,
} from "../../ui/primitives";
import { e } from "./copy";
import { mobileCopy } from "../../i18n/mobile";
import {
  align,
  colors,
  exportPalette,
  withPhoto,
  commit,
  history,
  layer,
  maxBytes,
  redo,
  resize,
  sizes,
  template,
  undo,
  type Asset,
  type Document,
  type Format,
  type Job,
  type Layer,
  type Project,
} from "./model";
import Canvas, { type CanvasHandle } from "./Canvas";
import TemplatePreview from "./TemplatePreview";
import Publications from "./Publications";
import "./editor.css";

export default function Editor({ me, action }: { me: Me; action?: ReactNode }) {
  const [search, setSearch] = useState(""),
    [sku, setSku] = useState(
      () => new URLSearchParams(location.search).get("sku") ?? "",
    );
  const back = factoryReturn(
    new URLSearchParams(location.search).get("return"),
  );
  const products = useQuery({
    queryKey: ["platform", "editor", "products", search],
    enabled: !!sku,
    queryFn: () =>
      result(
        api.GET("/v3/products", {
          params: { query: { q: search, limit: 50 } },
        }),
      ),
    staleTime: 60_000,
  });
  const selected = products.data?.items.find((p) => p.id === sku);
  const detail = useQuery({
    queryKey: ["platform", "factory", "product", sku],
    enabled: !!sku,
    queryFn: () =>
      result(
        api.GET("/v3/factory/products/{sku}", { params: { path: { sku } } }),
      ),
    staleTime: 60_000,
  });
  const [name, setName] = useState("");
  return (
    <section className="p10b-editor">
      <PageHeader title={e.title} subtitle={e.subtitle} action={action} />
      {sku && <ProductDrop accept={setSku} />}
      <p className="mobile-editor-hint">{mobileCopy.editorHint}</p>
      {back && (
        <Button asChild variant="primary">
          <a href={back}>
            <ArrowLeft size={16} />
            {e.back}
          </a>
        </Button>
      )}
      {sku && (
        <div className="toolbar p10b-products">
          <SearchSelect
            label={e.product}
            value={sku}
            search={search}
            onSearch={setSearch}
            onChange={(id) => {
              setSku(id);
              setName(
                products.data?.items.find((p) => p.id === id)?.name ?? "",
              );
            }}
            options={[
              ...(products.data?.items ?? []),
              ...(detail.data && !products.data?.items.some((p) => p.id === sku)
                ? [detail.data]
                : []),
            ].map((p) => ({ value: p.id, label: `${p.code} · ${p.name}` }))}
          />
        </div>
      )}
      {!sku ? (
        <Start me={me} />
      ) : products.isError ? (
        <EmptyState title={e.empty} reason={e.error} />
      ) : sku && detail.data ? (
        <Workspace
          key={sku}
          sku={sku}
          name={selected?.name ?? detail.data.name ?? name}
          requestedTemplate={new URLSearchParams(location.search).get(
            "template",
          )}
          source={detail.data.photo_url}
          me={me}
        />
      ) : sku && detail.isPending ? (
        <Skeleton rows={3} />
      ) : sku && detail.isError ? (
        <EmptyState title={e.empty} reason={e.error} />
      ) : products.isPending ? (
        <Skeleton rows={3} />
      ) : (
        <EmptyState title={e.empty} reason={e.emptyReason} />
      )}
    </section>
  );
}

function Workspace({
  sku,
  name,
  source,
  me,
  requestedTemplate,
}: {
  sku: string;
  name: string;
  source: string | null;
  me: Me;
  requestedTemplate: string | null;
}) {
  const client = useQueryClient(),
    canvas = useRef<CanvasHandle>(null),
    root = useRef<HTMLDivElement>(null),
    fileInput = useRef<HTMLInputElement>(null);
  const templateKey = Object.keys(e.templateNames).includes(
    requestedTemplate ?? "",
  )
    ? (requestedTemplate as Document["template"])
    : "benefits";
  const [state, setState] = useState(() =>
      history(template(templateKey, name)),
    ),
    [selected, setSelected] = useState("");
  const [seeded, setSeeded] = useState(false),
    [sourceFailed, setSourceFailed] = useState(false);
  const [project, setProject] = useState<Project | null>(null),
    [title, setTitle] = useState(name.slice(0, 200)),
    [brief, setBrief] = useState("");
  const [baseline, setBaseline] = useState(""),
    [busy, setBusy] = useState(false),
    [safe, setSafe] = useState(true);
  const [rights, setRights] = useState(""),
    [comment, setComment] = useState(""),
    [revision, setRevision] = useState("");
  const [exportFormat, setExportFormat] = useState<Format>("wb"),
    [encoding, setEncoding] = useState<"png" | "jpeg">("png"),
    [quality, setQuality] = useState(0.92);
  const [jobId, setJobId] = useState(""),
    [applied, setApplied] = useState("");
  const workspace = useQuery({
    queryKey: ["platform", "editor", sku],
    queryFn: () =>
      result(
        api.GET("/v3/editor/workspace/{sku_id}", {
          params: { path: { sku_id: sku } },
        }),
      ),
    staleTime: 60_000,
  });
  const job = useQuery({
    queryKey: ["platform", "editor", "job", jobId],
    queryFn: () =>
      result(
        api.GET("/v3/editor/images/{job_id}", {
          params: { path: { job_id: jobId } },
        }),
      ),
    enabled: !!jobId,
    refetchInterval: (q) =>
      ["queued", "running"].includes(
        (q.state.data as Job | undefined)?.status ?? "",
      )
        ? 5000
        : false,
  });
  const doc = state.present,
    active = doc.layers.find((l) => l.id === selected),
    readonly = !me.permissions.includes("design.write");
  const accept = useCallback(
    (next: Project) => {
      setProject(next);
      setState(history(next.document));
      setTitle(next.title);
      setBrief(next.brief);
      setSelected("");
      setBaseline(
        JSON.stringify({
          doc: next.document,
          title: next.title,
          brief: next.brief,
        }),
      );
      setRevision(next.versions[0]?.id ?? "");
      void client.invalidateQueries({ queryKey: ["platform", "editor", sku] });
    },
    [client, sku],
  );
  useEffect(() => {
    if (workspace.data?.projects.length)
      rememberProjects(
        `${me.tenant_id}:${me.id}`,
        sku,
        workspace.data.projects,
      );
  }, [me.id, me.tenant_id, sku, workspace.data?.projects]);
  const [requestedProject, setRequestedProject] = useState(() =>
    new URLSearchParams(location.search).get("project"),
  );
  useEffect(() => {
    if (!requestedProject || !workspace.data) return;
    const id = requestedProject;
    const controller = new AbortController();
    void result(
      api.GET("/v3/editor/projects/{project_id}", {
        params: { path: { project_id: id } },
        signal: controller.signal,
      }),
    )
      .then((project) => {
        if (!controller.signal.aborted) {
          accept(project);
          setRequestedProject(null);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setRequestedProject(null);
          toast.error(e.error);
        }
      });
    return () => controller.abort();
  }, [requestedProject, workspace.data, accept]);
  const initialPhoto =
    workspace.data?.assets.find((a) => a.kind === "source") ??
    workspace.data?.assets.find((a) => a.format);
  if (workspace.data && !seeded) {
    setSeeded(true);
    setState(history(withPhoto(template(templateKey, name), initialPhoto)));
  }
  useEffect(() => {
    if (
      !seeded ||
      initialPhoto ||
      !source ||
      readonly ||
      project ||
      requestedProject
    )
      return;
    let disposed = false;
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.onload = () => {
      void (async () => {
        try {
          const buffer = document.createElement("canvas");
          const ratio = Math.min(
            1,
            1800 / Math.max(image.naturalWidth, image.naturalHeight),
          );
          buffer.width = Math.round(image.naturalWidth * ratio);
          buffer.height = Math.round(image.naturalHeight * ratio);
          buffer
            .getContext("2d")!
            .drawImage(image, 0, 0, buffer.width, buffer.height);
          if (disposed) return;
          const asset = await result(
            api.POST("/v3/editor/assets", {
              body: {
                sku_id: sku,
                name: name.slice(0, 200),
                rights: e.systemRights,
                image: buffer.toDataURL("image/png"),
              },
            }),
          );
          if (!disposed) {
            setState((old) =>
              old.past.length ||
              old.present.layers.some((l) => l.kind === "photo")
                ? old
                : history(withPhoto(old.present, asset)),
            );
            void client.invalidateQueries({
              queryKey: ["platform", "editor", sku],
            });
          }
        } catch {
          if (!disposed) setSourceFailed(true);
        }
      })();
    };
    image.onerror = () => {
      if (!disposed) setSourceFailed(true);
    };
    image.src = source;
    return () => {
      disposed = true;
    };
  }, [
    seeded,
    initialPhoto,
    source,
    readonly,
    sku,
    name,
    client,
    project,
    requestedProject,
  ]);
  const signature = JSON.stringify({ doc, title, brief }),
    dirty = signature !== baseline;
  const change = useCallback(
    (next: Document) => setState((old) => commit(old, next)),
    [],
  );
  const patch = (next: Layer) => {
    if (!readonly)
      change({
        ...doc,
        layers: doc.layers.map((l) => (l.id === next.id ? next : l)),
      });
  };
  const mutate = async (action: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await action();
    } catch {
      toast.error(e.error);
    } finally {
      setBusy(false);
    }
  };
  async function save(): Promise<Project> {
    const preview = await canvas.current!.image(doc.format, "png", 1);
    const body = {
      sku_id: sku,
      title,
      brief,
      version: project?.version ?? 0,
      document: doc,
      preview,
    };
    const next = project
      ? await result(
          api.PUT("/v3/editor/projects/{project_id}", {
            params: { path: { project_id: project.id } },
            body,
          }),
        )
      : await result(api.POST("/v3/editor/projects", { body }));
    setProject(next);
    setBaseline(signature);
    void client.invalidateQueries({ queryKey: ["platform", "editor", sku] });
    toast.success(e.saved);
    return next;
  }
  const add = (kind: Layer["kind"]) => {
    if (doc.layers.length >= 60) return;
    const next = layer(kind, {
      text:
        kind === "text"
          ? e.text
          : kind === "badge"
            ? "SLIMTEAM"
            : kind === "icon"
              ? "✦"
              : "",
      fill: kind === "badge" ? colors.green : colors.ink,
      ...(kind === "icon" ? { width: 96, height: 96 } : {}),
    });
    change({ ...doc, layers: [...doc.layers, next] });
    setSelected(next.id);
  };
  const duplicate = () => {
    if (!active || active.locked || readonly || doc.layers.length >= 60) return;
    const next = {
      ...active,
      id: crypto.randomUUID(),
      x: active.x + 16,
      y: active.y + 16,
    };
    change({ ...doc, layers: [...doc.layers, next] });
    setSelected(next.id);
  };
  const remove = () => {
    if (active && !active.locked && !readonly) {
      change({ ...doc, layers: doc.layers.filter((l) => l.id !== selected) });
      setSelected("");
    }
  };
  const order = (direction: number) => {
    if (!active || readonly || active.locked) return;
    const layers = [...doc.layers],
      index = layers.findIndex((l) => l.id === selected),
      next = Math.max(0, Math.min(layers.length - 1, index + direction));
    [layers[index], layers[next]] = [layers[next], layers[index]];
    change({ ...doc, layers });
  };
  function addPhoto(asset: Asset, background = false) {
    const [w, h] = sizes[doc.format],
      existing = !background && active?.kind === "photo" ? active : undefined;
    const ratio = (background ? Math.max : Math.min)(
      (background ? w : 600) / asset.width,
      (background ? h : 630) / asset.height,
    );
    const next = layer("photo", {
      id: existing?.id ?? crypto.randomUUID(),
      name: asset.name,
      asset_id: asset.id,
      x: background ? (w - asset.width * ratio) / 2 : 150,
      y: background ? (h - asset.height * ratio) / 2 : 360,
      width: asset.width * ratio,
      height: asset.height * ratio,
    });
    change({
      ...doc,
      layers: existing
        ? doc.layers.map((l) => (l.id === existing.id ? next : l))
        : background
          ? [next, ...doc.layers]
          : [...doc.layers, next],
    });
    setSelected(next.id);
  }
  useEffect(() => {
    if (!dirty || readonly) return;
    const leave = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", leave);
    return () => window.removeEventListener("beforeunload", leave);
  }, [dirty, readonly]);
  const keys = (ev: React.KeyboardEvent) => {
    if (
      readonly ||
      busy ||
      ev.target instanceof HTMLInputElement ||
      ev.target instanceof HTMLTextAreaElement ||
      ev.target instanceof HTMLSelectElement
    )
      return;
    const mod = ev.ctrlKey || ev.metaKey;
    if (mod && ev.key.toLowerCase() === "z") {
      ev.preventDefault();
      setState(ev.shiftKey ? redo : undo);
    } else if (mod && ev.key.toLowerCase() === "y") {
      ev.preventDefault();
      setState(redo);
    } else if (mod && ev.key.toLowerCase() === "s") {
      ev.preventDefault();
      void mutate(save);
    } else if (mod && ev.key.toLowerCase() === "d") {
      ev.preventDefault();
      duplicate();
    } else if (ev.key === "Delete" || ev.key === "Backspace") {
      ev.preventDefault();
      remove();
    } else if (active && !active.locked && ev.key.startsWith("Arrow")) {
      ev.preventDefault();
      const step = ev.shiftKey ? 10 : 1;
      patch({
        ...active,
        x:
          active.x +
          (ev.key === "ArrowLeft" ? -step : ev.key === "ArrowRight" ? step : 0),
        y:
          active.y +
          (ev.key === "ArrowUp" ? -step : ev.key === "ArrowDown" ? step : 0),
      });
    }
  };
  async function upload(file: File) {
    if (file.size > maxBytes) throw new Error(e.tooLarge);
    const data = await new Promise<string>((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result));
      r.onerror = reject;
      r.readAsDataURL(file);
    });
    const asset = await result(
      api.POST("/v3/editor/assets", {
        body: {
          sku_id: sku,
          name: file.name.slice(0, 200),
          rights,
          image: data,
        },
      }),
    );
    addPhoto(asset);
    void client.invalidateQueries({ queryKey: ["platform", "editor", sku] });
  }
  async function download() {
    const saved = dirty || !project ? await save() : project;
    const image = await canvas.current!.image(exportFormat, encoding, quality);
    const size = Math.floor(((image.length - image.indexOf(",") - 1) * 3) / 4);
    if (size > maxBytes) {
      toast.error(e.tooLarge);
      return;
    }
    const asset = await result(
      api.POST("/v3/editor/projects/{project_id}/export", {
        params: { path: { project_id: saved.id } },
        body: {
          version: saved.version,
          format: exportFormat,
          encoding,
          quality,
          image,
        },
      }),
    );
    const a = document.createElement("a");
    a.download = `slimteam-${sku}-${exportFormat}.${encoding === "jpeg" ? "jpg" : "png"}`;
    a.href = image;
    a.click();
    toast.success(`${e.exported} · ${(asset.bytes / 1_000_000).toFixed(2)} МБ`);
    void client.invalidateQueries({ queryKey: ["platform", "editor", sku] });
  }
  if (workspace.isPending) return <Skeleton rows={5} />;
  if (workspace.isError) return <EmptyState title={e.empty} reason={e.error} />;
  return (
    <div
      ref={root}
      className="p10b-work"
      onKeyDown={keys}
      tabIndex={-1}
      aria-busy={busy}
    >
      {readonly && <p className="muted">{e.readonly}</p>}
      <div className="toolbar p10b-actions">
        <Select
          label={e.open}
          value={project?.id ?? "choose"}
          options={[
            { value: "choose", label: e.projectPlaceholder },
            ...workspace.data.projects.map((p) => ({
              value: p.id,
              label: `${p.title} · v${p.version}`,
            })),
          ]}
          onChange={(id) =>
            id !== "choose" &&
            void mutate(async () =>
              accept(
                await result(
                  api.GET("/v3/editor/projects/{project_id}", {
                    params: { path: { project_id: id } },
                  }),
                ),
              ),
            )
          }
        />
        {!readonly && (
          <>
            <Button
              title={e.undo}
              aria-label={e.undo}
              disabled={busy || !state.past.length}
              onClick={() => setState(undo)}
            >
              <ArrowLeft size={16} />
            </Button>
            <Button
              title={e.redo}
              aria-label={e.redo}
              disabled={busy || !state.future.length}
              onClick={() => setState(redo)}
            >
              <ArrowLeft size={16} className="p10b-redo" />
            </Button>
            <Button
              variant="primary"
              disabled={busy || title.length < 3}
              onClick={() => void mutate(save)}
            >
              {e.save}
            </Button>
            {dirty && (
              <span
                className="p10b-dirty"
                role="img"
                title={e.unsaved}
                aria-label={e.unsaved}
              />
            )}
            <Menu
              trigger={
                <Button aria-label={e.more}>
                  <MoreHorizontal size={16} />
                </Button>
              }
              items={[
                {
                  label: e.new,
                  action: () => {
                    setProject(null);
                    setState(
                      history(
                        withPhoto(template(templateKey, name), initialPhoto),
                      ),
                    );
                    setTitle(name);
                    setBrief("");
                    setBaseline("");
                    setSelected("");
                  },
                  disabled: busy,
                },
              ]}
            />
          </>
        )}
      </div>
      <div className="editor-v2">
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
        <div className="editor-workspace">
          <div className="row-between">
            <span className="small muted">{e.subtitle}</span>
            <Badge>{sizes[doc.format].join(" × ")}</Badge>
          </div>
          <Canvas
            ref={canvas}
            doc={doc}
            selected={selected}
            select={setSelected}
            change={patch}
            readonly={readonly || busy}
            safe={safe}
            addPhoto={() => {
              if (rights.trim().length < 3)
                root.current
                  ?.querySelector<HTMLInputElement>(
                    'input[name="photo_rights"]',
                  )
                  ?.focus();
              else fileInput.current?.click();
            }}
          />
          <label className="p10b-check">
            <input
              type="checkbox"
              checked={safe}
              onChange={(ev) => setSafe(ev.target.checked)}
            />
            {e.safe}
          </label>
          <p className="small muted">{e.safeHint}</p>
          <p className="small muted" id="p10b-keyboard">
            {e.keys}
          </p>
        </div>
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
                {workspace.data.assets.slice(0, 12).map((a) => (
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
      </div>
      <div className="p10b-bottom">
        <Card title={e.export}>
          <div className="stack">
            <fieldset disabled={readonly || busy} className="p10b-fieldset">
              <Select
                label={e.exportFormat}
                value={exportFormat}
                options={e.formats}
                onChange={(v) => setExportFormat(v as Format)}
              />
              <Select
                label={e.encoding}
                value={encoding}
                options={[
                  { value: "png", label: "PNG" },
                  { value: "jpeg", label: "JPG" },
                ]}
                onChange={(v) => setEncoding(v as "png" | "jpeg")}
              />
              <Input
                label={e.quality}
                type="number"
                min={65}
                max={100}
                step={1}
                value={Math.round(quality * 100)}
                disabled={encoding === "png"}
                onChange={(ev) =>
                  setQuality(
                    Math.max(0.65, Math.min(1, Number(ev.target.value) / 100)),
                  )
                }
              />
              <Button
                variant="primary"
                disabled={title.length < 3}
                onClick={() => void mutate(download)}
              >
                {e.export}
              </Button>
            </fieldset>
            <p className="small muted">{e.limit}</p>
            <Publications
              sku={sku}
              canRevoke={me.roles.some(
                (role) => role === "head" || role === "admin",
              )}
            />
          </div>
        </Card>
        <Card title={e.generate}>
          <div className="stack">
            <Input
              label={e.scene}
              value={brief}
              maxLength={4000}
              disabled={readonly || busy}
              onChange={(ev) => setBrief(ev.target.value)}
            />
            <p className="small muted">{e.queueHint}</p>
            {!workspace.data.runner_ready && (
              <p className="small muted">{e.unavailable}</p>
            )}
            <Button
              disabled={
                readonly ||
                busy ||
                !workspace.data.can_generate ||
                !workspace.data.runner_ready ||
                ["queued", "running"].includes(job.data?.status ?? "")
              }
              onClick={() =>
                void mutate(async () => {
                  const saved = dirty || !project ? await save() : project;
                  const next = await result(
                    api.POST("/v3/editor/projects/{project_id}/images", {
                      params: { path: { project_id: saved.id } },
                      body: {
                        version: saved.version,
                        idempotency_key: crypto.randomUUID(),
                      },
                    }),
                  );
                  setJobId(next.id);
                })
              }
            >
              {e.generate}
            </Button>
            {job.data && (
              <p role="status">
                {job.data.status === "queued"
                  ? `${e.queued} ${job.data.position}`
                  : job.data.status === "running"
                    ? e.generating
                    : job.data.status === "failed"
                      ? job.data.error
                      : e.apply}
              </p>
            )}
            {job.data?.asset_id && (
              <Button
                disabled={readonly || applied === job.data.asset_id}
                onClick={() =>
                  void mutate(async () => {
                    const data = await workspace.refetch();
                    const asset = data.data?.assets.find(
                      (a) => a.id === job.data?.asset_id,
                    );
                    if (asset) {
                      addPhoto(asset, true);
                      setApplied(asset.id);
                    }
                  })
                }
              >
                {e.apply}
              </Button>
            )}
          </div>
        </Card>
        <Card title={e.versions}>
          <div className="stack">
            <Select
              label={e.selectedVersion}
              value={revision}
              options={(project?.versions ?? []).map((v) => ({
                value: v.id,
                label: `v${v.version} · ${new Date(v.created_at).toLocaleDateString("ru-RU")}`,
              }))}
              onChange={setRevision}
            />
            {project && (
              <img
                className="p10b-version-preview"
                src={
                  project.versions.find((v) => v.id === revision)
                    ?.preview_url ?? project.preview_url
                }
                alt={e.selectedVersion}
              />
            )}
            <Button
              disabled={busy || !project || !revision}
              onClick={() =>
                void mutate(async () => {
                  if (project) {
                    const next = await result(
                      api.GET(
                        "/v3/editor/projects/{project_id}/versions/{revision_id}",
                        {
                          params: {
                            path: {
                              project_id: project.id,
                              revision_id: revision,
                            },
                          },
                        },
                      ),
                    );
                    setState(history(next.document));
                    setTitle(next.title);
                    setBrief(next.brief);
                    setSelected("");
                  }
                })
              }
            >
              {e.openVersion}
            </Button>
            <Button
              disabled={readonly || busy || !project || !revision}
              onClick={() =>
                void mutate(async () => {
                  if (project) {
                    accept(
                      await result(
                        api.POST("/v3/editor/projects/{project_id}/restore", {
                          params: { path: { project_id: project.id } },
                          body: {
                            version: project.version,
                            revision_id: revision,
                          },
                        }),
                      ),
                    );
                    toast.success(e.restored);
                  }
                })
              }
            >
              {e.restore}
            </Button>
            <Input
              label={e.comment}
              value={comment}
              maxLength={2000}
              onChange={(ev) => setComment(ev.target.value)}
            />
            <Button
              disabled={busy || !project || !comment.trim()}
              onClick={() =>
                void mutate(async () => {
                  if (project) {
                    const comments = await result(
                      api.POST("/v3/editor/projects/{project_id}/comments", {
                        params: { path: { project_id: project.id } },
                        body: { text: comment },
                      }),
                    );
                    setProject({ ...project, comments });
                    setComment("");
                  }
                })
              }
            >
              {e.sendComment}
            </Button>
            {project?.comments.map((c) => (
              <p key={c.id} className="small">
                {c.text}
                <br />
                <span className="muted">
                  {c.author} ·{" "}
                  {new Date(c.created_at).toLocaleDateString("ru-RU")}
                </span>
              </p>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
