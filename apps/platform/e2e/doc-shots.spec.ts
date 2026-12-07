import { appendFileSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { stripVTControlCharacters } from "node:util";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import {
  canonicalSectionAddress,
  sectionTabs,
} from "../src/experience/section-routing";
import { articleText, helpAddress } from "../src/help/article";
import { articles } from "../src/help/articles";
import { guideSteps } from "../src/sections/settings/guide-content";
import type { ShotSize } from "../src/help/shot-manifest";
import type { components } from "../src/api/schema";
import { issueShopKey, prepareStep, shopRowAction } from "./doc-flows";
import {
  capture,
  frameBounds,
  defects,
  frames,
  publishPictures,
  screen,
  waitForScreen,
} from "./doc-shots";

const origin = process.env.DOC_ORIGIN!;
const output = join(process.env.TMPDIR!, "shots");
const shotResult = process.env.DOC_SHOTS_RESULT;
const externalAccess = process.env.DOC_EXT1_SCENARIOS === "1";
const desktop = { width: 1440, height: 900 };
const mobile = { width: 390, height: 844 };
const localChanges = new Set([
  "/api/v3/me/prefs",
  "/api/v3/views",
  "/api/v3/products/matrix/preview",
  "/api/v3/products/matrix/apply",
  "/api/v3/imports/inspect",
  "/api/v3/imports/preview",
  "/api/v3/products/catalog/import/apply",
  "/api/v3/supply/procurement/orders/preview",
  "/api/v3/supply/procurement/parameters/bulk/preview",
  "/api/v3/settings/site/clients/check",
  "/api/v3/settings/site/clients/profile-preview",
  "/api/v3/settings/calendar/preview",
  "/api/v3/reports/query",
  "/api/v3/reports",
  "/api/v3/finance/rules/preview",
  "/api/v3/finance/imports/preview",
  "/api/v3/expenses/rules/preview",
  "/api/v3/finance/cost-import/preview",
  "/api/v3/factory/products/doc-candidate/validate",
  "/api/v3/tables/system%3Aproducts/copy",
  "/api/v3/tables/system:products/copy",
  "/api/v3/reports/query-batch",
  "/api/v3/dashboards/doc-dashboard/data",
  "/api/v3/reports/chart-guidance",
  "/api/v3/explain",
  "/api/v3/feedback/send", // Creates the local preview. The confirmation route is outside this allowlist.
  "/api/v3/automations/trial",
  "/api/v3/autopilot/rules/doc-reply-rule/trial",
  "/api/v3/autopilot/rules/doc-rule-0/trial",
  "/api/v3/settings/calculations/import/preview",
  "/api/v3/dictionaries/cash/packaging_extra/merge-preview",
  "/api/v3/finance/advanced/calculations/products/issues/preview",
  "/api/v3/interaction/tasks/doc-task-4",
]);
if (process.env.DOC_PROFILE === "shop") {
  localChanges.add("/api/v3/settings/site/clients");
  localChanges.add("/api/v3/settings/site/shop/products");
}
if (externalAccess) {
  localChanges.add("/api/v3/settings/api-tokens");
  localChanges.add("/api/v3/settings/webhooks");
}
if (process.env.DOC_PROFILE === "aig") localChanges.add("/api/v3/settings/ai/global");
if (process.env.DOC_PROFILE === "ux4") {
  localChanges.add("/api/v3/finance/source-runs/doc-tonya-run/apply");
}

async function signIn(context: BrowserContext, role = "head") {
  await context.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort("blockedbyclient");
    if (
      !["GET", "HEAD"].includes(request.method()) &&
      !localChanges.has(url.pathname) &&
      !(externalAccess && request.method() === "POST" &&
        /^\/api\/v3\/settings\/webhooks\/[a-f0-9-]+\/test$/.test(url.pathname)) &&
      !(["docs", "ux4"].includes(process.env.DOC_PROFILE ?? "") &&
        request.method() === "POST" &&
        /^\/api\/v3\/(?:autopilot\/decisions\/doc-decision-[a-z0-9-]+\/(?:defer|return)|settings\/integrations\/streams\/[a-z0-9_-]+\/request)$/.test(url.pathname)) &&
      !(process.env.DOC_PROFILE === "shop" && request.method() === "PUT" &&
        /^\/api\/v3\/settings\/site\/clients\/[a-z0-9-]+$/i.test(url.pathname))
    )
      return route.abort("blockedbyclient");
    return route.continue();
  });
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      maxRedirects: 0,
      headers: { Origin: origin },
      data: { login: "doc-" + role, password: "doc-local-fixture-only" },
    },
  );
  expect(response.ok(), await response.text()).toBe(true);
}

async function openPage(page: Page, path: string) {
  const response = await page.goto(path, { waitUntil: "domcontentloaded" });
  if (response) expect(response.status()).toBe(200);
  await waitForScreen(page);
  const tour = page.locator(".p23-tour-progress").filter({ visible: true });
  if (await tour.count())
    await tour.getByRole("button", { name: "Пропустить" }).click();
  const next = new URL(path, origin);
  const current = new URL(page.url());
  expect(current.pathname).toBe(next.pathname);
  expect(current.hash).toBe(next.hash);
  for (const [key, value] of next.searchParams)
    expect(current.searchParams.get(key)).toBe(value);
}

const moscowMonth = () =>
  new Date()
    .toLocaleString("sv-SE", {
      year: "numeric",
      month: "2-digit",
      timeZone: "Europe/Moscow",
    })
    .replaceAll(" ", "-");

async function reviewOverview(page: Page, id: string) {
  const path = process.env.DOC_REVIEW;
  if (!path?.startsWith("/tmp/codex-DOCS-")) return;
  const review = await screen(page).evaluate((element) => {
    const area = document.querySelector("main#content")!.getBoundingClientRect();
    const visible = (node: Element) => {
      const box = node.getBoundingClientRect();
      return box.width > 0 && box.height > 0 && box.bottom > area.top &&
        box.top < innerHeight && box.right > area.left && box.left < innerWidth;
    };
    const empty = Array.from(element.querySelectorAll("p, td, [data-empty=true], .empty, .kpi"))
      .filter(visible)
      .map((node) => node.textContent?.trim())
      .filter((value) => value && /^(?:[—–-]$|нет данных|ничего не найдено)|нет загруженных данных/i.test(value));
    return { empty, text: (element as HTMLElement).innerText.slice(0, 5000) };
  });
  appendFileSync(path, JSON.stringify({ id, ...review }) + "\n");
}

async function prepareExample(page: Page, address: string) {
  const url = new URL(address, origin);
  const tab = url.searchParams.get("tab");
  if (url.pathname === "/settings" && url.searchParams.get("sitePane") === "shop")
    await expect(screen(page).getByRole("heading", { name: "Товары для магазина" })).toBeVisible();
  if (url.pathname === "/reports" && tab === "builder") {
    await screen(page)
      .getByRole("button", { name: "Продажи по товарам", exact: true })
      .click();
    await waitForScreen(page);
  }
  if (url.pathname === "/team" && tab === "chats") {
    await screen(page)
      .getByRole("button", { name: /^Запуск линии без сахара/ })
      .click();
    await waitForScreen(page);
  }
  if (
    url.pathname === "/editor" && !url.searchParams.has("sku") &&
    tab === "packaging"
  ) {
    await screen(page).getByRole("combobox", { name: "Выбрать товар" }).click();
    await page
      .getByRole("option", {
        name: "TO-152 · Арахис с морской солью",
        exact: true,
      })
      .click();
    await waitForScreen(page);
  }
  if (url.pathname !== "/finance") return;
  if (tab === "source")
    await openPage(page, "/finance?tab=source&group=result");
  if (tab === "close")
    await openPage(page, "/finance?tab=close&month=" + moscowMonth());
  if (tab === "calculations") {
    await screen(page)
      .getByRole("combobox", { name: "Товар", exact: true })
      .click();
    await page
      .getByRole("option", {
        name: "TO-151 · Арахис печёный с паприкой",
        exact: true,
      })
      .click();
  }
}

async function prepareOverview(page: Page, address: string) {
  if (["/sales?tab=overview", "/sales?tab=abc", "/insights?tab=changes"].includes(address)) {
    const [year, month] = moscowMonth().split("-").map(Number);
    const closed = new Date(Date.UTC(year, month - 2, 1)).toISOString().slice(0, 7);
    await openPage(page, `${address}&period=${closed}`);
  }
  if (address === "/sales?tab=trends")
    await openPage(page, `${address}&period=90d&provider=wb&compare=none`);
  if (address === "/sales?tab=elasticity")
    await openPage(page, `${address}&period=90d&provider=wb`);
  if (address === "/supply?tab=replenishment") {
    const registry = screen(page).locator('[data-table-id="supply.replenishment"]').first();
    await expect(registry).toBeVisible();
    await registry.evaluate((table) => table.scrollIntoView({ block: "start" }));
  }
}

