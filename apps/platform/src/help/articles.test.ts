import { scenarioPictures } from "./article";
// @vitest-environment node

import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { canonicalSectionAddress, sectionTabs } from "../experience/section-routing";
import {
  guideCopy,
  guideSteps,
  visibleSteps,
} from "../sections/settings/guide-content";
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
    const linkedTopics: Record<string, string[]> = {
      settings: ["sessions", "automation", "guide"],
      "new-products": ["packaging"],
    };
    for (const [section, tabs] of Object.entries(sectionTabs)) {
      const article = articles[section as keyof typeof sectionTabs];
      const topics = article.topics ?? [];
      const expected = [...tabs, ...(linkedTopics[section] ?? [])];
      expect(new Set(topics.map((item) => item.id)), section).toEqual(new Set(expected));
      expect(topics).toHaveLength(expected.length);
      for (const topic of topics) {
        const original = `/${section}?tab=${topic.id}`;
        expect(topic.href).toBe(canonicalSectionAddress(original) ?? original);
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
        /\[Настройки → Параметры расчётов → ([^\]]+)\]/g,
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

const doca = [
  "home",
  "products",
  "tasks",
  "team",
  "sales",
  "insights",
  "reports",
  "advertising",
  "finance",
] as const;
const mainTopics = new Set([
  "home/overview",
  "products/registry",
  "products/matrix",
  "tasks/list",
  "team/people",
  "sales/overview",
  "insights/changes",
  "reports/saved",
  "reports/builder",
  "advertising/overview",
  "finance/pnl",
  "finance/close",
  "finance/expenses",
  "finance/requests",
]);

describe("справка DOCA", () => {
  it("содержит подробные статьи для 50 вкладок и отдельных экранов", () => {
    expect(doca.flatMap((id) => articles[id].topics ?? [])).toHaveLength(50);
    expect(articles.advertising.topics?.[0].href).toBe(
      "/sales?tab=ads&marketing=campaigns",
    );
    for (const section of doca) {
      for (const topic of articles[section].topics ?? []) {
        const address = `${section}/${topic.id}`;
        expect(topic.fields.length, address).toBeGreaterThanOrEqual(8);
        expect(topic.scenarios.length, address).toBeGreaterThanOrEqual(
          mainTopics.has(address) ? 3 : 2,
        );
        expect(topic.scenarios.length, address).toBeLessThanOrEqual(
          mainTopics.has(address) ? 6 : 3,
        );
        expect(topic.mistakes?.length, address).toBeGreaterThanOrEqual(2);
        expect(topic.mistakes?.length, address).toBeLessThanOrEqual(4);
        expect(Array.isArray(topic.faq), address).toBe(true);
        expect(topic.faq.length, address).toBeGreaterThanOrEqual(3);
        expect(topic.faq.length, address).toBeLessThanOrEqual(6);
        for (const scenario of topic.scenarios) {
          expect(scenario.steps.length, scenario.id).toBeGreaterThanOrEqual(3);
          expect(scenario.steps.length, scenario.id).toBeLessThanOrEqual(8);
          expect(scenario.result?.trim(), scenario.id).toBeTruthy();
          expect(scenario.shots?.length, scenario.id).toBeGreaterThanOrEqual(1);
          expect(scenario.shots?.length, scenario.id).toBeLessThanOrEqual(3);
          for (const shot of scenario.shots ?? []) {
            expect(shot.step, shot.id).toBeGreaterThanOrEqual(1);
            expect(shot.step, shot.id).toBeLessThanOrEqual(
              scenario.steps.length,
            );
          }
        }
      }
    }
  });

  it("содержит числовые примеры для основных расчётов", () => {
    for (const [section, tab] of [
      ["products", "registry"],
      ["sales", "abc"],
      ["sales", "elasticity"],
      ["finance", "pnl"],
      ["finance", "unit"],
      ["finance", "reconciliation"],
    ] as const) {
      const topic = articles[section].topics?.find((item) => item.id === tab);
      expect(topic?.example, `${section}/${tab}`).toMatch(/\d/);
    }
  });

  it("объявляет уникальные картинки и ведёт к шагам глав", () => {
    const topics = Object.values(articles).flatMap(
      (entry) => entry.topics ?? [],
    );
    const pictures = [
      ...topics.flatMap((topic) => [
        ...(topic.overview ? [topic.overview.id] : []),
        ...topic.scenarios.flatMap((scenario) =>
          scenarioPictures(scenario).map((shot) => shot.id),
        ),
      ]),
      ...guideSteps.flatMap((step) =>
        (step.shots ?? []).map((shot) => shot.id),
      ),
    ];
    expect(new Set(pictures).size).toBe(pictures.length);
    for (const id of pictures) expect(id).toMatch(/^[a-z0-9]+(?:-[a-z0-9]+)*$/);
    for (const chapter of guideSteps.filter((step) => step.shots)) {
      const count = chapter.blocks.reduce(
        (sum, block) => sum + ("items" in block ? block.items.length : block.kind === "table" ? block.rows.length : 0),
        0,
      );
      for (const shot of chapter.shots ?? []) {
        if (shot.step === undefined) continue;
        expect(shot.step, shot.id).toBeGreaterThanOrEqual(1);
        expect(shot.step, shot.id).toBeLessThanOrEqual(count);
      }
    }
  });

  it("показывает ролевые главы и содержит разбор типовых проблем", () => {
    const ids = (roles: string[]) =>
      visibleSteps(["products", "sales"], roles).map((step) => step.id);
    expect(ids(["head"])).toContain("first-setup");
    expect(ids(["head"]).indexOf("first-setup")).toBeLessThan(
      ids(["head"]).indexOf("start"),
    );
    expect(ids(["marketplace_manager"])).toContain("marketplace-manager");
    expect(ids(["marketplace_manager"])).not.toContain("first-setup");
    expect(ids(["designer"])).toContain("designer-work");
    const situations = guideSteps
      .find((step) => step.id === "problems")
      ?.blocks.flatMap((block) => (block.kind === "table" ? block.rows : []));
    expect(situations?.length).toBeGreaterThanOrEqual(30);
    expect(situations?.map(([symptom]) => symptom)).toEqual(
      expect.arrayContaining([
        "«Площадка ограничила запросы»",
        "«Выключен — нужна подписка или доступ»",
        "«Не проверялся»",
        "У последних дат «Последние дни ещё загружаются»",
        "Витрина показывает старую цену",
        "Ключ отклонён: адрес не разрешён",
      ]),
    );
  });
});
