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
import { instructionCopy } from "./copy";

const src = fileURLToPath(new URL("..", import.meta.url));
const excluded =
  /(?:^|\/)(?:help|lab|api)(?:\/|$)|(?:\.test\.|\.spec\.|guide-(?:content|chapters)\.ts)/;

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
  });

  it("находит все отмеченные подписи в исходном коде интерфейса", () => {
    const labels = new Set([
      guideCopy.tab,
      guideCopy.print,
      ...Object.values(instructionCopy),
    ]);
    collectLabels(src, labels);
    const missing: string[] = [];
    for (const [id, content] of [
      ...Object.entries(articles).map(([id, article]) => [
        id,
        articleText(article),
      ]),
      ...guideSteps.map((step) => [step.id, JSON.stringify(step.blocks)]),
    ]) {
      for (const [, label] of content.matchAll(/\*\*«([^»]+)»\*\*/g)) {
        if (!labels.has(label)) missing.push(`${id} · ${label}`);
      }
    }
    expect([...new Set(missing)].sort()).toEqual([]);
  });
});
