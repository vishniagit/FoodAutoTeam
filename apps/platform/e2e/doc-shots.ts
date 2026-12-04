import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, type Locator, type Page } from "@playwright/test";
import { articles } from "../src/help/articles";
import {
  scenarioPictures,
  type Scenario,
  type Shot,
  type Topic,
} from "../src/help/article";
import { guideSteps } from "../src/sections/settings/guide-content";
import type { ShotSize } from "../src/help/shot-manifest";

const repo = fileURLToPath(new URL("../../..", import.meta.url));
const work = process.env.TMPDIR!;
const selectors = {
  transient:
    ".skeleton, .skeleton-wrap, .ai-spinner, [aria-busy=true], [data-sonner-toast], .p23-tour, [role=progressbar]",
  empty: ".empty, [data-empty=true]",
};
export const content = (page: Page) => page.locator("main#content");
export const screen = (page: Page) =>
  content(page).locator(".p23-route:not([hidden])");
type Box = { x: number; y: number; width: number; height: number };
export type Frame = {
  section: string;
  topic: Pick<Topic, "id" | "href">;
  scenario?: Scenario;
  shot: Shot;
  step?: number;
  overview: boolean;
};

export function frames() {
  const entries: Frame[] = [];
  for (const [section, article] of Object.entries(articles)) {
    for (const topic of article.topics ?? []) {
      if (topic.overview)
        entries.push({ section, topic, shot: topic.overview, overview: true });
      for (const scenario of topic.scenarios) {
        for (const shot of scenarioPictures(scenario)) {
          if (
            shot.step !== undefined &&
            (!Number.isInteger(shot.step) ||
              shot.step < 1 ||
              shot.step > scenario.steps.length)
          )
            throw new Error(`${shot.id}: номер шага вне сценария`);
          const step = shot.step ?? scenario.steps.length;
          entries.push({
            section,
            topic,
            scenario,
            shot,
            step,
            overview: false,
          });
        }
      }
    }
  }
  const guideRoutes: Record<string, string> = {
    "guide-first-setup-streams": "/settings?tab=synchronizations",
    "guide-first-setup-tags": "/settings?tab=dictionaries",
    "guide-first-setup-site": "/settings?tab=site",
    "guide-marketplace-morning-attention": "/products?tab=registry",
    "guide-marketplace-end-queue": "/autopilot?tab=queue",
    "guide-management-dashboard": "/reports?tab=dashboards",
    "guide-management-closing": "/finance?tab=close",
    "guide-designer-queue": "/factory?tab=queue",
    "guide-designer-export": "/editor",
    "guide-problems-marketplace-limit": "/settings?tab=synchronizations",
    "guide-problems-provisional-days": "/sales?tab=overview",
  };
  for (const chapter of guideSteps) {
    for (const shot of chapter.shots ?? []) {
      const href = guideRoutes[shot.id];
      if (!href) throw new Error(`${shot.id}: у кадра инструкции нет маршрута`);
      entries.push({
        section: "guide",
        topic: { id: chapter.id, href },
        shot,
        step: shot.step,
        overview: false,
      });
    }
  }
  const ids = new Set<string>();
  for (const { shot } of entries) {
    for (const id of shot.mobile ? [shot.id, shot.id + "-m"] : [shot.id]) {
      if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id) || ids.has(id))
        throw new Error(`Недопустимый или повторяющийся ID: ${id}`);
      ids.add(id);
    }
  }
  return entries;
}

export async function waitForScreen(page: Page) {
  await expect(screen(page)).toBeVisible();
  await expect(
    screen(page).locator(selectors.transient).filter({ visible: true }).first(),
  ).toBeHidden();
  await page.evaluate(async () => {
    await document.fonts.ready;
    // Let layout, canvas charts and freshly mounted images paint.
    await new Promise<void>((done) =>
      requestAnimationFrame(() => requestAnimationFrame(() => done())),
    );
  });
}

