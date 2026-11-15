import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { browserOrigin } from "./environment";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import model from "../src/lab/fixtures/real/model.json" with { type: "json" };
const output = resolve("../../docs/platform/reports/P1-images");
const tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const screens = [
  "day",
  "products",
  "product",
  "factory",
  "editor",
  "sales",
  "reports",
  "tables",
  "pnl",
  "tasks",
  "lab",
];
async function capture(page: Page, path: string) {
  await page.screenshot({ path, fullPage: false, animations: "disabled" });
  await page.screenshot({
    path: path.replace(".png", "-full.png"),
    fullPage: true,
    animations: "disabled",
  });
}
async function audit(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(tags).analyze();
  expect(
    result.violations.map((v) => ({
      id: v.id,
      nodes: v.nodes.map((n) => ({
        target: n.target,
        summary: n.failureSummary,
      })),
    })),
  ).toEqual([]);
}
async function local(page: Page) {
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== browserOrigin || url.pathname.startsWith("/api/"))
      throw Error("Non-local or API request in static snapshot prototype");
    return route.continue();
  });
}
async function select(page: Page, label: string, value: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: value, exact: true }).click();
}
async function ready(page: Page, screen: string) {
  await page.goto(screen === "lab" ? "/lab" : `/lab/screens/${screen}`);
  await page
    .locator(screen === "lab" ? ".font-proof" : `[data-screen="${screen}"]`)
    .waitFor();
  await page.evaluate(() => document.fonts.ready);
  if (
    ["day", "sales", "pnl", "product", "reports"].includes(screen) &&
    !(
      screen === "day" &&
      (await page.evaluate(
        () =>
          JSON.parse(localStorage.getItem("slimteam:lab:preferences") ?? "{}")
            .role === "designer",
      ))
    )
  )
    await page.locator(".chart svg").first().waitFor();
  if (screen === "editor")
    await page.locator(".editor-canvas canvas").first().waitFor();
  if (screen === "tables")
    await page.locator(".canvas-grid canvas").first().waitFor();
  if (screen === "lab") {
    for (const name of ["DataTable", "Grid", "Chart", "Kanban"]) {
      await page
        .locator(".component-grid > .card")
        .filter({
          has: page.getByRole("heading", { name: new RegExp(name + "$") }),
        })
        .scrollIntoViewIfNeeded();
    }
    await page.locator(".chart svg").first().waitFor();
    await page.evaluate(() => scrollTo(0, 0));
  }
  await page.locator("img").evaluateAll(async (elements) => {
    await Promise.all(
      elements.map(async (element) => {
        const img = element as HTMLImageElement;
        img.loading = "eager";
        await img.decode().catch(() => {});
      }),
    );
  });
}
async function prefs(
  page: Page,
  direction: string,
  theme: string,
  density = "comfort",
  role = "head",
) {
  await page.addInitScript(
    (p) => localStorage.setItem("slimteam:lab:preferences", JSON.stringify(p)),
    { direction, theme, density, role },
  );
}
for (const direction of ["a", "b"])
  for (const theme of ["light", "dark"])
    for (const width of [1440, 1920])
      for (const density of ["comfort", "compact"])
        for (const screen of density === "comfort"
          ? screens
          : ["products", "pnl"]) {
          test(`iteration3 ${screen} ${direction} ${theme} ${width} ${density}`, async ({
            page,
          }) => {
            await local(page);
            await page.setViewportSize({ width, height: 1000 });
            await prefs(page, direction, theme, density);
            const errors: string[] = [];
            page.on("pageerror", (e) => errors.push(e.message));
            await ready(page, screen);
            expect(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth + 1,
              ),
            ).toBe(true);
            await audit(page);
            expect(errors).toEqual([]);
            await expect(page.locator(".data-notice,.page-footer")).toHaveCount(
              0,
            );
            await expect(page.locator("nav")).not.toContainText(
              "Дизайн-лаборатория",
            );
            if (screen === "products")
              await expect(
                page.getByRole("table").locator("tbody tr"),
              ).toHaveCount(
                model.products.filter(
                  (p) => p.revenue !== null && p.revenue > 0,
                ).length,
              );
            if (screen === "tasks")
              await expect(page.locator(".virtual-task-list")).toHaveAttribute(
                "data-row-count",
                "40",
              );
            if (screen === "pnl")
              await expect(
                page
                  .getByRole("table", { name: "P&L: сентябрь и октябрь" })
                  .locator("tbody tr"),
              ).toHaveCount(15);
            if (screen === "lab")
              await expect(page).toHaveScreenshot(
                `iteration3-lab-${direction}-${theme}-${width}.png`,
                {
                  fullPage: false,
                  animations: "disabled",
                  maxDiffPixelRatio: 0.01,
                },
              );
            await mkdir(output, { recursive: true });
            await capture(
              page,
              `${output}/iteration3-${screen === "day" ? "day-head" : screen}-${direction}-${theme}-${width}-${density}.png`,
            );
          });
        }