function monitor(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (
      url.origin === origin &&
      ((url.pathname.startsWith("/api/") && response.status() >= 500) ||
        (url.pathname.startsWith("/public/") && response.status() >= 400))
    )
      errors.push(
        `${response.request().method()} ${url.pathname}: ${response.status()}`,
      );
  });
  return errors;
}

async function inspect(page: Page, failure: unknown, id?: string) {
  const detail = failure instanceof Error ? failure.message : String(failure);
  if (!process.env.DOC_DEBUG) return detail;
  const debug = await screen(page)
    .innerText({ timeout: 600 })
    .catch(() => "");
  if (process.env.DOC_DEBUG.startsWith("/tmp/codex-DOCS-")) {
    const controls = await page.evaluate(() =>
      [
        ...document.querySelectorAll(
          ".p23-route:not([hidden]) :is(button,h1,h2,h3,h4,input,select,summary,[role=tab]), [role=dialog] :is(button,input,h2,h3)",
        ),
      ]
        .filter((el) => el.getClientRects().length > 0)
        .slice(0, 180)
        .map((el) => [
          el.tagName,
          el.getAttribute("aria-label"),
          el.getAttribute("placeholder"),
          el.textContent?.trim().slice(0, 110),
        ]),
    );
    appendFileSync(
      process.env.DOC_DEBUG,
      JSON.stringify({
        id,
        url: page.url(),
        detail,
        controls,
        text: debug.slice(0, 3300),
      }) + "\n",
    );
  }
  const overlay = await page
    .getByRole("dialog")
    .last()
    .innerText({ timeout: 350 })
    .catch(() => "");
  return (
    detail +
    "\n" +
    debug.slice(0, 1350).replaceAll("\n", " | ") +
    (overlay
      ? "\nДиалог: " + overlay.slice(0, 500).replaceAll("\n", " | ")
      : "")
  );
}

function recordShot(event: { total: number } | { id: string; error?: string }) {
  if (shotResult) appendFileSync(shotResult, JSON.stringify(event) + "\n");
}

test("учебные иллюстрации и обход справки", async ({ page, context, browser }) => {
  const errors = monitor(page);
  const failures: string[] = [];
  const shots = frames();
  const overview = shots.filter((frame) => frame.overview);
  if (process.env.DOC_MODE === "check") {
    await signIn(context);
    const routes = new Set(overview.map(({ topic }) => topic.href));
    for (const [section, tabs] of Object.entries(sectionTabs)) {
      for (const tab of tabs) routes.add(`/${section}?tab=${tab}`);
    }
    for (const route of routes) {
      try {
        errors.length = 0;
        await openPage(page, route);
        await prepareExample(page, route);
        await waitForScreen(page);
        const box = await frameBounds(page);
        let issues: (string | undefined)[] = [];
        try {
          await expect
            .poll(
              async () => {
                issues = [...(await defects(page, box)), ...errors];
                return issues;
              },
              { timeout: 3_000 },
            )
            .toEqual([]);
        } catch {
          throw new Error(issues.join(" · "));
        }
      } catch (error) {
        failures.push(route + " — " + (await inspect(page, error)));
      }
    }
    for (const { section, topic } of overview) {
      const address = helpAddress(section, topic.id);
      try {
        errors.length = 0;
        await openPage(page, address);
        await expect(
          screen(page).locator(`h3[id="${section}-${topic.id}"]`),
        ).toBeVisible();
        await expect(screen(page).getByTestId("help-article")).toBeVisible();
        expect(errors).toEqual([]);
      } catch (error) {
        failures.push(address + " — " + (await inspect(page, error)));
      }
    }
    console.log(
      `Обход: ${routes.size} рабочих адресов и ${overview.length} адресов справки`,
    );
  } else {
    const filter = process.env.DOC_FILTER?.split(",").filter(Boolean);
    const matches = (id: string) => {
      if (id.startsWith("settings-external-access-") && !externalAccess) return false;
      if (filter?.length) return filter.some((token) =>
        token.endsWith("*") ? id.startsWith(token.slice(0, -1)) : id === token,
      );
      const shopShot = /^(shop|site)-/.test(id);
      if (process.env.DOC_PROFILE === "shop") return shopShot;
      if (process.env.DOC_PROFILE === "docs") return !shopShot;
      return true;
    };
    const pending = shots.map((frame) => ({
      ...frame,
      ids: [frame.shot.id, ...(frame.shot.mobile ? [frame.shot.id + "-m"] : [])]
        .filter((id) => matches(id) || (frame.overview && filter?.includes("overviews"))),
    }));
    const total = pending.reduce((sum, frame) => sum + frame.ids.length, 0);
    recordShot({ total });
    expect(total, "Фильтр не нашёл ни одного кадра").toBeGreaterThan(
      0,
    );
    await signIn(context);
    mkdirSync(output, { recursive: true });
    const captured: Record<string, ShotSize> = {};
    const original = await context.request.get(origin + "/api/v3/me", {
      maxRedirects: 0,
    });
    expect(original.ok()).toBe(true);
    const { prefs } = (await original.json()) as {
      prefs: Record<string, unknown>;
    };
    let usedScreen = false;
    let changedPrefs = false;
    page.on("request", (request) => {
      if (
        request.method() === "PUT" &&
        request.url() === origin + "/api/v3/me/prefs"
      )
        changedPrefs = true;
    });

    for (const { topic, scenario, shot, step, overview, ids } of pending) {
      for (const id of ids) {
        try {
          if (usedScreen) {
            if (new URL(page.url()).origin === origin) {
              await page.evaluate(() => {
                localStorage.clear();
                sessionStorage.clear();
              });
            }
            await page.goto("about:blank");
            if (changedPrefs) {
              const restored = await context.request.put(
                origin + "/api/v3/me/prefs",
                {
                  maxRedirects: 0,
                  headers: { Origin: origin },
                  data: prefs,
                },
              );
              expect(restored.ok()).toBe(true);
              changedPrefs = false;
            }
          }
          usedScreen = true;
          errors.length = 0;
          await page.setViewportSize(id === shot.id ? desktop : mobile);
          if (/^settings-(?:ai-|system-|platform-health-)/.test(shot.id)) {
            await signIn(context, "admin");
            await page.goto("about:blank");
          }
          await openPage(page, shot.href ?? topic.href);
          if (
            overview ||
            /^(?:report-build$|finance-(?:source|calculations|close-close-blockers)|(?:editor|new-products)-packaging)/.test(
              shot.id,
            )
          )
            await prepareExample(page, topic.href);
          const target = overview
            ? undefined
            : await prepareStep(page, shot, scenario?.steps[(step ?? 1) - 1]);
          if (overview) {
            await prepareOverview(page, topic.href);
            await reviewOverview(page, id);
          }
          const allowEmpty =
            !overview && /пустое состояние|нет данных|пропуск данных/i.test(shot.target);
          const size = await capture(
            page,
            id,
            output,
            target,
            step,
            allowEmpty,
          );
          expect(errors).toEqual([]);
          captured[id] = size;
          recordShot({ id });
          console.log(`OK ${id} ${size.w}×${size.h} ${size.bytes} Б`);
        } catch (error) {
          if (page.isClosed() || !browser.isConnected()) throw error;
          const detail = await inspect(page, error, id);
          const firstLine = stripVTControlCharacters(detail).split("\n").find((line) => line.trim());
          recordShot({ id, error: firstLine?.trim() ?? "Ошибка съёмки" });
          failures.push(id + " — " + detail);
          console.warn(failures.at(-1));
        } finally {
          if (/^settings-(?:ai-|system-|platform-health-)/.test(shot.id)) {
            await signIn(context);
            await page.goto("about:blank");
          }
        }
      }
    }
    if (Object.keys(captured).length) publishPictures(captured);
  }
  if (process.env.DOC_MODE === "check")
    for (const item of failures) console.warn(item);
  expect(failures.map((item) => item.split("\n")[0])).toEqual([]);
});

function curlShop(key: string, path: string) {
  // Pass the short-lived local credential through stdin. Keep it out of logs and argv.
  const result = spawnSync("curl", ["--disable", "--fail", "--silent", "--noproxy", "*", "--max-time", "10", "--config", "-"], {
    input: `url = "http://127.0.0.1:13299/public/v1/${path}"\nheader = "X-Api-Key: ${key}"\n`,
    encoding: "utf8",
  });
  expect(result.status).toBe(0);
  return JSON.parse(result.stdout);
}

async function downloadHandover(page: Page, button: string) {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: button, exact: true }).click(),
  ]);
  const file = await download.path();
  return readFileSync(file, "utf8");
}