export async function defects(
  page: Page,
  box: Box,
  allowEmpty = false,
  allowDialog = false,
) {
  return page.evaluate(
    ({ box, selectors, allowEmpty, allowDialog }) => {
      const intersects = (element: Element) => {
        const style = getComputedStyle(element);
        if (
          style.visibility !== "visible" ||
          style.opacity === "0" ||
          element.closest("[hidden]")
        )
          return false;
        const rect = element.getBoundingClientRect();
        return (
          rect.width > 0 &&
          rect.height > 0 &&
          rect.x < box.x + box.width &&
          rect.right > box.x &&
          rect.y < box.y + box.height &&
          rect.bottom > box.y
        );
      };
      const issues = [];
      const dialog = [
        ...document.querySelectorAll("dialog[open], [role=dialog]"),
      ].find(intersects);
      const transients = dialog
        ? [
            ...dialog.querySelectorAll(selectors.transient),
            ...document.querySelectorAll("[data-sonner-toast]"),
          ]
        : [...document.querySelectorAll(selectors.transient)];
      for (const element of transients.filter(intersects))
        issues.push(
          "загрузка или тост: " +
            (element.className ||
              element.getAttribute("aria-label") ||
              element.textContent?.trim() ||
              element.tagName),
        );
      if (dialog && !allowDialog) issues.push("открыт посторонний диалог");
      const area = dialog ?? document.querySelector("main#content");
      if (!area) return [...issues, "нет области контента"];
      const sourceError = [
        ...area.querySelectorAll("p, span, h1, h2, h3, h4, h5, [role=alert]"),
      ].find(
        (element) =>
          !element.firstElementChild &&
          intersects(element) &&
          !element.closest(".p18-stream-state, thead, .kpi") &&
          /(?:^Ошибка[!.]?$|^(?:Ошибка|Нет связи)\s*[:.]|Не удалось выполнить запрос|^Нет связи$|^Готовим данные[.…]*$|^Подготовка данных заняла больше времени)/iu.test(
            element.textContent?.trim() ?? "",
          ),
      );
      if (sourceError) issues.push(sourceError.textContent?.trim());
      if (!allowEmpty) {
        for (const element of area.querySelectorAll(selectors.empty)) {
          if (intersects(element))
            issues.push("пустое состояние: " + element.textContent?.trim());
        }
      }
      return [...new Set(issues)];
    },
    { box, selectors, allowEmpty, allowDialog },
  );
}

export async function frameBounds(page: Page, target?: Locator): Promise<Box> {
  const viewport = page.viewportSize()!;
  const main = await content(page).boundingBox();
  if (!main) throw new Error("Не найдена область main#content");
  if (!target) {
    const x = Math.max(0, Math.ceil(main.x));
    const y = Math.max(0, Math.ceil(main.y));
    return {
      x,
      y,
      width: Math.floor(Math.min(viewport.width - x, main.width)),
      height: Math.floor(Math.min(viewport.height - y, main.height, 900)),
    };
  }
  const bounds = await target.evaluate((element) => {
    const toBox = (node: Element) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return { x, y, width, height };
    };
    const container = element.closest(
      'dialog,[role="dialog"],.card,.panel,.filter-bar,.popover,.side-panel,[data-state="open"][role="listbox"],.page-header',
    );
    return {
      target: toBox(element),
      frame: toBox(container ?? element),
      inDialog: !!element.closest('dialog, [role="dialog"]:not(.popover)'),
      inSidebar: !!element.closest("aside.sidebar"),
    };
  });
  const padding = 24;
  if (bounds.inSidebar) {
    const x = Math.max(0, Math.floor(bounds.target.x - padding));
    const y = Math.max(0, Math.floor(bounds.target.y - padding));
    return {
      x,
      y,
      width: Math.min(viewport.width, Math.ceil(bounds.target.x + bounds.target.width + padding)) - x,
      height: Math.min(viewport.height, Math.ceil(bounds.target.y + bounds.target.height + padding)) - y,
    };
  }
  const left = bounds.inDialog ? 0 : Math.max(0, Math.ceil(main.x));
  const right = Math.min(
    viewport.width,
    bounds.inDialog ? viewport.width : Math.floor(main.x + main.width),
  );
  const top = bounds.inDialog ? 0 : Math.max(0, Math.ceil(main.y));
  const width = Math.floor(
    Math.min(
      right - left,
      Math.max(
        viewport.width > 720 ? 720 : 0,
        bounds.frame.width + 2 * padding,
      ),
    ),
  );
  const x = Math.max(
    left,
    Math.min(
      right - width,
      Math.floor(bounds.frame.x + (bounds.frame.width - width) / 2),
    ),
  );
  const y = Math.max(
    top,
    Math.floor(Math.max(bounds.frame.y - 8, bounds.target.y - 360)),
  );
  const end = Math.min(
    viewport.height,
    Math.ceil(
      Math.max(
        bounds.frame.y + bounds.frame.height + padding,
        bounds.target.y + bounds.target.height + (bounds.inDialog ? padding : 84),
      ),
    ),
  );
  return { x, y, width, height: end - y };
}

async function markTarget(
  page: Page,
  target: Locator,
  step: number,
  frame: Box,
) {
  const box = await target.boundingBox();
  if (!box) throw new Error("Цель кадра не видна");
  if (
    box.x >= frame.x + frame.width ||
    box.x + box.width <= frame.x ||
    box.y >= frame.y + frame.height ||
    box.y + box.height <= frame.y
  )
    throw new Error("Цель находится за пределами кадра");
  await page.evaluate(
    ({ box, step, frame }) => {
      const left = Math.max(frame.x + 3, box.x - 3);
      const top = Math.max(frame.y + 3, box.y + 2);
      const right = Math.min(frame.x + frame.width - 3, box.x + box.width + 3);
      const bottom = Math.min(
        frame.y + frame.height - 3,
        box.y + box.height + 3,
      );
      const marker = document.createElement("div");
      marker.id = "doc-shot-marker";
      marker.setAttribute("aria-hidden", "true");
      Object.assign(marker.style, {
        position: "fixed",
        zIndex: "2147483647",
        pointerEvents: "none",
        left: `${left}px`,
        top: `${top}px`,
        width: `${right - left}px`,
        height: `${bottom - top}px`,
        outline: "3px solid var(--accent, #305b37)",
        borderRadius: "var(--radius-control)",
      });
      const badge = document.createElement("span");
      const hasLeftGutter = left - frame.x >= 31;
      const hasTopGutter = top - frame.y >= 31;
      badge.textContent = String(step);
      Object.assign(badge.style, {
        position: "absolute",
        top: !hasLeftGutter && hasTopGutter ? "-28px" : "4px",
        left: hasLeftGutter ? "-28px" : "auto",
        right: hasLeftGutter ? "auto" : "4px",
        width: "24px",
        height: "24px",
        borderRadius: "50%",
        background: "var(--accent, #305b37)",
        color: "var(--accent-on, white)",
        font: "600 14px/24px system-ui",
        textAlign: "center",
      });
      marker.append(badge);
      (document.querySelector("dialog[open]") ?? document.body).append(marker);
    },
    { box, step, frame },
  );
}