for (const role of ["marketplace_manager", "designer"])
  for (const direction of ["a", "b"])
    for (const theme of ["light", "dark"])
      for (const width of [1440, 1920])
        test(`role ${role} ${direction} ${theme} ${width}`, async ({
          page,
        }) => {
          await local(page);
          await page.setViewportSize({ width, height: 1000 });
          await prefs(page, direction, theme, "comfort", role);
          await ready(page, "day");
          await audit(page);
          await capture(
            page,
            `${output}/iteration3-day-${role}-${direction}-${theme}-${width}-comfort.png`,
          );
        });
for (const width of [1280, 390])
  for (const theme of ["light", "dark"])
    for (const screen of [
      "day",
      "products",
      "pnl",
      "factory",
      "editor",
      "sales",
    ])
      test(`adaptation ${screen} ${theme} ${width}`, async ({ page }) => {
        await local(page);
        await page.setViewportSize({ width, height: 1000 });
        await prefs(page, "a", theme);
        await ready(page, screen);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
        ).toBe(true);
        await audit(page);
      });
for (const direction of ["a", "b"])
  for (const theme of ["light", "dark"])
    test(`workflow catalog inspector period ${direction} ${theme}`, async ({
      page,
    }) => {
      await local(page);
      await prefs(page, direction, theme);
      await ready(page, "products");
      const first = page.locator(".product-cell").first();
      await first.click();
      await expect(page.getByRole("dialog")).toContainText(
        model.products[0].name,
      );
      await audit(page);
      await page.keyboard.press("Escape");
      await expect(first).toBeFocused();
      await page.getByRole("table").locator("tbody tr").first().dblclick();
      await expect(page.locator("main h1")).toHaveText(model.products[0].name);
      await page.getByRole("link", { name: "Продажи", exact: true }).click();
      await expect(page.locator(".kpi").first()).toContainText("8,78");
      await select(page, "Период", "15.09–14.10");
      await expect(page.locator(".kpi").first()).toContainText("11,04");
      await select(page, "Период", "15.10–13.11");
      await page.getByRole("link", { name: "Товары", exact: true }).click();
      await page.getByRole("button", { name: "Плитки", exact: true }).click();
      await expect(page.locator(".real-product-tile:visible")).toHaveCount(
        model.products.filter((p) => p.revenue !== null && p.revenue > 0)
          .length,
      );
      await capture(
        page,
        `${output}/iteration3-products-tiles-${direction}-${theme}-1440-comfort.png`,
      );
      await page
        .getByRole("textbox", { name: "Название или артикул" })
        .fill(model.products[0].code!);
      await expect(page.locator(".real-product-tile:visible")).toHaveCount(1);
    });
for (const direction of ["a", "b"])
  for (const theme of ["light", "dark"])
    test(`factory five steps ${direction} ${theme}`, async ({ page }) => {
      await local(page);
      await prefs(page, direction, theme);
      await ready(page, "factory");
      await page.getByRole("button", { name: "Далее", exact: true }).click();
      await expect(
        page.getByRole("button", { name: "Далее", exact: true }),
      ).toBeDisabled();
      await page
        .getByRole("spinbutton", { name: "Масса нетто, г" })
        .fill("300");
      await page
        .getByRole("textbox", { name: "Состав", exact: true })
        .fill("Состав подтверждён по этикетке для локальной проверки");
      await page
        .getByRole("button", { name: "Подготовить пример текста" })
        .click();
      await page.screenshot({
        path: `${output}/iteration3-factory-step-2-${direction}-${theme}-1440.png`,
        fullPage: true,
      });
      await page.getByRole("button", { name: "Далее", exact: true }).click();
      await page.screenshot({
        path: `${output}/iteration3-factory-step-3-${direction}-${theme}-1440.png`,
        fullPage: true,
      });
      await page.getByRole("button", { name: "Далее", exact: true }).click();
      await audit(page);
      await page
        .getByRole("checkbox", { name: "Карточка проверена", exact: true })
        .check();
      await page.screenshot({
        path: `${output}/iteration3-factory-step-4-${direction}-${theme}-1440.png`,
        fullPage: true,
      });
      await page.getByRole("button", { name: "Далее", exact: true }).click();
      await page
        .getByRole("checkbox", { name: "Изменения проверены", exact: true })
        .check();
      await page
        .getByRole("button", { name: "Подтвердить сухой прогон", exact: true })
        .click();
      await expect(
        page.getByRole("button", {
          name: "Результат проверен · макет",
          exact: true,
        }),
      ).toBeDisabled();
      await page.screenshot({
        path: `${output}/iteration3-factory-step-5-${direction}-${theme}-1440.png`,
        fullPage: true,
      });
    });