if (process.env.DOC_MODE === "check") {
  if (process.env.DOC_PROFILE === "docs") {
    test("NIGHT1 — подсветка календаря и фокус кнопки закупок помещаются внутри элементов", async ({ page, context }) => {
      await signIn(context);
      const { prefs } = await (await context.request.get(origin + "/api/v3/me")).json();
      try {
        for (const theme of ["light", "dark"]) {
          const result = await context.request.put(origin + "/api/v3/me/prefs", {
            headers: { Origin: origin }, data: { ...prefs, theme },
          });
          expect(result.ok()).toBe(true);
          await page.setViewportSize(desktop);
          await openPage(page, "/finance?tab=calendar");
          await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
          const calendar = screen(page).locator(".p6-payment-calendar");
          await calendar.hover();
          await expect(calendar).toHaveCSS("box-shadow", /\binset\b/);

          await page.setViewportSize(mobile);
          await openPage(page, "/supply?tab=parameters");
          const more = screen(page).getByRole("button", { name: /^Показать ещё \(\d+\)$/ });
          await more.press("Shift+Tab");
          await page.keyboard.press("Tab");
          await expect(more).toBeFocused();
          await expect(more).toHaveCSS("outline-style", "solid");
          await expect(more).toHaveCSS("outline-offset", "-3px");
        }
      } finally {
        const restored = await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin }, data: prefs,
        });
        expect(restored.ok()).toBe(true);
      }
    });
  }
  if (process.env.DOC_PROFILE === "shop") {
    test("Интернет-магазин на учебном стенде сохраняет адреса вкладок", async ({ page, context }) => {
      await signIn(context);
      const address = "/settings?tab=site";
      await openPage(page, address);
      await expect(page.getByRole("heading", { name: "Настройки", level: 1 })).toBeVisible();
      await expect(screen(page).getByRole("link", { name: "Интернет-магазин и API" })).toHaveAttribute("aria-current", "page");
      await expect(screen(page).getByRole("tab", { name: "Подключение", selected: true })).toBeVisible();
      for (const [pane, label] of Object.entries({
        access: "Подключение",
        shop: "Остатки и выгрузка",
        products: "Карточки товаров",
        categories: "Категории",
        facts: "Характеристики",
        reviews: "Отзывы",
        brand: "Бренд",
      })) {
        await openPage(page, `${address}&sitePane=${pane}`);
        await expect(screen(page).getByRole("tab", { name: label, selected: true, exact: true })).toBeVisible();
      }
      await openPage(page, address);
      await screen(page).getByRole("button", { name: "Создать ключ", exact: true }).click();
      await expect(page.getByLabel("Разрешённые адреса витрин, по одному в строке")).toHaveValue("");
      await page.keyboard.press("Escape");
      await openPage(page, `${address}&sitePane=shop`);
      await screen(page).getByRole("button", { name: /^(?:Подключить магазин|Создать ещё один ключ для магазина)$/ }).click();
      await page.getByRole("combobox", { name: "Способ подключения" }).click();
      await expect(page.getByRole("option")).toHaveText([
        "Магазин забирает файл по ссылке (YML или CSV)",
        "Разработчик подключает API",
      ]);
      await openPage(page, "/home");
      await page.keyboard.press("Control+k");
      await page.getByPlaceholder("Название, код или команда…").fill("Интернет-магазин");
      await page.getByRole("option", { name: "Интернет-магазин и API", exact: true }).click();
      await expect(page).toHaveURL(new URL(address, origin).href);
      await page.getByRole("button", { name: /справка.*Интернет-магазин и API/i }).click();
      await page.getByRole("menuitem", { name: /Справка.*Интернет-магазин и API/ }).click();
      await expect(screen(page).locator("h3#site-api-site")).toBeVisible();
      await screen(page).getByText("Экскурсия", { exact: true }).click();
      await screen(page).getByRole("link", { name: "Знакомство с разделом" }).click();
      await expect(page.getByRole("dialog", { name: "Знакомство с разделом: Интернет-магазин и API" })).toBeVisible();
    });

    test("Интернет-магазин на учебном стенде", async ({ page, context, browser }) => {
      await signIn(context);
      const address = "/settings?tab=site&sitePane=shop";
      const errors = monitor(page);
      await openPage(page, address);
      const current = screen(page);
      await expect(current.getByRole("heading", { name: "Остатки и выгрузка", exact: true })).toBeVisible();
      await expect(current.getByText("Цена из каталога товаров")).toBeVisible();
      await expect(current.getByRole("button", { name: "Создать ещё один ключ для магазина" })).toBeVisible();
      const search = current.getByLabel("Поиск по названию, коду или штрихкоду");
      await search.fill("0123456789012");
      const product = current.getByRole("row").filter({ hasText: "TO-152" });
      await expect(product.getByText("71", { exact: true })).toBeVisible();
      await product.locator("summary").click();
      await expect(product.getByText(/Отгрузки на площадки, ещё не учтённые в остатках 1С/)).toBeVisible();
      await product.getByRole("checkbox", { name: "Выбрать TO-152" }).check();
      await current.getByRole("button", { name: "Задать резерв" }).click();
      await page.getByLabel("Резерв, шт.").fill("25");
      await page.getByRole("dialog").getByRole("button", { name: "Сохранить" }).click();
      await expect(product.getByText("58", { exact: true })).toBeVisible();
      await current.getByRole("button", { name: "Задать максимум" }).click();
      await page.getByLabel("Максимум, шт.").fill("40");
      await page.getByRole("dialog").getByRole("button", { name: "Сохранить" }).click();
      await expect(product.locator("strong")).toHaveText("40");
      const excluded = product.getByRole("checkbox", { name: "Не выгружать TO-152" });
      await excluded.click();
      await expect(excluded).toBeChecked();
      await expect(product.getByText("Исключён", { exact: true })).toBeVisible();
      await current.getByRole("button", { name: "Выгружать", exact: true }).click();
      await expect(product.locator("strong")).toHaveText("40");
      await issueShopKey(page, "feed");
      await page.keyboard.press("Escape");
      const issued = await issueShopKey(page, "server");
      const key = await issued.getByLabel("Новый ключ").inputValue();
      expect(/^sts_[a-z0-9]{40}$/i.test(key)).toBe(true);
      const list = curlShop(key, "nomenclature?limit=5");
      expect(list.data).toHaveLength(5);
      expect(list.meta.fields).toContain("fulfillment.quantity");
      expect(list.meta.fields).not.toContain("price");
      const catalog = curlShop(key, "nomenclature/TO-152");
      expect(Object.keys(catalog.data).sort()).toEqual(
        ["uid", "code", "previous_codes", "barcode", "name", "brand", "category", "status", "status_label", "fulfillment", "updated_at"].sort(),
      );
      expect(Object.keys(catalog.data.fulfillment).sort()).toEqual(["as_of", "quantity", "stale"]);
      const stock = curlShop(key, "stock/fulfillment?codes=TO-152");
      expect(Object.keys(stock.data[0]).sort()).toEqual(
        ["uid", "code", "previous_codes", "barcode", "quantity", "as_of", "stale", "updated_at"].sort(),
      );
      expect(stock.data[0].quantity).toBe(40);
      const html = await downloadHandover(page, "Скачать инструкцию для магазина (HTML)");
      expect(html.includes(key)).toBe(true);
      expect(html.includes("Учебный товар 1")).toBe(true);
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await openPage(page, "/settings?tab=site");
      const profile = await shopRowAction(page, "Учебное подключение · API", "Состав данных");
      await profile.getByRole("combobox", { name: "Состав данных" }).click();
      await page.getByRole("option", { name: "Каталог и остатки", exact: true }).click();
      await expect(profile.getByText(/Поля · .*price/)).toBeVisible();
      await profile.getByRole("button", { name: "Сохранить состав данных" }).click();
      await expect(profile).toHaveCount(0);
      const amended = curlShop(key, "nomenclature/TO-152");
      expect(amended.data.price).toBe(500);
      expect(Array.isArray(amended.data.photos)).toBe(true);
      await shopRowAction(page, "Учебное подключение · API", "Инструкция для магазина");
      const md = await downloadHandover(page, "Скачать Markdown");
      expect(md.includes(key)).toBe(false);
      expect(md.includes("ВАШ_КЛЮЧ")).toBe(true);
      await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin });
      await page.getByRole("button", { name: "Скопировать текст", exact: true }).click();
      await expect(page.getByText("Скопировано", { exact: true })).toBeVisible();
      const copied = await page.evaluate(() => navigator.clipboard.readText());
      expect(copied === md).toBe(true);
      await page.keyboard.press("Escape");
      await openPage(page, "/supply?tab=warehouse&q=BOX-TO-152");
      const warehouseRow = screen(page).getByRole("row").filter({ hasText: "BOX-TO-152" });
      await expect(warehouseRow.getByText(/Остаток товара:\s*120/)).toBeVisible();
      await openPage(page, helpAddress("site-api", "shop"));
      await expect(screen(page).locator("h3#site-api-shop")).toBeVisible();
      expect(errors).toEqual([]);
      const manager = await browser.newContext();
      try {
        await signIn(manager, "manager");
        const readOnly = await manager.newPage();
        await openPage(readOnly, address);
        await expect(screen(readOnly).getByRole("heading", { name: "Товары для магазина" })).toBeVisible();
        await expect(screen(readOnly).getByRole("button", { name: /^(?:Подключить магазин|Создать ещё один ключ для магазина)$/ })).toHaveCount(0);
        await expect(screen(readOnly).getByRole("checkbox", { name: /^Не выгружать TO-/ })).toHaveCount(0);
        await openPage(readOnly, "/settings?tab=site");
        await shopRowAction(readOnly, "Учебное подключение · API", "Инструкция для магазина");
        const managerCopy = await downloadHandover(readOnly, "Скачать Markdown");
        expect(managerCopy.includes("ВАШ_КЛЮЧ")).toBe(true);
        expect(managerCopy.includes(key)).toBe(false);
      } finally {
        await manager.close();
      }
    });
    for (const theme of ["light", "dark"] as const) {
      test(`Интернет-магазин на учебном стенде — доступность ${theme}`, async ({ page, context }) => {
        await signIn(context);
        const me = await (await context.request.get(origin + "/api/v3/me")).json();
        const prefs = await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: { ...me.prefs, theme },
        });
        expect(prefs.ok()).toBe(true);
        await openPage(page, "/settings?tab=site");
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        await expect(screen(page).getByRole("table", { name: "Ключи доступа" })).toBeVisible();
        const check = async (selector: string) => {
          const result = await new AxeBuilder({ page }).include(selector)
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
          expect(result.violations.map(({ id, nodes }) => ({ id, targets: nodes.map(({ target }) => target) }))).toEqual([]);
        };
        await check(".site-key-table");
        const profile = await shopRowAction(page, "Учебный магазин по API", "Состав данных");
        await expect(profile.getByText(/Поля · /)).toBeVisible();
        await check('[role="dialog"]');
      });
    }
  }
  test("внутренние ссылки в текстах справки и инструкции", async ({
    page,
    context,
  }) => {
    await signIn(context);
    const errors = monitor(page);
    const docs = [
      ...Object.values(articles).map(articleText),
      ...guideSteps.map(({ blocks }) => JSON.stringify(blocks)),
    ];
    const links = new Set(
      docs.flatMap((doc) =>
        Array.from(
          doc.matchAll(/\[[^\]]+\]\((\/[^\s)]+)\)/g),
          ([, href]) => href,
        ),
      ),
    );
    const failures: string[] = [];
    for (const href of links) {
      try {
        errors.length = 0;
        await openPage(page, canonicalSectionAddress(href) ?? href);
        const { hash, pathname } = new URL(href, origin);
        if (hash && (pathname === "/help" || hash.startsWith("#guide-")))
          await expect(
            screen(page).locator(`[id="${hash.slice(1)}"]`),
          ).toBeVisible();
        await expect(
          screen(page)
            .locator("h1, [role=tablist], article")
            .filter({ visible: true })
            .first(),
        ).toBeVisible();
        expect(errors).toEqual([]);
      } catch (error) {
        failures.push(`${href} — ${await inspect(page, error)}`);
      }
    }
    console.log(
      `Внутренние ссылки: ${links.size - failures.length}/${links.size}`,
    );
    expect(failures).toEqual([]);
  });

  for (const role of ["manager", "designer"]) {
    test(`доступ к справке для роли ${role}`, async ({ page, context }) => {
      await signIn(context, role);
      await openPage(page, "/help?section=products#products-registry");
      await expect(screen(page).getByTestId("help-article")).toBeVisible();
      await expect(page.locator("#products-registry")).toBeFocused();
    });
  }
  test("отклонение продаж и прогноз выручки на «Мой день»", async ({
    page,
    context,
  }) => {
    await signIn(context);
    await openPage(page, "/home");
    await expect(
      screen(page)
        .locator(".ai-anomaly-item")
        .filter({ hasText: "Арахис с морской солью" })
        .filter({ hasText: /Продажи WB выросли до 48/ }),
    ).toBeVisible();
    const forecast = screen(page)
      .getByText(/Выручка месяца [^;]+₽/)
      .first();
    await expect(forecast).toBeVisible();
    await expect(forecast).not.toContainText("Выручка месяца нет данных");
  });
  test("подпись максимума столбцов «Мой день» не перекрывает ось", async ({ page, context }) => {
    await signIn(context);
    await page.route(origin + "/api/v3/myday", async (route) => {
      const response = await route.fetch({ maxRedirects: 0 });
      const day: components["schemas"]["MyDay"] = await response.json();
      for (const [index, point] of (day.revenue_60d_total ?? []).entries()) {
        point.metrics.revenue.value = String(index === 0 ? 382_060 : 188_000 - index * 1_000);
      }
      await route.fulfill({ response, json: day });
    });
    await page.route(origin + "/api/v3/charts/preferences/home.trend", (route) =>
      route.fulfill({ json: { view: "bar", grain: "day", zero: true } }),
    );
    await openPage(page, "/home");
    const trend = screen(page).locator('[data-chart-id="home.trend"]');
    for (const viewport of [desktop, mobile]) {
      await page.setViewportSize(viewport);
      const peak = trend.locator("svg").getByText("382,06", { exact: true });
      const tick = trend.locator("svg").getByText("400", { exact: true });
      await expect(peak).toBeVisible();
      await expect(tick).toBeVisible();
      await expect.poll(async () => {
        const [a, b] = await Promise.all([peak.boundingBox(), tick.boundingBox()]);
        return !!a && !!b && (
          a.x + a.width <= b.x || b.x + b.width <= a.x ||
          a.y + a.height <= b.y || b.y + b.height <= a.y
        );
      }).toBe(true);
    }
  });
  test("состояния загрузок учебной компании", async ({ context }) => {
    await signIn(context);
    const reply = await context.request.get(
      origin + "/api/v3/settings/integrations",
      { maxRedirects: 0 },
    );
    expect(reply.ok()).toBe(true);
    const data = (await reply.json()) as {
      streams: { state: string }[];
      sources: { provider: string }[];
    };
    expect([...new Set(data.streams.map(({ state }) => state))]).toEqual(
      expect.arrayContaining([
        "ok",
        "rate_limit",
        "error",
        "off",
        "unchecked",
        "unsupported",
      ]),
    );
    expect(data.sources.map(({ provider }) => provider)).toEqual(
      expect.arrayContaining(["onec", "google_sheets"]),
    );
  });
  test("иллюстрация инструкции прикреплена к своему пункту", async ({
    page,
    context,
  }) => {
    await signIn(context);
    await openPage(page, "/settings?tab=guide#guide-first-setup");
    const chapter = screen(page).locator("#guide-first-setup");
    const shot = chapter.locator(
      'li:nth-child(5) img[src="/help/guide-first-setup-tags.webp"]',
    );
    await expect(shot).toBeVisible();
    const trigger = shot.locator("..").locator("..");
    await trigger.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog").getByRole("img")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(trigger).toBeFocused();
    await page.emulateMedia({ media: "print" });
    await expect(shot).toBeVisible();
  });
  test("клавиатурный диалог с иллюстрацией", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/help?section=products#products-registry");
    const trigger = page.locator(".p23-help-picture-trigger").first();
    await expect(trigger).toBeVisible();
    await trigger.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByRole("img")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
  });
}


