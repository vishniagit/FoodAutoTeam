import { rememberProjects } from "./recent";
import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { e } from "./copy";
import { colors, withPhoto, commit, history, layer, maxBytes, redo, sizes, template, undo, type Asset, type Document, type Format, type Job, type Layer, type Project } from "./model";
import { type CanvasHandle } from "./Canvas";

export function useEditorWorkspace({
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
    queryFn: async () => {
      const value = await result(
        api.GET("/v3/editor/images/{job_id}", {
          params: { path: { job_id: jobId } },
        }),
      );
      if (!("progress" in value)) throw Error(e.error);
      return value;
    },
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
  return {
    sku,
    name,
    me,
    canvas,
    root,
    fileInput,
    templateKey,
    state,
    setState,
    selected,
    setSelected,
    sourceFailed,
    project,
    setProject,
    title,
    setTitle,
    brief,
    setBrief,
    setBaseline,
    busy,
    safe,
    setSafe,
    rights,
    setRights,
    comment,
    setComment,
    revision,
    setRevision,
    exportFormat,
    setExportFormat,
    encoding,
    setEncoding,
    quality,
    setQuality,
    setJobId,
    applied,
    setApplied,
    workspace,
    job,
    doc,
    active,
    readonly,
    accept,
    initialPhoto,
    dirty,
    change,
    patch,
    mutate,
    save,
    add,
    duplicate,
    remove,
    order,
    addPhoto,
    keys,
    upload,
    download,
  };
}
