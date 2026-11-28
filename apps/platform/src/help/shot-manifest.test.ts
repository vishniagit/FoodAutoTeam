// @vitest-environment node

import { readFileSync, statSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { articles } from "./articles";
import {
  pictureGroups,
  pictureSize,
  scenarioPictures,
  type Shot,
} from "./article";
import { shotManifest } from "./shot-manifest";
import { instructionShot } from "./shots";

const imageDir = new URL("../../public/help/", import.meta.url);

describe("иллюстрации справки", () => {
  it("использует уникальные id во всех темах и сценариях", () => {
    const declared = Object.values(articles).flatMap((article) =>
      (article.topics ?? []).flatMap((topic) => [
        ...(topic.overview ? [topic.overview] : []),
        ...topic.scenarios.flatMap(scenarioPictures),
      ]),
    );
    const ids = declared.flatMap(({ id, mobile }) =>
      mobile ? [id, id + "-m"] : [id],
    );
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z0-9]+(?:-[a-z0-9]+)*$/);
  });

  it("сверяет размер каждого опубликованного WebP с манифестом", () => {
    expect(Object.keys(shotManifest).length).toBeGreaterThan(0);
    let total = 0;
    for (const [id, entry] of Object.entries(shotManifest)) {
      const file = new URL(id + ".webp", imageDir);
      const size = statSync(file).size;
      const header = readFileSync(file).subarray(0, 12);
      expect(header.toString("ascii", 0, 4), id).toBe("RIFF");
      expect(header.toString("ascii", 8), id).toBe("WEBP");
      expect(size, id).toBe(entry.bytes);
      expect(size, id).toBeLessThanOrEqual(120_000);
      expect(entry.w, id).toBeGreaterThan(0);
      expect(entry.h, id).toBeGreaterThan(0);
      expect(entry.h, id).toBeLessThanOrEqual(900);
      total += size;
    }
    expect(total).toBeLessThanOrEqual(30_000_000);
  });

  it("показывает только опубликованные картинки в нужных местах сценария", () => {
    const [id] = Object.keys(shotManifest);
    const published: Shot = { id, target: "Цель", caption: "Подпись", step: 2 };
    const pending = { ...published, id: "doc-pending-example" };
    const scenario = {
      id: "proof",
      title: "Проверка",
      steps: ["Открыть", "Сверить"],
    };
    expect(pictureGroups({ ...scenario, shots: [pending, published] })).toEqual(
      {
        steps: [[], [published]],
        after: [],
      },
    );
    const after = { ...published, step: undefined };
    expect(pictureGroups({ ...scenario, shots: [after] }).after).toEqual([
      after,
    ]);
    expect(pictureSize("constructor")).toBeUndefined();
    expect(instructionShot("day-layout")?.id).toBe("day-layout");
  });
});
