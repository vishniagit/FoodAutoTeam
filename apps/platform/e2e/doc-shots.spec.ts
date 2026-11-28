import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { sectionTabs } from "../src/experience/section-routing";
import { helpAddress } from "../src/help/article";
import type { ShotSize } from "../src/help/shot-manifest";
import { prepareStep } from "./doc-flows";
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
const desktop = { width: 1440, height: 900 };
const mobile = { width: 390, height: 844 };
const previewRequests = new Set([
  "/api/v3/me/prefs",
  "/api/v3/views",
  "/api/v3/products/matrix/preview",
  "/api/v3/imports/inspect",
  "/api/v3/imports/preview",
  "/api/v3/supply/procurement/orders/preview",
  "/api/v3/reports/query",
  "/api/v3/reports/batch",
  "/api/v3/reports/chart-guidance",
  "/api/v3/feedback/send", // Creates the local preview. The confirmation route is outside this allowlist.
]);

async function signIn(context: BrowserContext, role = "head") {
  await context.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort("blockedbyclient");
    if (
      !["GET", "HEAD"].includes(request.method()) &&
      !previewRequests.has(url.pathname)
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

async function prepareExample(page: Page, address: string) {
  const url = new URL(address, origin);
  const tab = url.searchParams.get("tab");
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
    ["/new-products", "/editor"].includes(url.pathname) &&
    tab === "packaging"
  ) {
    await screen(page).getByRole("combobox", { name: "Выбрать товар" }).click();
    await page
      .getByRole("option", {
        name: "CLEAN · Арахис без замечаний",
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
        name: "ISSUES · Арахис с замечаниями",
        exact: true,
      })
      .click();
  }
}

function monitor(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (
      url.origin === origin &&
      url.pathname.startsWith("/api/") &&
      response.status() >= 500
    )
      errors.push(
        `${response.request().method()} ${url.pathname}: ${response.status()}`,
      );
  });
  return errors;
}

async function inspect(page: Page, failure: unknown) {
  const detail = failure instanceof Error ? failure.message : String(failure);
  if (!process.env.DOC_DEBUG) return detail;
  const debug = await screen(page)
    .innerText({ timeout: 600 })
    .catch(() => "");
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

test("учебные иллюстрации и обход справки", async ({ page, context }) => {
  await signIn(context);
  const errors = monitor(page);
  const failures: string[] = [];
  const shots = frames();
  const overview = shots.filter((frame) => frame.overview);
  if (process.env.DOC_MODE === "check") {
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
    const matches = (id: string) =>
      !filter?.length ||
      filter.some((token) =>
        token.endsWith("*") ? id.startsWith(token.slice(0, -1)) : id === token,
      );
    const pending = shots.filter(
      ({ shot }) =>
        matches(shot.id) || (shot.mobile && matches(shot.id + "-m")),
    );
    expect(pending.length, "Фильтр не нашёл ни одного кадра").toBeGreaterThan(
      0,
    );
    mkdirSync(output, { recursive: true });
    const captured: Record<string, ShotSize> = {};
    for (const { topic, shot, step, overview } of pending) {
      for (const id of [shot.id, ...(shot.mobile ? [shot.id + "-m"] : [])]) {
        if (!matches(id)) continue;
        try {
          errors.length = 0;
          await page.setViewportSize(id === shot.id ? desktop : mobile);
          await openPage(page, topic.href);
          if (overview || shot.id === "report-build")
            await prepareExample(page, topic.href);
          const target = overview ? undefined : await prepareStep(page, shot);
          const allowEmpty =
            !overview && /пустое состояние|нет данных/i.test(shot.target);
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
          console.log(`OK ${id} ${size.w}×${size.h} ${size.bytes} Б`);
        } catch (error) {
          failures.push(id + " — " + (await inspect(page, error)));
          console.warn(failures.at(-1));
        }
      }
    }
    if (Object.keys(captured).length) publishPictures(captured);
  }
  if (process.env.DOC_MODE === "check")
    for (const item of failures) console.warn(item);
  expect(failures.map((item) => item.split("\n")[0])).toEqual([]);
});

if (process.env.DOC_MODE === "check") {
  for (const role of ["manager", "designer"]) {
    test(`доступ к справке для роли ${role}`, async ({ page, context }) => {
      await signIn(context, role);
      await openPage(page, "/help?section=products#products-registry");
      await expect(screen(page).getByTestId("help-article")).toBeVisible();
      await expect(page.locator("#products-registry")).toBeFocused();
    });
  }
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