if (process.env.DOC_PROFILE === "ux4" && process.env.DOC_MODE === "check") {
  test("UXC4 — остатки партий, основание срока запаса и количество заказа", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/supply?tab=lots");
    const response = await context.request.get("/api/v3/supply/lots");
    expect(response.ok()).toBe(true);
    const lots = (await response.json()).data.items as { remaining: number }[];
    const total = lots.reduce((sum, lot) => sum + lot.remaining, 0).toLocaleString("ru-RU");
    const kpi = screen(page).locator(".kpi").filter({ hasText: "Осталось в партиях, шт." });
    await expect(kpi).toContainText(total);
    await expect(screen(page).getByRole("tab", { name: "Что заказать" })).toBeVisible();
    await expect(screen(page).getByRole("tab", { name: "Заказы поставщикам" })).toBeVisible();
    await screen(page).getByRole("tab", { name: "Что заказать" }).click();
    await screen(page).getByRole("textbox", { name: "Поиск по названию или артикулу" }).fill("TO-152");
    const row = screen(page).getByRole("row").filter({ hasText: "TO-152" }).first();
    await row.scrollIntoViewIfNeeded();
    await row.getByRole("spinbutton").fill("");
    await expect(row.getByRole("button", { name: "Заказать", exact: true })).toBeDisabled();
    await row.getByRole("spinbutton").fill("10008");
    await expect(row.getByRole("button", { name: "Заказать", exact: true })).toBeEnabled();
    await expect(row.getByRole("spinbutton")).toHaveValue("10008");
    const columns = screen(page).getByRole("columnheader");
    await expect(columns.filter({ hasText: "Хватит на, дней" })).toBeVisible();
    const planResponse = await context.request.get("/api/v3/supply/replenishment");
    expect(planResponse.ok()).toBe(true);
    const plan = (await planResponse.json()).data.items as { code: string; days_stock: string; stock: number;
      units_30: number; cover_period_days: number; cover: { stock: number } }[];
    const line = plan.find(item => item.code === "TO-152")!;
    expect(Number(line.days_stock)).toBeCloseTo(line.stock * line.cover_period_days / line.units_30, 1);
    const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
    await row.getByRole("button", { name: number.format(Number(line.days_stock)), exact: true }).focus();
    await expect(page.getByRole("tooltip").first()).toContainText(`${number.format(line.cover.stock)} шт. ÷`);
    await openPage(page, "/supply?tab=warehouse");
    await expect(screen(page).getByRole("heading", { name: "Остатки по складам" })).toBeVisible();
    await expect(screen(page).getByRole("heading", { name: "Ручная загрузка файла" })).toHaveCount(1);
    await expect(screen(page).getByText(/Остатки получены.*МСК/)).toBeVisible();
  });

  test("UXC4 — карточки площадок, матрица и оценка карточки", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/products?tab=matching");
    await expect(screen(page).getByRole("heading", { name: "Карточки площадок", exact: true })).toBeVisible();
    await expect(screen(page).getByRole("textbox", { name: "Поиск карточки площадки" })).toBeVisible();
    await openPage(page, "/products?tab=matrix");
    await expect(screen(page).getByRole("columnheader", { name: "Что не совпадает" })).toBeVisible();
    await expect(screen(page).getByRole("columnheader", { name: "Внутренний ID" })).toHaveCount(0);
    await openPage(page, "/products?tab=audit");
    await expect(screen(page).getByRole("columnheader", { name: "Оценка карточки, из 100" })).toBeVisible();
  });

  test("UXC4 — путь идеи и одинаковый счётчик комитета", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/new-products?tab=funnel");
    await expect(screen(page).getByText("Путь идеи", { exact: true })).toBeVisible();
    const pending = screen(page).locator(".kpi").filter({ hasText: /^Ждут решения/ }).locator(".animated-number .sr-only");
    await expect(pending).toHaveText(/^[\d\s]+$/);
    const count = (await pending.textContent())?.trim() ?? "";
    await expect(screen(page).getByRole("button", { name: "Добавить идею", exact: true })).toBeVisible();
    await openPage(page, "/new-products?tab=committee");
    await expect(screen(page).getByText(`Ждут решения · ${count}`, { exact: true })).toBeVisible();
    await expect(screen(page).getByRole("heading", { name: "Готовы к комитету" })).toBeVisible();
  });

  test("UXC4 — этапы фабрики и пробный режим", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/factory?tab=queue");
    await expect(screen(page).getByText("Пробный режим: на площадку ничего не отправляется", { exact: true })).toBeVisible();
    await expect(screen(page).getByText("Результат отправки", { exact: true }).first()).toBeVisible();
    await expect(screen(page).getByRole("textbox", { name: "Поиск в таблице: Очередь карточек" })).toHaveCount(0);
  });

  test("UXC4 — прежний адрес упаковки ведёт к редактору", async ({ page, context }) => {
    await signIn(context);
    await page.goto("/new-products?tab=packaging&sku=clean");
    await expect(page).toHaveURL(/\/editor\?tab=packaging&sku=clean/);
    await expect(screen(page).locator("[data-p22-packaging]")).toBeVisible();
    await openPage(page, "/new-products?tab=funnel");
    await screen(page).getByRole("link", { name: "Открыть упаковку в редакторе" }).click();
    await expect(page).toHaveURL(/\/editor\?tab=packaging/);
    await screen(page).getByRole("button", { name: "← К изображениям" }).click();
    await expect(screen(page).getByRole("heading", { name: "Редактор", exact: true }).last()).toBeVisible();
    await expect(screen(page).getByRole("button", { name: "Обработка фото", exact: true })).toBeVisible();
  });
}

