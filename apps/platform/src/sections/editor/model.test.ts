import { describe, it, expect } from "vitest";
import {
  align,
  commit,
  history,
  layer,
  redo,
  resize,
  sizes,
  snap,
  template,
  undo,
  withPhoto,
} from "./model";

describe("editor documents", () => {
  it("fits the product photo into a new template without changing its aspect ratio", () => {
    const doc = template("benefits", "Товар");
    const next = withPhoto(doc, {
      id: "source",
      name: "Фото товара",
      kind: "source",
      width: 600,
      height: 1200,
      bytes: 1000,
      image_url: "/api/v3/editor/assets/source/image",
      publication_enabled: false,
    });
    const photo = next.layers.at(-1)!;
    expect(doc.layers.some((l) => l.kind === "photo")).toBe(false);
    expect(photo).toMatchObject({
      kind: "photo",
      asset_id: "source",
      width: 315,
      height: 630,
    });
    expect(withPhoto(doc)).toBe(doc);
  });
  it("retains at least 50 undo steps, redoes them, clears redo after a branch", () => {
    let state = history(template("benefits", "Товар"));
    for (let i = 0; i < 70; i++)
      state = commit(state, {
        ...state.present,
        layers: state.present.layers.map((l, n) =>
          n === 0 ? { ...l, x: i } : l,
        ),
      });
    const last = state.present;
    for (let i = 0; i < 60; i++) state = undo(state);
    expect(state.future).toHaveLength(60);
    for (let i = 0; i < 60; i++) state = redo(state);
    expect(state.present).toEqual(last);
    state = commit(undo(state), { ...last, background: "changed" });
    expect(state.future).toHaveLength(0);
  });
  it("provides six templates without invented nutrition or testimonials", () => {
    for (const name of [
      "benefits",
      "nutrition",
      "sugar",
      "dimensions",
      "comparison",
      "review",
    ] as const) {
      const doc = template(name, "Тестовый товар");
      expect(new Set(doc.layers.map((l) => l.id)).size).toBe(doc.layers.length);
      expect(doc.layers.every((l) => l.width > 0 && l.height > 0)).toBe(true);
    }
    expect(template("nutrition", "Товар").layers.at(-1)?.text).toContain(
      "нет данных",
    );
    expect(template("sugar", "Товар").layers.at(-1)?.text).toContain(
      "Подтвердите",
    );
  });
  it("resizes positions to all marketplace formats and round trips geometry", () => {
    const doc = template("benefits", "Товар");
    for (const format of Object.keys(sizes) as (keyof typeof sizes)[]) {
      const next = resize(doc, format);
      expect(next.format).toBe(format);
      expect(resize(next, "wb").layers[0].x).toBeCloseTo(doc.layers[0].x);
      expect(resize(next, "wb").layers[0].y).toBeCloseTo(doc.layers[0].y);
      expect(resize(next, "wb").layers[0].font_size).toBeCloseTo(
        doc.layers[0].font_size!,
      );
    }
  });
  it("preserves product photo proportions when switching to square", () => {
    const doc = template("benefits", "Товар");
    doc.layers.push(
      layer("photo", { asset_id: "photo", width: 600, height: 500 }),
    );
    const next = resize(doc, "ozon_square").layers.at(-1)!;
    expect(next.width / next.height).toBeCloseTo(600 / 500);
  });
  it("snaps edges and centers and aligns on both axes", () => {
    const doc = template("benefits", "Товар"),
      l = layer("shape", { x: 47, y: 52, width: 200, height: 100 });
    const point = snap(l, doc);
    expect(point.x).toBe(45);
    expect(point.y).toBe(52);
    expect(point.guides).toEqual([{ axis: "x", position: 45 }]);
    expect(align(l, doc, "center").x).toBe(350);
    expect(align(l, doc, "bottom").y).toBe(1040);
    const center = snap({ ...l, x: 351, y: 551 }, doc);
    expect(center.x).toBe(350);
    expect(center.y).toBe(550);
  });
});