for (const theme of ["light", "dark"])
  test(`editor 900x1200 keyboard and PNG ${theme}`, async ({ page }) => {
    await local(page);
    await prefs(page, "b", theme);
    await ready(page, "editor");
    await page
      .getByRole("textbox", { name: "Текст заголовка" })
      .fill("Инфографика товара");
    await page.locator(".editor-canvas").focus();
    await page.keyboard.press("ArrowRight");
    await expect(
      page.getByRole("spinbutton", { name: "Позиция слоя X" }),
    ).toHaveValue("68");
    const event = page.waitForEvent("download");
    await page.getByRole("button", { name: "Скачать PNG" }).click();
    const download = await event;
    const path = await download.path();
    const png = await readFile(path!);
    expect(png.readUInt32BE(16)).toBe(900);
    expect(png.readUInt32BE(20)).toBe(1200);
  });
test("10k grid editing AI progress and frame budget", async ({ page }) => {
  await local(page);
  await prefs(page, "a", "light");
  await ready(page, "tables");
  await page
    .locator(".canvas-grid .dvn-scroller")
    .dblclick({ position: { x: 340, y: 56 } });
  const input = page.getByRole("textbox", { name: "Значение ячейки" });
  await input.fill("220.50");
  await audit(page);
  await input.press("Enter");
  await page
    .locator(".canvas-grid .dvn-scroller")
    .dblclick({ position: { x: 340, y: 56 } });
  await expect(input).toHaveValue("220.50");
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: "Заполнить ИИ-колонку в макете" })
    .click();
  await expect(page.locator(".grid-toolbar [role=status]")).toHaveText(
    "В работе",
  );
  await page.getByRole("button", { name: "10 000 строк", exact: true }).click();
  const times = await page.evaluate(async () => {
    const el = document.querySelector(".dvn-scroller") as HTMLElement;
    const values: number[] = [];
    let last = performance.now();
    for (let i = 0; i < 30; i++) {
      el.scrollTop += 320;
      await new Promise(requestAnimationFrame);
      const now = performance.now();
      values.push(now - last);
      last = now;
    }
    return values;
  });
  const p95 = [...times].sort((a, b) => a - b)[Math.floor(times.length * 0.95)];
  expect(p95).toBeLessThan(50);
  await expect(page.locator(".grid-toolbar [role=status]")).toHaveText(
    "Готово",
  );
  await writeFile(
    resolve("../../docs/platform/reports/P1-iteration3-grid.json"),
    JSON.stringify(
      {
        rows: 10000,
        samples: times,
        p95FrameMs: p95,
        environment: "local Chromium; no throttle",
      },
      null,
      2,
    ),
  );
});
for (const theme of ["light", "dark"])
  test(`keyboard font dialogs toasts offline ${theme}`, async ({
    page,
    context,
  }) => {
    await local(page);
    await prefs(page, "b", theme);
    await ready(page, "lab");
    await expect(page.getByTestId("cyrillic-proof")).toHaveText(
      "Остаток, пространство, контент, которые, строка, тт",
    );
    expect(
      await page
        .getByTestId("cyrillic-proof")
        .evaluate((el) => getComputedStyle(el).fontFeatureSettings),
    ).not.toContain("cv11");
    await page
      .getByRole("button", { name: "Открыть диалог", exact: true })
      .click();
    await expect(
      page.getByRole("textbox", { name: "Название", exact: true }),
    ).toBeFocused();
    await audit(page);
    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("button", { name: "Открыть диалог", exact: true }),
    ).toBeFocused();
    for (const [trigger, text] of [
      ["Показать уведомление", "Изменения сохранены в макете"],
      ["Информация · пример", "Информация · пример"],
      ["Внимание · пример", "Внимание · пример"],
      ["Ошибка · пример", "Ошибка · пример"],
    ]) {
      await page.getByRole("button", { name: trigger, exact: true }).click();
      const toast = page
        .locator("[data-sonner-toast]")
        .filter({ hasText: text });
      await expect(toast).toHaveCSS("opacity", "1");
      await audit(page);
      await toast
        .getByRole("button", { name: "Закрыть уведомление", exact: true })
        .click();
      await expect(toast).toHaveCount(0);
    }
    await page.evaluate(() => navigator.serviceWorker.ready);
    await expect
      .poll(() =>
        page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
      )
      .toBe(true);
    const cdp = await context.newCDPSession(page);
    await cdp.send("Page.enable");
    expect(
      (await cdp.send("Page.getInstallabilityErrors")).installabilityErrors,
    ).toEqual([]);
    await context.setOffline(true);
    await page.reload();
    await expect(page.getByTestId("cyrillic-proof")).toBeVisible();
    await context.setOffline(false);
  });
