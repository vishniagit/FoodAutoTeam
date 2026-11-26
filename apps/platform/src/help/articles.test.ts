// @vitest-environment node

import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { sectionTabs } from "../experience/section-routing";
import { guideCopy, guideSteps } from "../sections/settings/guide-content";
import { articleText } from "./article";
import { articles } from "./articles";
import { parameterGroups } from "./articles/parameter-groups";
import { instructionCopy } from "./copy";

const src = fileURLToPath(new URL("..", import.meta.url));
const excluded =
  /(?:^|\/)(?:help|lab|api)(?:\/|$)|(?:\.test\.|\.spec\.|guide-(?:content|chapters)\.ts)/;
const registry = readFileSync(
  new URL("../../../api/services/calc_settings.py", import.meta.url),
  "utf8",
);
const parameterEntries = new Map([
  ...Array.from(
    registry.matchAll(
      /^ {4}'([a-z0-9_.]+)': (?:Parameter|metric|options)\('([^']+)'/gm,
    ),
    ([, key, label]) => [key, label] as const,
  ),
  ...Array.from(
    registry
      .split("for stage, label, default in (")[1]
      .split("\n):")[0]
      .matchAll(/\('([a-z]+)', '([^']+)', \d+\)/g),
    ([, key, label]) =>
      [`launch.stale_${key}`, `Задержка на этапе «${label}»`] as const,
  ),
]);
const guideAndHelp = [
  ...Object.entries(articles).map(([id, article]) => [
    id,
    articleText(article),
  ]),
  ...guideSteps.map((step) => [step.id, JSON.stringify(step.blocks)]),
];

function collectLabels(directory: string, labels: Set<string>) {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const file = join(directory, entry.name);
    if (excluded.test(file.slice(src.length))) continue;
    if (entry.isDirectory()) {
      collectLabels(file, labels);
    } else if (/\.tsx?$/.test(file)) {
      const source = ts.createSourceFile(
        file,
        readFileSync(file, "utf8"),
        ts.ScriptTarget.Latest,
        true,
      );
      const collect = (node: ts.Node) => {
        if (ts.isStringLiteralLike(node) || ts.isJsxText(node))
          labels.add(node.text.trim());
        ts.forEachChild(node, collect);
      };
      collect(source);
    }
  }
}

describe("справка GD", () => {
  it("содержит статью, уникальные якоря и локальные адреса для всех вкладок", () => {
    for (const [section, tabs] of Object.entries(sectionTabs)) {
      const article = articles[section as keyof typeof sectionTabs];
      const topics = article.topics ?? [];
      expect(new Set(topics.map((item) => item.id)), section).toEqual(
        new Set(tabs),
      );
      expect(topics).toHaveLength(tabs.length);
      for (const topic of topics) {
        expect(topic.href).toBe(`/${section}?tab=${topic.id}`);
        expect(topic.scenarios.length).toBeGreaterThan(0);
      }
    }
    const scenarios = Object.values(articles)
      .flatMap((article) => article.topics ?? [])
      .flatMap((topic) => topic.scenarios);
    expect(new Set(scenarios.map((scenario) => scenario.id)).size).toBe(
      scenarios.length,
    );
    for (const scenario of scenarios.filter((item) => item.shot)) {
      expect(
        existsSync(join(src, "..", "public", "help", `${scenario.id}.webp`)),
        scenario.id,
      ).toBe(true);
    }
    for (const item of articles.settings.topics ?? []) {
      expect(item.scenarios.length, item.title).toBeGreaterThanOrEqual(2);
      expect(item.scenarios.length, item.title).toBeLessThanOrEqual(4);
    }
  });

  it("находит все отмеченные подписи в исходном коде интерфейса", () => {
    const labels = new Set([
      guideCopy.tab,
      guideCopy.print,
      ...Object.values(instructionCopy),
      ...parameterEntries.values(),
    ]);
    collectLabels(src, labels);
    const missing: string[] = [];
    for (const [id, content] of guideAndHelp) {
      for (const [, label] of content.matchAll(/\*\*«([^»]+)»\*\*/g)) {
        if (!labels.has(label)) missing.push(`${id} · ${label}`);
      }
    }
    expect([...new Set(missing)].sort()).toEqual([]);
  });

  it("сверяет группы и ссылки на параметры с реестром", () => {
    const sections = registry.split("SECTIONS = (")[1].split("\n)")[0];
    const groups = Object.fromEntries(
      Array.from(
        sections.matchAll(/\('([^']+)', '([^']+)'\)/g),
        ([, key, label]) => [key, label],
      ),
    );
    expect(
      Object.fromEntries(
        Object.entries(parameterGroups).map(([key, [label]]) => [key, label]),
      ),
    ).toEqual(groups);
    for (const [id, content] of guideAndHelp) {
      for (const [, group] of content.matchAll(
        /\[Настройки → Параметры → ([^\]]+)\]/g,
      )) {
        expect(Object.values(groups), id).toContain(group);
      }
      for (const [, key] of content.matchAll(
        /\/settings\?tab=calculations&parameter=([\w.]+)/g,
      )) {
        expect(parameterEntries.has(key), `${id} · ${key}`).toBe(true);
      }
    }
  });
});
