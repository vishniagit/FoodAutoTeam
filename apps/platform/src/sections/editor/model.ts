import type { components } from "../../api/schema";
import { e } from "./copy";
import art from "./art.json";
export type Document = components["schemas"]["EditorDocument"];
export type Layer = components["schemas"]["EditorLayer"];
export type Project = components["schemas"]["ProjectView"];
export type Asset = components["schemas"]["AssetView"];
export type Job = components["schemas"]["ImageJob"];
export type Format = Document["format"];
export const sizes: Record<Format, [number, number]> = {
  wb: [900, 1200],
  ozon_square: [1000, 1000],
  ozon_portrait: [900, 1200],
  ym: [900, 1200],
};
export const maxBytes = 10_000_000;
export const colors = art;
export const exportPalette = Object.values(art);
export function photoLayer(asset: Asset): Layer {
  const ratio = Math.min(600 / asset.width, 630 / asset.height);
  return layer("photo", {
    name: asset.name,
    asset_id: asset.id,
    x: (900 - asset.width * ratio) / 2,
    y: 360,
    width: asset.width * ratio,
    height: asset.height * ratio,
  });
}
export function withPhoto(doc: Document, asset?: Asset): Document {
  return asset ? { ...doc, layers: [...doc.layers, photoLayer(asset)] } : doc;
}
export function layer(kind: Layer["kind"], patch: Partial<Layer> = {}): Layer {
  return {
    id: crypto.randomUUID(),
    kind,
    name:
      kind === "text"
        ? e.addText
        : kind === "badge"
          ? e.addBadge
          : kind === "icon"
            ? e.addIcon
            : kind === "photo"
              ? e.assets
              : e.addShape,
    x: 64,
    y: 300,
    width: 600,
    height: 120,
    rotation: 0,
    opacity: 1,
    visible: true,
    locked: false,
    fill: colors.ink,
    text: "",
    font_size: 32,
    asset_id: null,
    shape: "rect",
    ...patch,
  };
}
export function template(
  name: NonNullable<Document["template"]>,
  title: string,
): Document {
  const layers = [
    layer("badge", {
      name: "SLIMTEAM",
      x: 64,
      y: 64,
      width: 240,
      height: 48,
      text: "SLIMTEAM",
      fill: colors.green,
      font_size: 26,
    }),
    layer("text", {
      name: "Заголовок",
      x: 64,
      y: 120,
      width: 772,
      height: 180,
      text: title.slice(0, 120),
      font_size: 50,
    }),
    layer("shape", {
      name: "Подложка фото",
      x: 36,
      y: 324,
      width: 828,
      height: 696,
      fill: colors.paper,
    }),
  ];
  if (name === "benefits")
    for (let i = 0; i < 3; i++)
      layers.push(
        layer("text", {
          name: `Преимущество ${i + 1}`,
          x: 64,
          y: 1012 + i * 40,
          width: 772,
          height: 40,
          text: `${i + 1}. ${e.samples.benefit}`,
          font_size: 26,
        }),
      );
  else
    layers.push(
      layer("text", {
        name: e.templateNames[name],
        x: 64,
        y: 1030,
        width: 772,
        height: 100,
        text: e.samples[name],
        font_size: 28,
      }),
    );
  return {
    schema_version: 1,
    format: "wb",
    background: colors.soft,
    template: name,
    layers,
  };
}
export type History = {
  past: Document[];
  present: Document;
  future: Document[];
};
export const history = (present: Document): History => ({
  past: [],
  present,
  future: [],
});
export function commit(state: History, next: Document): History {
  if (JSON.stringify(state.present) === JSON.stringify(next)) return state;
  return {
    past: [...state.past, state.present].slice(-100),
    present: next,
    future: [],
  };
}
export function undo(state: History): History {
  const last = state.past.at(-1);
  return last
    ? {
        past: state.past.slice(0, -1),
        present: last,
        future: [state.present, ...state.future],
      }
    : state;
}
export function redo(state: History): History {
  const next = state.future[0];
  return next
    ? {
        past: [...state.past, state.present],
        present: next,
        future: state.future.slice(1),
      }
    : state;
}
export function resize(doc: Document, format: Format): Document {
  const [w, h] = sizes[doc.format],
    [nw, nh] = sizes[format];
  return {
    ...doc,
    format,
    layers: doc.layers.map((l) => ({
      ...l,
      x: (l.x * nw) / w,
      y: (l.y * nh) / h,
      width: (l.width * nw) / w,
      height: l.height * (l.kind === "photo" ? nw / w : nh / h),
      font_size: ((l.font_size ?? 32) * nw) / w,
    })),
  };
}
export function snap(
  l: Layer,
  doc: Document,
): { x: number; y: number; guides: { axis: "x" | "y"; position: number }[] } {
  const [w, h] = sizes[doc.format];
  const guides: { axis: "x" | "y"; position: number }[] = [];
  function closest(
    value: number,
    length: number,
    edge: number,
    axis: "x" | "y",
  ) {
    const candidates = [
      { line: edge * 0.05, offset: 0 },
      { line: edge / 2, offset: length / 2 },
      { line: edge * 0.95, offset: length },
    ];
    const hit = candidates.find((c) => Math.abs(value + c.offset - c.line) < 8);
    if (hit) {
      guides.push({ axis, position: hit.line });
      return hit.line - hit.offset;
    }
    return value;
  }
  return {
    x: closest(l.x, l.width, w, "x"),
    y: closest(l.y, l.height, h, "y"),
    guides,
  };
}
export function align(
  l: Layer,
  doc: Document,
  axis: "left" | "center" | "right" | "top" | "middle" | "bottom",
): Layer {
  const [w, h] = sizes[doc.format];
  return {
    ...l,
    ...{
      left: { x: w * 0.05 },
      center: { x: (w - l.width) / 2 },
      right: { x: w * 0.95 - l.width },
      top: { y: h * 0.05 },
      middle: { y: (h - l.height) / 2 },
      bottom: { y: h * 0.95 - l.height },
    }[axis],
  };
}