test("reduced motion skips view transition and table twin keeps null", async ({
  page,
}) => {
  await local(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript(() => {
    let calls = 0;
    const original = document.startViewTransition?.bind(document);
    if (original)
      document.startViewTransition = ((
        ...args: Parameters<typeof original>
      ) => {
        calls++;
        return original(...args);
      }) as typeof document.startViewTransition;
    Object.defineProperty(window, "transitionCalls", { get: () => calls });
  });
  await prefs(page, "a", "light");
  await ready(page, "sales");
  await page
    .getByRole("button", { name: "Таблица данных", exact: true })
    .click();
  await expect(page.locator(".chart-table tbody tr")).toHaveCount(30);
  await page.getByRole("link", { name: /^Задачи/ }).click();
  expect(
    await page.evaluate(() => Reflect.get(window, "transitionCalls")),
  ).toBe(0);
});
for (const theme of ["light", "dark"])
  test(`reports reconcile net revenue and retain missing daily units ${theme}`, async ({
    page,
  }) => {
    await local(page);
    await prefs(page, "a", theme);
    await ready(page, "reports");
    await select(page, "Измерение", "Дата");
    await page
      .getByRole("button", { name: "Таблица данных", exact: true })
      .click();
    await expect(page.locator(".chart-table tbody tr")).toHaveCount(30);
    const sum = await page
      .locator(".chart-table tbody td")
      .evaluateAll((cells) =>
        cells.reduce(
          (s, cell) =>
            s + Number(cell.textContent!.replace(/\s/g, "").replace(",", ".")),
          0,
        ),
      );
    expect(sum).toBeCloseTo(Number(model.sales.total.current.net), 2);
    await page.getByRole("tab", { name: "KPI", exact: true }).click();
    await expect(page.locator(".kpi")).toContainText("8,78");
    await select(page, "Метрика", "Продано, шт.");
    await page.getByRole("tab", { name: "Сводная", exact: true }).click();
    await expect(
      page.getByRole("table").getByText("Нет данных", { exact: true }),
    ).toHaveCount(5);
  });
test("tasks create local row and move through kanban without API", async ({
  page,
}) => {
  await local(page);
  await prefs(page, "b", "light");
  await ready(page, "tasks");
  await page
    .getByRole("button", { name: "Создать задачу", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "Название задачи", exact: true })
    .fill("Проверить инфографику");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Создать задачу", exact: true })
    .click();
  await page.locator(".virtual-task-list").evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  await expect(page.locator(".row-new")).toContainText("Проверить инфографику");
  await expect(page.locator(".row-new")).toContainText("16.11.2026");
  await page.getByRole("tab", { name: "Канбан", exact: true }).click();
  const item = page
    .locator(".kanban-item")
    .filter({ hasText: "Проверить инфографику" });
  await item.getByRole("button", { name: "Следующий статус →" }).click();
  await expect(
    page.locator(".kanban-column").filter({
      has: page.getByRole("heading", { name: "В работе", exact: true }),
    }),
  ).toContainText("Проверить инфографику");
});
