// @vitest-environment node

import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { helpCoverage, pictureIds } from "./coverage";
import { pictureGroups, pictureSize, type Shot } from "./article";
import { shotManifest } from "./shot-manifest";
import { instructionShot } from "./shots";

const imageDir = new URL("../../public/help/", import.meta.url);

describe("иллюстрации справки", () => {
  const coverage = helpCoverage((id) =>
    existsSync(new URL(id + ".webp", imageDir)),
  );

  it("использует уникальные id и описательный alt", () => {
    const ids = coverage.expected.flatMap(pictureIds);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[a-z0-9]+(?:-[a-z0-9]+)*$/);
    for (const shot of coverage.expected) {
      expect(shot.target.trim(), shot.id).toBeTruthy();
      expect(shot.target, shot.id).not.toMatch(/^\//);
      expect(shot.caption.trim(), shot.id).toBeTruthy();
    }
  });

  it("публикует все заявленные кадры, включая мобильные варианты", () => {
    expect(coverage.missingPictures).toEqual([]);
  });

  it("публикует обзор для каждой темы", () => {
    expect(coverage.missingOverviews).toEqual([]);
  });

  it("иллюстрирует сценарии с явными исключениями не более 10 %", () => {
    expect(coverage.exceptions.length).toBeLessThanOrEqual(
      coverage.scenarios * 0.1,
    );
    expect(coverage.missingScenarios).toEqual([]);
  });

  it("сверяет размер каждого опубликованного WebP с манифестом", () => {
    expect(Object.keys(shotManifest).length).toBeGreaterThan(0);
    const files = readdirSync(imageDir).filter((name) =>
      name.endsWith(".webp"),
    );
    expect(files.sort()).toEqual(
      Object.keys(shotManifest)
        .map((id) => id + ".webp")
        .sort(),
    );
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
      if (id.endsWith("-m")) expect(entry.w, id).toBeLessThanOrEqual(390);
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