if (process.env.DOC_PROFILE === "ux4" && process.env.DOC_MODE === "check") {
  test("UX4 — переходы между матрицами и возврат к проверке месяца", async ({page, context}) => {
    await signIn(context);
    await openPage(page, "/products?tab=import");
    await page.getByRole("link", {name: "Проверить файл без изменений", exact: true}).click();
    await expect(page.getByRole("button", {name: "Проверить файл без изменений", exact: true})).toBeVisible();
    await page.getByRole("link", {name: "Загрузить и обновить товары", exact: true}).click();
    await expect(page).toHaveURL(/tab=import/);

    await openPage(page, "/finance?tab=close&month=2026-10");
    const article = page.locator('.p6-checklist a[href*="tab=source"][href*="source="]').first();
    await expect(article).toBeVisible();
    const source = new URL((await article.getAttribute("href"))!, origin);
    expect(source.searchParams.get("month")).toBe("2026-10");
    const step = source.searchParams.get("closeStep");
    await article.click();
    await expect(page).toHaveURL(/tab=source/);
    await page.getByRole("link", {name: "← К закрытию месяца"}).click();
    await expect(screen(page).locator(`[data-close-check="${step}"]`)).toBeFocused();
    await expect(page).toHaveURL(/tab=close&month=2026-10&closeStep=/);
  });

  test("UX4 · UXC2 — финансовые группы, старые ссылки и даты", async ({ page, context }) => {
    await signIn(context);
    const [year, month] = moscowMonth().split("-").map(Number);
    const closed = new Date(Date.UTC(year, month - 2, 1)).toISOString().slice(0, 7);
    await openPage(page, `/finance?tab=source&month=${closed}`);
    const main = screen(page);
    await expect(main.getByRole("tab", { name: "Из чего сложилась прибыль" })).toHaveAttribute("aria-selected", "true");
    const breakdown = main.locator('[data-table-id="finance.source-drill.1"]');
    await expect(breakdown.getByText("= Чистая выручка", { exact: true })).toBeVisible();
    await expect(breakdown.getByText("= До налогов", { exact: true })).toHaveCount(1);
    await main.getByRole("tab", { name: "Платёжный календарь" }).click();
    await expect(page).toHaveURL(/tab=calendar/);
    await expect(main.getByText("Движение денежных средств (ДДС) · суммы по дате оплаты.")).toBeVisible();
    await page.setViewportSize(mobile);
    const tabs = main.getByRole("tablist", { name: "Экран финансов" });
    await expect(tabs.locator('[data-purpose="input"]').getByText("Внести", { exact: true })).toBeVisible();
    await expect(tabs.locator('[data-purpose="report"]').getByText("Смотреть", { exact: true })).toBeVisible();
    await expect(tabs.getByRole("tab", { name: "Платёжный календарь" })).toHaveAttribute("aria-selected", "true");
  });

  test("UX4 · UXC2 — ожидание денег, сверка и фильтры таблиц", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/finance?tab=payouts");
    const main = screen(page);
    await main.getByRole("button", { name: "Показать выплаты, по которым ждём деньги" }).click();
    const waitingRows = main.getByRole("table", { name: "Выплаты площадок" }).locator("tbody tr");
    await expect(waitingRows.first()).toBeVisible();
    await expect(waitingRows.getByText("Расхождение", { exact: true })).toHaveCount(0);
    await main.getByRole("link", { name: "Проверить в сверке выплат" }).click();
    await expect(main.getByRole("button", { name: "Отметить поступление из банка" }).first()).toBeVisible();
    await expect(main.getByRole("link", { name: "Открыть выплаты площадок" })).toBeVisible();
    await openPage(page, "/tables?tab=own");
    await expect(main.getByRole("tab", { name: "Мои", exact: true })).toHaveAttribute("aria-selected", "true");
    await main.getByRole("tab", { name: "Системные", exact: true }).click();
    await expect(page).toHaveURL(/tab=system/);
    await expect(main.getByRole("tab", { name: "Системные", exact: true })).toHaveAttribute("aria-selected", "true");
  });

  test("UX4 · UXC2 — начисления, оперативная выручка и поступления учебной компании", async ({ context }) => {
    await signIn(context);
    const [year, month] = moscowMonth().split("-").map(Number);
    const period = new Date(Date.UTC(year, month - 3, 1)).toISOString().slice(0, 7);
    const api = async (path: string) => {
      const result = await context.request.get(`${origin}/api/v3${path}`);
      expect(result.status()).toBe(200);
      return result.json();
    };
    const [pnl, channels, insights, payouts] = await Promise.all([
      api(`/pnl?months=${period}`), api(`/finance/channels?period=${period}`),
      api(`/insights?relative=${period}`), api("/finance/payouts"),
    ]);
    const net = pnl.months[0].totals.find((row: { key: string }) => row.key === "net_revenue");
    const total = channels.items.reduce((sum: number, row: { revenue: string }) => sum + Number(row.revenue), 0);
    expect(total).toBeGreaterThan(0);
    expect(Number(net.amount ?? net.draft_amount)).toBe(total);
    expect(Number(insights.totals.metrics.revenue_operational.current)).toBe(total);
    const waiting = payouts.items.filter((row: { state: string }) => row.state === "waiting");
    expect(waiting.length).toBeGreaterThan(0);
    expect(waiting.every((row: { difference: string | null }) => row.difference === null)).toBe(true);
    expect(waiting.reduce((sum: number, row: { open_amount: string }) => sum + Number(row.open_amount), 0))
      .toBe(Number(payouts.summary.expected_open));
  });

  test("LOG1 — выплаты, банковские данные и прогноз ДДС", async ({ page, context }) => {
    await signIn(context);
    const main = screen(page);
    await openPage(page, "/finance?tab=payouts");
    await expect(main.getByText("Ждём от площадок")).toBeVisible();
    const unreconciled = main.getByRole("row").filter({ hasText: "Не сверено: нет поступлений из банка" }).first();
    await expect(unreconciled).toBeVisible();
    await expect(unreconciled.getByText(/^Ждём деньги/)).toHaveCount(0);
    const scrollport = main.locator('[data-table-id="finance.readouts.4"] .table-scroll');
    await expect.poll(() => scrollport.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    await expect(main.getByText("Банковская выписка ещё не загружена")).toBeVisible();
    const payouts = await (await context.request.get(`${origin}/api/v3/finance/payouts`)).json();
    const reconciliation = await (await context.request.get(`${origin}/api/v3/finance/advanced/payouts`)).json();
    expect(reconciliation.items).toEqual(payouts.items);
    await openPage(page, "/finance?tab=reconciliation&provider=ym");
    await expect(main.getByText(/431/).first()).toBeVisible();
    await openPage(page, `/finance?tab=calendar&month=${moscowMonth()}`);
    await expect(main.getByRole("heading", { name: /Ожидается от площадок/ })).toBeVisible();
    await expect(main.getByText(/Счёт не задан/).first()).toBeVisible();
    await page.route("**/api/v3/finance/payouts", (route) =>
      route.fulfill({ json: { ...payouts, banks: [], bank_data_missing: true } }));
    await openPage(page, "/finance?tab=payouts");
    await expect(main.getByText("Банковская выписка ещё не загружена")).toBeVisible();
    await expect(main.getByRole("link", { name: /Добавить счёт и загрузить выписку/ }))
      .toHaveAttribute("href", "/finance?tab=expenses&expenseTab=imports#bank-statements");
  });

  test("LOG1 — пропавший план и пустая карточка набора", async ({ page, context }) => {
    await signIn(context);
    await openPage(page, "/finance?tab=expenses&expenseTab=imports&run=doc-tonya-run");
    const dialog = page.getByRole("dialog");
    const missingPlans = dialog.getByRole("row").filter({ hasText: "Строка удалена в источнике" });
    await expect(missingPlans).toHaveCount(2);
    for (const row of await missingPlans.all()) await row.getByRole("checkbox").click();
    const confirmation = dialog.getByRole("button", { name: /Подтвердить, что строки плана удалены намеренно/ });
    await expect(confirmation).toBeEnabled();
    const saved = page.waitForResponse((response) =>
      response.url().endsWith("/finance/source-runs/doc-tonya-run/apply") && response.request().method() === "POST",
      { timeout: 10_000 });
    await confirmation.click();
    expect((await saved).status()).toBe(200);
    await expect(dialog).toBeHidden();
    await openPage(page, "/supply?tab=replenishment");
    await screen(page).getByRole("textbox", { name: "Поиск по названию или артикулу" }).fill("TO-152");
    await expect(screen(page).getByRole("link", { name: /Нужно довезти на площадку.*WB/ }).first())
      .toHaveAttribute("href", "/supply?tab=shipments");
  });

  test("UX4 — менеджер откладывает черновик и открывает задачу по подключению", async ({page, context}) => {
    await signIn(context, "manager");
    await openPage(page, "/autopilot?tab=queue&action=doc-decision-deferred");
    await page.getByRole("button", {name: "Вернуть сейчас"}).click();
    await expect(page.getByRole("dialog").getByText("Вернулось после отложения", {exact: true})).toBeVisible();
    await page.getByRole("button", {name: "Отложить", exact: true}).click();
    const form = page.getByRole("dialog", {name: "Отложить решение"});
    await form.getByLabel("Причина (необязательно)").fill("Нужна сверка затрат");
    await form.getByRole("button", {name: "Отложить", exact: true}).click();
    await expect(page.getByRole("dialog").getByRole("button", {name: "Вернуть сейчас"})).toBeVisible();

    await openPage(page, "/settings?tab=integrations");
    const stream = page.getByRole("row").filter({hasText: "Реклама Ozon по дням"}).first();
    await expect(stream.getByText("Подключает: Олег Савельев")).toBeVisible();
    await stream.getByRole("button", {name: "Попросить подключить"}).click();
    const task = stream.getByRole("link", {name: "Открыть задачу"});
    await expect(task).toBeVisible();
    const taskUrl = await task.getAttribute("href");
    await page.reload();
    await expect(task).toHaveAttribute("href", taskUrl!);
    await expect(stream.getByText(/Запрос уже отправлен/)).toBeVisible();
    await task.click();
    const details = page.locator(".p3-task-detail").filter({ visible: true });
    await expect(details.getByText(/Нужен ключ API/)).toBeVisible();
    await details.getByRole("link", {name: "К строке потока"}).click();
    await expect(page).toHaveURL(/tab=integrations&stream=/);
    await expect(stream).toHaveAttribute("data-linked-stream", "true");
    await expect(stream).toBeInViewport();
  });
}

