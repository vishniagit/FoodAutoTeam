import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { existsSync, readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { sectionTabs } from "../src/experience/section-routing";

const origin = "http://127.0.0.1:13186";
const evidence = process.env.V3_EVIDENCE_DIR || new URL("../../../docs/platform/reports/V3-evidence/", import.meta.url).pathname;
const accounts = Object.fromEntries(readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
  .split("\n").filter(line => line.includes("=")).map(line => {
    const i = line.indexOf("=");
    return [line.slice(0, i), line.slice(i + 1).replace(/^["']|["']$/g, "")];
  }));
const sessions = new Map<string, Awaited<ReturnType<BrowserContext["cookies"]>>>();

async function setup(page: Page, role = "head", theme = "light", before = false) {
  await page.route("**/*", async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== origin && !["blob:", "data:"].includes(url.protocol)) {
      if (request.resourceType() === "image") return route.fulfill({contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'});
      return route.abort();
    }
    if (url.pathname === "/api/v3/events") return route.fulfill({contentType: "text/event-stream", body: ": v3\n\n"});
    if (url.pathname === "/api/v3/me" && request.method() === "GET") {
      const response = await route.fetch(), me = await response.json();
      return route.fulfill({response, json: {...me, prefs: {...me.prefs, theme, density: "comfort", reduced_motion: false, open_tabs: [],
        help_progress: Object.fromEntries(["shell", "home", ...Object.keys(sectionTabs)].map(section => [`${section}-v1`, "skipped"])),
            sales: {...me.prefs.sales, period: "2026-10", provider: "all", compare: "previous_period"},
        onboarding: {dismissed: true}}}});
    }
    if (["PUT", "PATCH", "DELETE"].includes(request.method()) || request.method() === "POST" && !["/api/auth/local/login", "/api/v3/reports/query", "/api/v3/reports/chart-guidance"].includes(url.pathname))
      return route.fulfill({json: {}});
    if (request.method() === "POST") return route.continue({headers: {...request.headers(), origin: "http://127.0.0.1:13110"}});
    if (before && process.env.V3_ORIGINAL_APP !== "true" && url.pathname.startsWith("/src/") && url.pathname.endsWith(".css")) {
      const original = execFileSync("git", ["show", `HEAD:apps/platform${url.pathname}`], {encoding: "utf8"});
      const response = await route.fetch(), source = await response.text();
      return route.fulfill({response, body: source.replace(/const __vite__css = "[^\n]*"/, () => `const __vite__css = ${JSON.stringify(original)}`)});
    }
    return route.continue();
  });
  if (sessions.has(role)) await page.context().addCookies(sessions.get(role)!);
  else {
    const response = await page.request.post(origin + "/api/auth/local/login", {
      headers: {Origin: "http://127.0.0.1:13110"},
      data: {login: `stand-${role}`, password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`]},
    });
    expect(response.status()).toBe(200);
    sessions.set(role, await page.context().cookies());
  }
}

for (const role of ["head", "manager", "designer"])
  test(`${role}: stable hover and inner keyboard focus`, async ({page}) => {
    await setup(page, role);
    await page.emulateMedia({reducedMotion: "no-preference"});
    await page.goto("/home", {waitUntil: "domcontentloaded"});
    const card = page.locator("main .card:visible").first();
    await expect(card).toBeVisible();
    await page.waitForTimeout(500);
    const before = await card.boundingBox();
    await card.hover();
    expect(await card.boundingBox()).toEqual(before);
    expect(await card.evaluate(el => getComputedStyle(el).transform)).toBe("none");
    await page.emulateMedia({reducedMotion: "reduce"});
    await page.setViewportSize({width: 390, height: 1000});
    await page.goto("/tasks", {waitUntil: "domcontentloaded"});
    const view = page.getByRole("button", {name: "Без срока", exact: true});
    await view.focus();
    await expect.poll(() => view.evaluate(el => {
      const rect = el.getBoundingClientRect(), parent = el.parentElement!.getBoundingClientRect();
      return rect.left >= parent.left && rect.right <= parent.right;
    })).toBe(true);
    await page.goto("/products?tab=documents", {waitUntil: "domcontentloaded"});
    const tab = page.getByRole("tab", {name: "Документы", exact: true});
    if (await tab.count()) {
      await tab.focus();
      await expect.poll(() => tab.evaluate(el => el.getBoundingClientRect().right <= el.parentElement!.getBoundingClientRect().right)).toBe(true);
    }
  });

test("checkbox selection has clearance in each density", async ({page}) => {
  await setup(page);
  await page.goto("/products", {waitUntil: "domcontentloaded"});
  const select = page.getByRole("checkbox").first();
  await expect(select).toBeVisible();
  for (const density of ["compact", "comfort", "spacious"]) {
    await page.evaluate(density => document.documentElement.dataset.density = density, density);
    const geometry = await select.evaluate(el => {
      const b = el.getBoundingClientRect(), cell = el.closest("th,td")!.getBoundingClientRect();
      const mark = getComputedStyle(el, "::before");
      return {w: b.width, h: b.height, left: b.left - cell.left, right: cell.right - b.right, top: b.top - cell.top, bottom: cell.bottom - b.bottom, mark: parseFloat(mark.width)};
    });
    expect(geometry.w).toBe(32); expect(geometry.h).toBe(32); expect(geometry.mark).toBe(18);
    expect(geometry.left).toBeGreaterThanOrEqual(12); expect(geometry.right).toBeGreaterThanOrEqual(12);
    expect(geometry.top).toBeGreaterThanOrEqual(8); expect(geometry.bottom).toBeGreaterThanOrEqual(8);
  }
  await select.click();
  await expect(select).toHaveAttribute("data-state", "checked");
  // No write reaches the API: row selection is local UI state.
});

if (process.env.V3_CAPTURE_F6B === "true") test("refresh reviewed F6b screenshots after shared geometry changes", async ({page}) => {
  await setup(page);
  const folder = new URL("../../../docs/platform/reports/F6b-evidence/", import.meta.url).pathname;
  for (const [name, route] of [["home", "/home"], ["sales", "/sales"], ["reports", "/reports?tab=builder"]]) {
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 1000});
      await page.goto(route, {waitUntil: "domcontentloaded"});
      await expect(page.locator(".live-shell main")).toBeVisible();
      await expect(page.locator("main .skeleton:visible")).toHaveCount(0);
      await page.waitForTimeout(400);
      for (const theme of ["light", "dark"]) {
        await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
        // The finite intercepted SSE fixture can generate a transport toast.
        await page.locator(".connection-banner,[data-sonner-toast]").filter({hasText: /соединени|нет\s+связи/i}).evaluateAll(els => els.forEach(el => (el as HTMLElement).style.visibility = "hidden"));
        await page.screenshot({path: `${folder}/after-${name}-${theme}-${width}.png`, fullPage: true});
      }
    }
  }
});

test("the phone action journal keeps a whole card and its keyboard menu visible", async ({page}) => {
  await setup(page);
  await page.setViewportSize({width: 390, height: 1000});
  await page.goto("/autopilot?tab=journal", {waitUntil: "domcontentloaded"});
  const card = page.locator(".autopilot .data-card").first();
  await expect(card).toBeVisible();
  expect((await card.boundingBox())!.width).toBeLessThanOrEqual(358);
  const menu = card.locator(".p24-menu-button");
  await menu.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("menu")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
});

test("the desktop manager journal keeps its focused row inside the scrollport", async ({page}) => {
  await setup(page, "manager");
  await page.goto("/autopilot?tab=journal", {waitUntil: "domcontentloaded"});
  const row = page.locator(".autopilot .p12-table tbody tr[tabindex='0']").first();
  await expect(row).toBeVisible();
  await row.focus();
  await expect.poll(() => row.evaluate(el => {
    const box = el.getBoundingClientRect(), clip = el.closest(".table-scroll")!.getBoundingClientRect();
    return box.left >= clip.left && box.right <= clip.right;
  })).toBe(true);
  await page.keyboard.press("Shift+F10");
  await expect(page.getByRole("menu")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(row).toBeFocused();
});

test("phone product matching reveals the focused name beside the sticky article", async ({page}) => {
  await setup(page, "manager");
  await page.setViewportSize({width: 390, height: 1000});
  await page.goto("/products?tab=matching", {waitUntil: "domcontentloaded"});
  const names = page.locator(".p4-match-name");
  await expect(names.first()).toBeVisible();
  for (const name of (await names.all()).slice(0, 4)) {
    await name.focus();
    await expect.poll(() => name.evaluate(el => {
      const box = el.getBoundingClientRect(), clip = el.closest(".table-scroll")!.getBoundingClientRect();
      const painted = document.elementFromPoint(box.left + 2, box.top + box.height / 2);
      return box.left >= clip.left && box.right <= clip.right && !!painted && el.contains(painted);
    })).toBe(true);
  }
});

test("virtual competitor rows keep their height and identity after scrolling and hovering", async ({page}) => {
  await setup(page);
  const duplicateKeys: string[] = [];
  page.on("console", message => {if (message.type() === "error" && /same key/.test(message.text())) duplicateKeys.push(message.text());});
  await page.goto("/sales?tab=prices", {waitUntil: "domcontentloaded"});
  await page.getByRole("tab", {name: "Конкуренты", exact: true}).click();
  const table = page.locator(".p17-competition-grid .virtual-table");
  await expect(table).toBeVisible();
  await expect(table.locator("tr[data-index]").first()).toBeAttached();
  await table.evaluate(el => el.scrollTop = 400);
  await page.waitForTimeout(150);
  const index = await table.locator("tr[data-index]").evaluateAll(rows => {
    const clip = rows[0].closest(".table-scroll")!.getBoundingClientRect();
    return rows.find(row => {const box = row.getBoundingClientRect(); return box.top >= clip.top + 100 && box.bottom <= clip.bottom - 4;})?.getAttribute("data-index");
  });
  expect(index).toBeTruthy();
  const row = table.locator(`tr[data-index="${index}"]`);
  await page.mouse.move(0, 0);
  const before = (await row.boundingBox())!;
  const viewport = (await table.boundingBox())!;
  await page.mouse.move(before.x + Math.min(before.width / 2, viewport.width / 2), before.y + 15);
  await page.waitForTimeout(150);
  expect(await row.boundingBox()).toEqual(before);
  expect(duplicateKeys).toEqual([]);
});

test("a cached section transition paints within 200 ms", async ({page}) => {
  await setup(page);
  await page.goto("/products", {waitUntil: "domcontentloaded"});
  await expect(page.getByRole("checkbox").first()).toBeVisible();
  const times = [];
  for (let index = 0; index < 3; index++) {
    await page.locator('.sidebar a[href="/home"]').first().click();
    await expect(page.getByRole("heading", {name: "Мой день", level: 1, exact: true})).toBeVisible();
    await page.evaluate(() => {
      const root = document.documentElement;
      root.dataset.v3CacheDuration = "";
      document.querySelector('.sidebar a[href="/products"]')!.addEventListener("click", () => {
        const started = performance.now();
        const observer = new MutationObserver(() => {
          const heading = [...document.querySelectorAll("main h1")].find(el => el.checkVisibility({visibilityProperty: true}));
          if (heading?.textContent?.trim() !== "Товары") return;
          observer.disconnect();
          requestAnimationFrame(() => root.dataset.v3CacheDuration = String(performance.now() - started));
        });
        observer.observe(document.querySelector("main")!, {subtree: true, childList: true, characterData: true, attributes: true});
      }, {once: true});
    });
    await page.locator('.sidebar a[href="/products"]').first().click();
    await expect.poll(() => page.evaluate(() => Number(document.documentElement.dataset.v3CacheDuration))).toBeGreaterThan(0);
    times.push(await page.evaluate(() => Number(document.documentElement.dataset.v3CacheDuration)));
  }
  mkdirSync(evidence, {recursive: true});
  writeFileSync(`${evidence}/cached-navigation.json`, JSON.stringify({route: "/products", milliseconds: times}, null, 2));
  expect(Math.max(...times)).toBeLessThan(200);
});

test("V3 before/after evidence and axe in both themes and all densities", async ({page}) => {
  const before = process.env.V3_BEFORE === "true", phase = before ? "before" : "after";
  const captureOnly = process.env.V3_CAPTURE_ONLY === "true";
  await setup(page, "head", "light", before);
  await page.emulateMedia({reducedMotion: "no-preference"});
  mkdirSync(evidence, {recursive: true});
  const results = [];
  const hover = [];
  let reviewMonth = "2026-10";
  const availability: {month: string; status: number; rows: number}[] = [];
  if (before && existsSync(`${evidence}/expenses-after.json`)) {
    reviewMonth = JSON.parse(readFileSync(`${evidence}/expenses-after.json`, "utf8")).month;
  } else {
    // Prefer a real populated period for the checkbox evidence; never seed expenses.
    for (const month of ["2026-10", "2026-11", "2026-09"]) {
      const response = await page.request.get(`${origin}/api/v3/expenses/suggestions?period=${month}&limit=1&offset=0`);
      const rows = response.ok() ? (await response.json()).items?.length ?? 0 : 0;
      availability.push({month, status: response.status(), rows});
      if (rows) {reviewMonth = month; break;}
    }
  }
  writeFileSync(`${evidence}/expenses-${phase}.json`, JSON.stringify({month: reviewMonth, availability}, null, 2));
  const screens: [string, string, number][] = [
    ["home", "/home", 1440], ["products", "/products", 1440],
    ["expenses-review", `/finance?tab=expenses&expenseTab=review&months=${reviewMonth}`, 1440],
    ["tasks", "/tasks", 1440], ["mobile", "/tasks", 390],
  ];
  for (const [name, url, width] of screens) {
    await page.setViewportSize({width, height: 1000});
    await page.goto(url, {waitUntil: "domcontentloaded"});
    await page.mouse.move(0, 0);
    await expect(page.locator(".live-shell main")).toBeVisible();
    await expect(page.locator("main .skeleton:visible")).toHaveCount(0);
    await page.waitForTimeout(400);
    for (const theme of name === "home" ? ["light", "dark"] : ["light"]) {
      await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
      if (name === "home") {
        await page.mouse.move(0, 0);
        await page.waitForTimeout(200);
        const card = page.locator("main .card:visible").first();
        const resting = await card.boundingBox();
        await card.hover();
        await page.waitForTimeout(200);
        const transform = await card.evaluate(el => getComputedStyle(el).transform);
        hover.push({theme, width, resting, hovered: await card.boundingBox(), transform});
        expect(transform === "none").toBe(!before);
      }
      await page.locator(".connection-banner,[data-sonner-toast]").filter({hasText: /соединени|нет\s+связи/i}).evaluateAll(els => els.forEach(el => (el as HTMLElement).style.visibility = "hidden"));
      await page.screenshot({path: `${evidence}/${phase}-${name}-${theme}-${width}.png`});
    }
    if (!before && !captureOnly) for (const theme of ["light", "dark"]) for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(({theme, density}) => {document.documentElement.dataset.theme = theme; document.documentElement.dataset.density = density;}, {theme, density});
      await page.evaluate(async () => {
        // Theme colours transition when motion is allowed. Audit the completed
        // state, after the browser has created and finished those transitions.
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        await Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity)
          .map(animation => animation.finished.catch(() => {})));
      });
      const violations = (await new AxeBuilder({page}).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()).violations;
      results.push({screen: name, width, theme, density, violations});
    }
  }
  writeFileSync(`${evidence}/hover-${phase}.json`, JSON.stringify(hover, null, 2));
  if (!before && !captureOnly) {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(results, null, 2));
    expect(results.flatMap(result => result.violations)).toEqual([]);
  }
});
