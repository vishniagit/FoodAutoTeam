import { describe, expect, it } from "vitest";
import {
  initial,
  mergeAI,
  move,
  restore,
  differences,
  type Product,
} from "./model";
const product: Product = {
  id: "sku",
  code: "ST-1",
  name: "Гранола",
  brand: "Slim Team",
  photo_url: null,
  photos: [{ url: "https://example.test/a.jpg" }],
  listings: [],
};
describe("factory suggestions and local drafts", () => {
  it("keeps each human edit, including edits made while AI is running", () => {
    const form = {
      ...initial(product, "ozon"),
      title: "Моё название",
      attributes: { "1": "Мой состав", "2": "Старое" },
    };
    const result = mergeAI(
      form,
      {
        title: "ИИ",
        description: "Новое описание",
        attributes: { "1": "Состав ИИ", "2": "Новое", "3": "Добавлен" },
      },
      { title: true, "attributes.1": true },
    );
    expect(result.title).toBe("Моё название");
    expect(result.description).toBe("Новое описание");
    expect(result.attributes).toEqual({
      "1": "Мой состав",
      "2": "Новое",
      "3": "Добавлен",
    });
    expect(form.attributes["2"]).toBe("Старое");
  });
  it("ignores malformed AI values and protects deliberately emptied fields", () => {
    const form = {
      ...initial(product, "wb"),
      description: "",
      attributes: { "1": "" },
    };
    const next = mergeAI(
      form,
      { title: 42, description: "ИИ", attributes: { "1": "ИИ", "2": {} } },
      { description: true, "attributes.1": true },
    );
    expect(next.description).toBe("");
    expect(next.attributes).toEqual({ "1": "" });
    expect(next.title).toBe(product.name);
  });
  it("reorders without changing original items; invalid movements are harmless", () => {
    const photos = ["front", "back", "details"];
    expect(move(photos, 0, 2)).toEqual(["back", "details", "front"]);
    expect(photos).toEqual(["front", "back", "details"]);
    expect(move(photos, -1, 2)).toBe(photos);
    expect(move(photos, 0, 3)).toBe(photos);
  });
  it("opens an existing offer in update mode and keeps its category", () => {
    const form = {
      ...initial(product, "wb"),
      mode: "update" as const,
      category_id: "11",
      external_id: "123",
    };
    const existing: Product = {
      ...product,
      listings: [
        {
          provider: "wb",
          external_id: "123",
          article: "ST-1",
          loaded: true,
          category_id: "11",
          form: {
            ...form,
            price: null,
            length_cm: null,
            width_cm: null,
            height_cm: null,
            weight_g: null,
          },
          reason: null,
        },
      ],
    };
    expect(initial(existing, "wb")).toMatchObject({
      mode: "update",
      category_id: "11",
      external_id: "123",
    });
    expect(initial(existing, "ym").mode).toBe("create");
  });
  it("recovers broken browser storage and restores separate provider drafts", () => {
    expect(restore("{broken", product).forms.wb.title).toBe(product.name);
    expect(restore('{"forms":{}}', product).forms.ozon.provider).toBe("ozon");
    const saved = restore(null, product);
    saved.forms.wb.title = "Моё название";
    const restored = restore(
      JSON.stringify({ ...saved, selected: ["wb", "unknown"] }),
      product,
    );
    expect(restored.forms.wb.title).toBe("Моё название");
    expect(restored.selected).toEqual(["wb"]);
  });
  it("shows real old values and reordered photos in the diff", () => {
    const before = initial(product, "wb");
    const rows = differences(before, {
      ...before,
      title: "Новая гранола",
      photos: [{ url: "https://example.test/new.jpg" }],
    });
    expect(rows).toHaveLength(2);
    expect(rows[0].before).toBe(product.name);
    expect(rows[1].before).toContain("a.jpg");
    expect(rows[1].after).toContain("new.jpg");
  });
});