export async function capture(
  page: Page,
  id: string,
  output: string,
  target?: Locator,
  step?: number,
  allowEmpty = false,
) {
  await waitForScreen(page);
  if (target) {
    await target.scrollIntoViewIfNeeded();
    await page.mouse.move(0, 0);
  }
  const box = await frameBounds(page, target);
  if (box.width <= 0 || box.height <= 0)
    throw new Error("Область кадра находится вне окна");
  const allowDialog = target
    ? await target.evaluate(
        (element) => !!element.closest('dialog,[role="dialog"],.period-picker'),
      )
    : false;
  await expect
    .poll(() => defects(page, box, allowEmpty, allowDialog), { timeout: 12_000 })
    .toEqual([]);
  if (target && step) await markTarget(page, target, step, box);
  let png: Buffer;
  try {
    png = await page.screenshot({
      clip: box,
      animations: "disabled",
      caret: "hide",
      scale: "css",
      timeout: 8_000,
    });
  } finally {
    if (target)
      await page
        .locator("#doc-shot-marker")
        .evaluate((marker) => marker.remove())
        .catch(() => {});
  }
  const file = join(output, id + ".webp");
  const data = execFileSync(
    join(repo, ".venv/bin/python"),
    [
      "-c",
      `
from io import BytesIO
from pathlib import Path
from PIL import Image
import json, sys

image = Image.open(BytesIO(sys.stdin.buffer.read())).convert("RGB")
for quality in (93, 86, 78, 67, 55, 42, 32):
    buffer = BytesIO()
    image.save(buffer, "WEBP", quality=quality, method=4)
    if buffer.tell() <= 120_000:
        Path(sys.argv[1]).write_bytes(buffer.getvalue())
        print(json.dumps(dict(w=image.width, h=image.height, bytes=buffer.tell())))
        break
else:
    raise SystemExit("WebP превышает 120 КБ")
`,
      file,
    ],
    { input: png },
  );
  return JSON.parse(data.toString()) as ShotSize;
}

export function publishPictures(latest: Record<string, ShotSize>) {
  const temp = join(work, "shots");
  const output = resolve(process.env.DOC_SHOTS!);
  const production = resolve(repo, "apps/platform/public/help");
  const manifest =
    output === production
      ? resolve(repo, "apps/platform/src/help/shot-manifest.ts")
      : join(output, "shot-manifest.ts");
  mkdirSync(output, { recursive: true });
  const previous: Record<string, ShotSize> = {};
  try {
    const source = readFileSync(manifest, "utf8");
    const assignment = source.indexOf(
      "= {",
      source.indexOf("export const shotManifest"),
    );
    if (assignment < 0) throw new Error("Некорректный манифест иллюстраций");
    Object.assign(
      previous,
      JSON.parse(
        source
          .slice(assignment + 2)
          .trim()
          .replace(/;$/, ""),
      ),
    );
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
  }
  const pictures = Object.fromEntries(
    Object.entries({ ...previous, ...latest }).sort(([a], [b]) =>
      a.localeCompare(b, "en"),
    ),
  );
  if (
    Object.values(pictures).reduce((sum, entry) => sum + entry.bytes, 0) >
    30_000_000
  )
    throw new Error("Кадры справки превышают 30 МБ");
  for (const id of Object.keys(latest))
    writeFileSync(
      join(output, id + ".webp"),
      readFileSync(join(temp, id + ".webp")),
    );
  const lines = Object.entries(pictures).map(
    ([id, entry]) => `  "${id}": ${JSON.stringify(entry)},`,
  );
  if (lines.length)
    lines[lines.length - 1] = lines[lines.length - 1].slice(0, -1);
  writeFileSync(
    manifest,
    [
      "// Generated by e2e/doc-run.sh shots.",
      "export type ShotSize = { w: number; h: number; bytes: number };",
      "",
      "export const shotManifest: Readonly<Record<string, ShotSize>> = {",
      ...lines,
      "};",
      "",
    ].join("\n"),
  );
  console.log(`Манифест: ${Object.keys(pictures).length} WebP, ${output}`);
}