test("UXC1 — группы, мобильный список и старые ссылки настроек", async ({ page, context, browser }) => {
  await signIn(context, "admin");
  await openPage(page, "/settings");
  const nav = page.getByRole("navigation", { name: "Раздел настроек" });
  await expect(nav.getByRole("heading")).toHaveText([
    "Мой профиль", "Команда и доступ", "Подключения и данные",
    "Расчёты и справочники", "Работа и процессы", "Служебное (администратор)",
  ]);
  await nav.getByRole("link", { name: "Сотрудники" }).click();
  await expect(page.getByRole("heading", { name: "Сотрудники" })).toBeVisible();
  await page.goto("/settings?tab=sessions");
  await expect(page).toHaveURL(/\/settings\?tab=profile#settings-sessions$/);
  await expect(page.getByRole("heading", { name: "Сеансы входа" })).toBeVisible();
  await page.getByRole("button", { name: /^Справка по разделу:/ }).click();
  await page.getByRole("menuitem", { name: "Инструкция по платформе" }).click();
  await expect(page).toHaveURL(/\/help\?section=platform-guide$/);
  await expect(page.getByRole("heading", { name: "Инструкция по работе с платформой" })).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(page.locator("#guide-glossary").getByRole("button", { name: "ДРР", exact: true })).toBeVisible();
  await page.emulateMedia({ media: "screen" });
  await page.goto("/settings?tab=automation");
  await expect(page).toHaveURL(/\/autopilot\?tab=rules$/);
  await page.goto("/settings?tab=guide#guide-glossary");
  await expect(page).toHaveURL(/\/help\?section=platform-guide#guide-glossary$/);

  const mobileContext = await browser.newContext({
    baseURL: origin, viewport: mobile, hasTouch: true, isMobile: true, serviceWorkers: "block",
  });
  try {
    await signIn(mobileContext, "manager");
    const phone = await mobileContext.newPage();
    await openPage(phone, "/settings");
    const select = phone.getByRole("combobox", { name: "Раздел настроек" });
    await expect(select).toBeVisible();
    await expect(select.locator('optgroup[label="Служебное (администратор)"]')).toHaveCount(0);
    await select.selectOption("calculations");
    await expect(phone.getByRole("heading", { name: "Параметры расчётов" })).toBeVisible();
    await openPage(phone, "/help?section=platform-guide#guide-glossary");
    const term = phone.locator("#guide-glossary").getByRole("button", { name: "ДРР", exact: true });
    await term.tap();
    await expect(phone.getByRole("tooltip")).toContainText("Доля рекламных расходов");
    await expect(term).toHaveAttribute("aria-describedby", /.+/);
    await term.tap();
    await expect(phone.getByRole("tooltip")).toHaveCount(0);
  } finally {
    await mobileContext.close();
  }
});

test("UXC1 — отключённая сводка и назначение показателей «Моего дня»", async ({ page, context }) => {
  await signIn(context);
  await openPage(page, "/home");
  const summary = page.locator("section").filter({ has: page.getByRole("heading", { name: "Сводка дня", exact: true }) }).last();
  await expect(summary.getByText(/Функция «Сводка дня» выключена в настройках/)).toBeVisible();
  await expect(summary.getByRole("button", { name: "Обновить" })).toBeDisabled();
  await expect(summary.getByRole("link", { name: "Настройки → ИИ" })).toHaveAttribute("href", "/settings?tab=ai");
  await expect(page.getByRole("link", { name: "Параметры расчётов → Порог отклонения продаж" })).toBeVisible();
});

test("UXC3 — решения, режим отзывов и путь к рекламе", async ({ page, context }) => {
  await signIn(context);
  const banner = page.getByText("Пробный режим: на площадку ничего не отправляется", { exact: true });
  for (const tab of ["rules", "queue", "journal", "task-rules", "automations"]) {
    await openPage(page, `/autopilot?tab=${tab}`);
    await expect(banner).toBeVisible();
  }
  await openPage(page, "/autopilot?tab=queue");
  await expect(page.getByRole("columnheader", { name: "Было, ₽" })).toBeVisible();
  const draft = page.getByRole("row").filter({ hasText: "489" }).filter({ hasText: "519" });
  await expect(draft).toContainText("6,13 %");
  await draft.getByRole("checkbox").check();
  await expect(page.getByRole("button", { name: "Подтвердить изменения цены (1)" })).toBeVisible();
  await openPage(page, "/feedback?tab=feed");
  await expect(banner).toBeVisible();
  await expect(page.getByText("1. Выберите обращения (до 100)")).toBeVisible();
  await expect(page.getByRole("button", { name: "Подготовить ответы ИИ" })).toBeDisabled();
  await openPage(page, "/sales?tab=ads&marketing=campaigns");
  await expect(page.getByRole("navigation", { name: "Расположение в разделе" })).toContainText("Кампании площадок");
  await expect(page.getByRole("heading", { name: "Кампании площадок", exact: true })).toBeVisible();
  await expect(banner).toBeVisible();
  await openPage(page, "/sales?tab=prices");
  await expect(banner).toBeVisible();
});

test("UXC3 — остановка процесса и удаление сообщения требуют подтверждения", async ({ page, context }) => {
  await signIn(context);
  await openPage(page, "/team?tab=processes");
  const stop = page.getByRole("menuitem", { name: "Остановить процесс", exact: true });
  await expect(stop).toHaveCount(0);
  await page.locator(".p13b-step .p24-menu-button").first().click();
  await stop.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Остановить процесс");
  await page.keyboard.press("Escape");

  await openPage(page, "/team?tab=chats");
  await page.getByRole("button", { name: /^Запуск линии без сахара/ }).click();
  const remove = page.getByRole("menuitem", { name: "Удалить сообщение", exact: true });
  await expect(remove).toHaveCount(0);
  await page.locator(".p13b-message .p24-menu-button").first().click();
  await remove.click();
  await expect(dialog).toContainText("Удалить сообщение");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});

test("UXC3 — оперативные итоги совпадают с разбивкой по товарам и дням", async ({ context }) => {
  await signIn(context);
  const api = async (path: string) => {
    const response = await context.request.get(`${origin}/api/v3${path}`);
    expect(response.ok()).toBe(true);
    return response.json();
  };
  const filter = "period=2026-11-01:2026-11-21&provider=wb&compare=none";
  const [detail, overview] = await Promise.all([
    api(`/sales/marketplaces?${filter}`),
    api(`/sales/overview?${filter}`),
  ]);
  const [wb] = detail.sources;
  const kopecks = (amount: string | number) => Math.round(Number(amount) * 100);
  expect(wb.complete).toBe(true);
  for (const key of ["sales_amount", "returns_amount", "net_amount"] as const) {
    for (const rows of [wb.rows, wb.daily]) {
      expect(rows.reduce((sum: number, row: Record<typeof key, string>) => sum + kopecks(row[key]), 0))
        .toBe(kopecks(wb.totals[key]));
    }
  }
  expect(kopecks(wb.totals.sales_amount) - kopecks(wb.totals.returns_amount)).toBe(kopecks(wb.totals.net_amount));
  expect(overview.current.revenue.complete).toBe(true);
  const dailyAccrual = overview.daily.reduce((sum: number, row: { metrics: { revenue: { value: string } } }) => sum + kopecks(row.metrics.revenue.value), 0);
  expect(dailyAccrual).toBe(kopecks(overview.current.revenue.value));
  console.log(`Учебный WB за 01–21.11.2026, коп.: выручка ${kopecks(wb.totals.sales_amount)}, возвраты ${kopecks(wb.totals.returns_amount)}, без возвратов ${kopecks(wb.totals.net_amount)}, начисления ${dailyAccrual}`);
});

if (process.env.DOC_PROFILE === "aig" && process.env.DOC_MODE === "check") {
  const settings = "/settings?tab=ai";
  const save = async (page: Page, name: string) => {
    const directory = process.env.DOC_AIG_EVIDENCE;
    if (!directory) return;
    mkdirSync(directory, { recursive: true });
    await page.screenshot({ path: join(directory, `${name}.png`), animations: "disabled" });
  };
  if (process.env.DOC_AIG_BEFORE === "1") {
    test("AIG · вкладка до изменений", async ({ page, context }) => {
      await signIn(context, "admin");
      await openPage(page, settings);
      await expect(screen(page).getByText("Слотов", { exact: true })).toBeVisible();
      await save(page, "settings-before-1440-light");
    });
  } else {
    for (const [width, height] of [[1440, 900], [390, 844]]) {
      for (const theme of ["light", "dark"] as const) {
        test(`AIG · пауза, восстановление и доступность · ${width} ${theme}`, async ({ page, context }) => {
          await page.setViewportSize({ width, height });
          await signIn(context, "admin");
          const errors = monitor(page);
          const me = await (await context.request.get(origin + "/api/v3/me")).json();
          const preferences = await context.request.put(origin + "/api/v3/me/prefs", {
            headers: { Origin: origin }, data: { ...me.prefs, theme },
          });
          expect(preferences.ok()).toBe(true);
          await openPage(page, settings);
          await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
          const enabled = screen(page).getByRole("switch", { name: "ИИ-функции: включены" });
          const disabled = screen(page).getByRole("switch", { name: "ИИ-функции: выключены" });
          await expect(enabled).toBeChecked();
          const main = screen(page);
          await expect(main.getByText("Бюджет на месяц").first()).toBeVisible();
          await expect(main.getByText("block_explain", { exact: true })).toHaveCount(0);
          await enabled.click();
          const confirmation = page.getByRole("dialog", { name: "Выключить ИИ" });
          await expect(confirmation.getByText(/Будет выключено функций: 4/)).toBeVisible();
          await confirmation.getByRole("button", { name: "Выключить ИИ" }).click();
          await expect(disabled).toBeVisible();
          await expect(main.getByText(/Последнее изменение · Олег Савельев/).first()).toBeVisible();
          const accessibility = await new AxeBuilder({ page }).include(".p18-card")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
          expect(accessibility.violations.map(({ id, nodes }) => ({ id, targets: nodes.map(({ target }) => target) }))).toEqual([]);
          await save(page, `settings-paused-${width}-${theme}`);
          try {
            await openPage(page, "/home");
            const summary = page.locator('[data-block="ai-summary"]');
            const why = page.getByRole("button", { name: "Почему?", exact: true }).first();
            await expect(summary.getByRole("button", { name: "Обновить" })).toBeDisabled();
            await expect(summary.getByText(/ИИ выключен в настройках/)).toBeVisible();
            await expect(summary.getByRole("link", { name: "Настройки → ИИ" })).toHaveAttribute("href", settings);
            await expect(why).toBeDisabled();
            const anomalies = page.locator('[data-block="anomalies"]');
            await expect(anomalies.getByText(/ИИ выключен в настройках/)).toBeVisible();
            if (width === 1440 && theme === "light") {
              await anomalies.scrollIntoViewIfNeeded();
              await save(page, "home-paused-1440-light");
              await anomalies.getByRole("button", { name: /Действия блока/ }).first().click();
              const menu = page.getByRole("menu");
              await expect(menu.getByRole("menuitem", { name: "Спросить ИИ об этом блоке" })).toBeDisabled();
              await expect(menu.getByRole("menuitem", { name: /ИИ выключен в настройках/ })).toHaveAttribute("href", settings);
              await save(page, "block-menu-paused-1440-light");
            }
            await openPage(page, "/feedback?tab=feed&kind=review");
            const review = main.locator(".p11-row").filter({ hasText: "После перевозки шов пачки разошёлся." });
            await review.getByRole("button", { name: "Ответить" }).click();
            const reply = page.getByRole("dialog");
            const draft = reply.getByRole("button", { name: "Черновик ИИ", exact: true });
            await expect(draft).toBeDisabled();
            await expect(reply.getByText(/ИИ выключен в настройках/)).toBeVisible();
            await expect(reply.getByRole("textbox", { name: "Ответ покупателю" })).toBeEditable();
            if (width === 1440 && theme === "light") await save(page, "review-paused-1440-light");
          } finally {
            await openPage(page, settings);
            await disabled.click();
            const restore = page.getByRole("dialog", { name: "Включить ИИ" });
            await expect(restore.getByText(/Будет восстановлено функций: 4/)).toBeVisible();
            await restore.getByRole("button", { name: "Включить ИИ" }).click();
            await expect(enabled).toBeChecked();
          }
          if (width === 1440 && theme === "light") await save(page, "settings-restored-1440-light");
          await openPage(page, "/home");
          await expect(page.locator('[data-block="ai-summary"]').getByRole("button", { name: "Обновить" })).toBeEnabled();
          await expect(page.getByRole("button", { name: "Почему?", exact: true }).first()).toBeEnabled();
          await openPage(page, "/feedback?tab=feed&kind=review");
          await main.locator(".p11-row").filter({ hasText: "После перевозки шов пачки разошёлся." })
            .getByRole("button", { name: "Ответить" }).click();
          await expect(page.getByRole("dialog").getByRole("button", { name: "Черновик ИИ", exact: true })).toBeEnabled();
          expect(errors).toEqual([]);
        });
      }
    }
    test("AIG · менеджер видит настройки ИИ и бюджеты без переключателей", async ({ page, context }) => {
      await signIn(context, "manager");
      await openPage(page, settings);
      const main = screen(page);
      await expect(main.getByRole("heading", { name: "Настройки ИИ" })).toBeVisible();
      await expect(main.getByText(/Включать ИИ-функции, задавать лимиты/)).toBeVisible();
      await expect(main.getByText("Бюджет на месяц").first()).toBeVisible();
      await expect(main.getByRole("switch")).toHaveCount(0);
      await expect(main.getByRole("button", { name: "Задать бюджет" })).toHaveCount(0);
      const state = await (await context.request.get(origin + "/api/v3/settings/ai/global")).json();
      const update = await context.request.put(origin + "/api/v3/settings/ai/global", {
        headers: { Origin: origin }, data: { enabled: !state.enabled, version: state.version },
      });
      expect(update.status()).toBe(403);
    });
  }
}

test("FIX62 — итоги P&L помещаются на компьютере и прокручиваются на телефоне", async ({ page, context }) => {
  await signIn(context);
  const address = "/finance?tab=pnl";
  await openPage(page, address);
  const table = screen(page).locator('[data-table-id="finance.pnl.2"]');
  const scrollport = table.locator(".table-scroll");
  const deviation = table.getByRole("columnheader", { name: "Отклонение" });
  const preliminary = table.getByRole("button", { name: "Предварительно", exact: true }).first();
  await expect(preliminary).toBeVisible();
  await scrollport.scrollIntoViewIfNeeded();
  await expect(deviation).toBeInViewport({ ratio: 1 });
  expect(await scrollport.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await preliminary.hover();
  await expect(page.getByRole("tooltip")).toHaveText(/Предварительно · суммы есть по \d+ из \d+ статей/);
  const current = moscowMonth();
  const [year, month] = current.split("-").map(Number);
  const earlier = new Date(Date.UTC(year, month - 3, 1)).toISOString().slice(0, 7);
  await openPage(page, `${address}&months=${earlier},${current}`);
  await expect(table.getByRole("row").filter({ hasText: "Чистая прибыль" })
    .getByRole("button", { name: "Предварительно", exact: true })).toHaveCount(2);
  expect(await scrollport.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await page.setViewportSize(mobile);
  await openPage(page, address);
  await deviation.scrollIntoViewIfNeeded();
  expect(await scrollport.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeGreaterThan(0);
  expect(await scrollport.evaluate((el) => el.scrollLeft)).toBeGreaterThan(0);
});

test("FIX62 — исключённые кабинеты помещаются в ячейке остатка", async ({ page, context }) => {
  await signIn(context);
  await openPage(page, "/supply?tab=replenishment");
  const table = screen(page).locator('[data-table-id="supply.replenishment"]');
  const productSearch = screen(page).getByRole("textbox", { name: "Поиск по названию или артикулу" });
  await productSearch.fill("TO-155");
  const line = table.getByRole("row").filter({ hasText: "TO-155" });
  const note = line.getByText("Без учёта: Ozon · основной кабинет", { exact: true });
  await expect(note).toBeVisible();
  await expect(line.getByText(/Количество не считается: не заданы поставщик/)).toBeVisible();
  await expect(line.getByRole("link", { name: "Параметры закупок" })).toHaveAttribute("href", "/supply?tab=parameters");
  expect(await note.evaluate((el) => {
    const bounds = el.closest("td")!.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(el);
    return [...range.getClientRects()].every((rect) => rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1);
  })).toBe(true);
  await productSearch.fill("TO-153");
  await table.getByRole("button", { name: "Без учёта: 2 кабинета", exact: true }).hover();
  await expect(page.getByRole("tooltip")).toHaveText("Без учёта: Ozon, Ozon · основной кабинет");
});

for (const role of ["head", "manager"]) {
  for (const theme of ["light", "dark"]) {
    test(`FIX65 — галерея изображений и запрос подключения (${role}, ${theme})`, async ({ page, context }) => {
      await signIn(context, role);
      const { permissions } = await (await context.request.get("/api/v3/me")).json();
      expect(permissions).toContain("integrations.request");
      await page.route("**/api/v3/me", async (route) => {
        const response = await route.fetch();
        const me = await response.json();
        await route.fulfill({ response, json: { ...me, prefs: { ...me.prefs, theme } } });
      });

      for (const viewport of [desktop, mobile]) {
        await test.step(`Галерея при ${viewport.width} px`, async () => {
          await page.setViewportSize(viewport);
          await openPage(page, "/editor");
          await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
          const shot = screen(page).locator(".e26-shot").filter({ hasText: "Батончик · учебный выпуск" });
          const hint = "Изображение сохранено в карточку товара";
          await expect(shot.locator(".badge")).toHaveText("В карточке");
          await expect(shot.locator(".badge")).toHaveAttribute("title", hint);
          if (permissions.includes("content.write")) {
            const saved = shot.getByRole("button", { name: "В карточке", exact: true });
            await expect(saved).toBeDisabled();
            await expect(saved).toHaveAttribute("title", hint);
            await expect(shot.getByRole("button", { name: "Повторить", exact: true })).toBeEnabled();
            await expect.poll(() => shot.locator(".e26-shot-actions button").evaluateAll((buttons) =>
              buttons.every((button) => {
                const card = button.closest(".e26-shot")!.getBoundingClientRect();
                const bounds = button.getBoundingClientRect();
                return button.scrollWidth <= button.clientWidth + 1 &&
                  bounds.left >= card.left - 1 && bounds.right <= card.right + 1;
              }),
            )).toBe(true);
          }
        });

        await test.step(`Запрос подключения при ${viewport.width} px`, async () => {
          await openPage(page, "/settings?tab=integrations");
          await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
          const row = screen(page).locator(".p18-stream-accounts").getByRole("row", { name: /^Кампании Ozon Performance/ });
          await expect(row.getByText("Нужен ключ API", { exact: true })).toBeVisible();
          await expect(row.getByText(/В кабинете Ozon Performance .* создайте Client ID и секрет/)).toBeVisible();
          const button = row.getByRole("button", { name: "Попросить подключить" });
          await expect(button).toBeEnabled();
          await expect.poll(() => button.evaluate((el) => {
            const { left, right, width } = el.getBoundingClientRect();
            const block = el.parentElement!;
            const { paddingInlineStart, paddingInlineEnd } = getComputedStyle(block);
            const available = block.clientWidth - parseFloat(paddingInlineStart) - parseFloat(paddingInlineEnd);
            const cell = el.closest("td")!.getBoundingClientRect();
            const scrollport = el.closest(".table-scroll")!;
            const start = scrollport.getBoundingClientRect().left + scrollport.clientLeft;
            return block.scrollWidth <= block.clientWidth + 1 &&
              el.scrollWidth <= el.clientWidth + 1 && width <= available + 1 &&
              (innerWidth > 767 || Math.abs(width - available) <= 1) &&
              left >= Math.max(cell.left, start) - 1 && right <= Math.min(cell.right, start + scrollport.clientWidth) + 1;
          })).toBe(true);

          await row.focus();
          await page.keyboard.press("Tab");
          await expect(button).toBeFocused();
          await expect.poll(() => button.evaluate((el) => {
            const { outlineStyle, outlineWidth, outlineOffset } = getComputedStyle(el);
            if (!el.matches(":focus-visible") || outlineStyle === "none" || parseFloat(outlineWidth) <= 0) return false;
            const ring = Math.max(0, parseFloat(outlineWidth) + parseFloat(outlineOffset));
            const bounds = el.getBoundingClientRect();
            if (bounds.left - ring < -1 || bounds.right + ring > innerWidth + 1 ||
              bounds.top - ring < -1 || bounds.bottom + ring > innerHeight + 1) return false;
            for (let parent = el.parentElement; parent; parent = parent.parentElement) {
              const { overflowX, overflowY } = getComputedStyle(parent);
              const box = parent.getBoundingClientRect();
              const left = box.left + parent.clientLeft;
              const top = box.top + parent.clientTop;
              if (overflowX !== "visible" && (bounds.left - ring < left - 1 || bounds.right + ring > left + parent.clientWidth + 1)) return false;
              if (overflowY !== "visible" && (bounds.top - ring < top - 1 || bounds.bottom + ring > top + parent.clientHeight + 1)) return false;
            }
            return true;
          })).toBe(true);
        });
      }
    });
  }
}
