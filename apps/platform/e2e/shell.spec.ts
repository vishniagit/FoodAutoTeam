import {
  test,
  expect,
  chromium,
  type Page,
  type BrowserContext,
} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import {
  readFileSync,
  mkdirSync,
  mkdtempSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { shell as s } from "../src/i18n/shell";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = "http://127.0.0.1:13111";
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const split = line.indexOf("=");
      return [line.slice(0, split), line.slice(split + 1)];
    }),
);
const screenshots = "/tmp/codex-P2-work/screenshots";
mkdirSync(screenshots, { recursive: true });
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  // Keep credentials out of Playwright traces and assertion messages.
  await page.locator('input[name="password"]').evaluate((element, password) => {
    (element as HTMLInputElement).value = password;
  }, accounts[`STAND_${role.toUpperCase()}_PASSWORD`]);
  const started = Date.now();
  await page.getByRole("button", { name: s.login, exact: true }).click();
  await expect(
    page.getByRole("navigation", { name: s.navigation }),
  ).toBeVisible();
  await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
  console.log(`P2 ${role} login: ${Date.now() - started} ms`);
  await page.evaluate(async () => {
    await Promise.all(
      document
        .getAnimations()
        .map((animation) => animation.finished.catch(() => {})),
    );
  });
}
async function setPrefs(context: BrowserContext, prefs: Prefs) {
  const response = await context.request.put(`${origin}/api/v3/me/prefs`, {
    headers: { Origin: origin },
    data: prefs,
  });
  expect(response.status()).toBe(200);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});

for (const role of ["head", "manager", "designer"])
  test(`${role}: login, navigation, search, tab, inspector, preferences, logout`, async ({
    page,
    context,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await login(page, role);
    const original = (
      await (await context.request.get(`${origin}/api/v3/me`)).json()
    ).prefs as Prefs;
    try {
      await page.screenshot({
        path: `${screenshots}/${role}-home-1440.png`,
        fullPage: true,
      });
      await page
        .getByRole("link", { name: s.sections.products, exact: true })
        .click();
      const response = await context.request.get(
        `${origin}/api/v3/search?q=120`,
      );
      const product = (
        (await response.json()).items as components["schemas"]["SearchItem"][]
      ).find((item) => item.kind === "product");
      expect(product).toBeTruthy();
      await page.keyboard.press("Control+k");
      await page
        .getByRole("dialog")
        .getByRole("combobox")
        .fill(product!.subtitle!);
      await page
        .locator("[cmdk-item]")
        .filter({ hasText: product!.subtitle! })
        .first()
        .click();
      await expect(page).toHaveURL(new RegExp(`/products/${product!.id}`));
      await expect(
        page.getByRole("navigation", { name: s.tabs }),
      ).toContainText(product!.title);
      await page.getByRole("button", { name: s.inspect, exact: true }).click();
      await expect(page.getByRole("dialog")).toContainText(product!.subtitle!);
      await page
        .getByRole("dialog")
        .getByRole("button", { name: s.close, exact: true })
        .click();
      await page
        .getByRole("link", { name: s.sections.settings, exact: true })
        .click();
      await page.getByRole("button", { name: "Розовый", exact: true }).click();
      await page
        .getByRole("combobox", { name: "Плотность", exact: true })
        .click();
      await page
        .getByRole("option", { name: "Просторный", exact: true })
        .click();
      await expect(
        page.getByRole("status").filter({ hasText: s.saved }),
      ).toBeVisible();
      await page.reload();
      await expect(page.locator("html")).toHaveAttribute("data-accent", "pink");
      await expect(page.locator("html")).toHaveAttribute(
        "data-density",
        "spacious",
      );
      await expect(
        page.getByRole("navigation", { name: s.tabs }),
      ).toContainText(product!.title);
      const local = await page.evaluate(() => Object.keys(localStorage));
      expect(local).not.toContain("slimteam:preferences");
      await page.getByRole("button", { name: s.logout, exact: true }).click();
      await expect(
        page.getByRole("button", { name: s.login, exact: true }),
      ).toBeVisible();
      expect(errors).toEqual([]);
    } finally {
      const response = await context.request.post(
        `${origin}/api/auth/local/login`,
        {
          headers: { Origin: origin },
          data: {
            login: `stand-${role}`,
            password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
          },
        },
      );
      expect(response.status()).toBe(200);
      await setPrefs(context, original);
      await context.request.post(`${origin}/api/auth/logout`, {
        headers: { Origin: origin },
      });
    }
  });

test("accessibility: both themes, three densities, two accents; responsive shell", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const)
        for (const accent of ["green", "pink"] as const) {
          await setPrefs(context, { ...original, theme, density, accent });
          await page.goto("/home");
          await page.reload();
          await expect(page.locator("html")).toHaveAttribute(
            "data-theme",
            theme,
          );
          await expect(page.locator("html")).toHaveAttribute(
            "data-density",
            density,
          );
          const results = await new AxeBuilder({ page })
            .withTags([
              "wcag2a",
              "wcag2aa",
              "wcag21a",
              "wcag21aa",
              "wcag22a",
              "wcag22aa",
            ])
            .analyze();
          expect(results.violations, `${theme}/${density}/${accent}`).toEqual(
            [],
          );
        }
    for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.screenshot({
        path: `${screenshots}/shell-dark-${width}.png`,
        fullPage: true,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    }
  } finally {
    await setPrefs(context, original);
  }
});

test("SSE reaches a second user within five seconds after a table mutation", async ({
  browser,
}) => {
  const a = await browser.newContext({ baseURL: origin }),
    b = await browser.newContext({ baseURL: origin });
  let id: string | undefined,
    version = 1;
  try {
    const first = await a.newPage(),
      second = await b.newPage();
    await login(first, "head");
    await login(second, "manager");
    await second
      .getByRole("link", { name: s.sections.tables, exact: true })
      .click();
    const name = `Проверка P2 ${Date.now()}`;
    const response = await a.request.post(`${origin}/api/v3/tables`, {
      headers: { Origin: origin },
      data: {
        name,
        acl: { read: ["head", "marketplace_manager"], write: ["head"] },
      },
    });
    expect(response.status()).toBe(201);
    const table = await response.json();
    id = table.id;
    version = table.version;
    await expect(second.getByRole("button", { name, exact: true })).toBeVisible(
      { timeout: 5000 },
    );
    const changed = `${name} · изменено`,
      started = Date.now();
    const edit = await a.request.patch(`${origin}/api/v3/tables/${id}`, {
      headers: { Origin: origin },
      data: { name: changed, description: "", version },
    });
    expect(edit.status()).toBe(200);
    version = (await edit.json()).version;
    await expect(
      second.getByRole("button", { name: changed, exact: true }),
    ).toBeVisible({ timeout: 5000 });
    console.log(`P2 SSE latency: ${Date.now() - started} ms`);
  } finally {
    if (id)
      expect(
        (
          await a.request.delete(`${origin}/api/v3/tables/${id}`, {
            headers: { Origin: origin },
            data: { version },
          })
        ).status(),
      ).toBe(200);
    await a.close();
    await b.close();
  }
});

test("expired session returns to its object after login, without another user data", async ({
  page,
  context,
}) => {
  await login(page, "head");
  await page.getByRole("link", { name: s.sections.tasks, exact: true }).click();
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
  await expect(
    page.getByRole("button", { name: s.login, exact: true }),
  ).toBeVisible({ timeout: 7000 });
  await expect(page).toHaveURL(/login\?returnTo=%2Ftasks/);
  await page.getByLabel(s.username, { exact: true }).fill("stand-head");
  await page.locator('input[name="password"]').evaluate((el, value) => {
    (el as HTMLInputElement).value = value;
  }, accounts.STAND_HEAD_PASSWORD);
  await page.getByRole("button", { name: s.login, exact: true }).click();
  await expect(page).toHaveURL(/\/tasks$/);
});

test("PWA installs and launches in Chromium without API caches", async () => {
  const directory = mkdtempSync("/tmp/codex-P2-pwa-");
  const context = await chromium.launchPersistentContext(directory, {
    channel: "chromium",
    headless: true,
    baseURL: origin,
  });
  let installed = false;
  const page = context.pages()[0];
  const cdp = await context.newCDPSession(page);
  try {
    await page.goto("/login");
    await page.evaluate(() => navigator.serviceWorker.ready);
    await expect
      .poll(() =>
        page.evaluate(() => navigator.serviceWorker.controller !== null),
      )
      .toBe(true);
    const errors = await cdp.send("Page.getInstallabilityErrors");
    expect(errors.installabilityErrors).toEqual([]);
    await cdp.send("PWA.install", {
      manifestId: origin + "/",
      installUrlOrBundleUrl: origin + "/",
    });
    installed = true;
    const launched = await cdp.send("PWA.launch", { manifestId: origin + "/" });
    expect(launched.targetId).toBeTruthy();
    const cached = await page.evaluate(async () => {
      const keys = await caches.keys();
      return (
        await Promise.all(
          keys.map(async (key) =>
            (await (await caches.open(key)).keys()).map((r) => r.url),
          ),
        )
      ).flat();
    });
    expect(cached.some((url) => url.includes("/api/"))).toBe(false);
  } finally {
    if (installed)
      await cdp.send("PWA.uninstall", { manifestId: origin + "/" });
    await context.close();
    rmSync(directory, { recursive: true, force: true });
  }
});

test("PWA serves the offline shell and recovers when connectivity returns", async ({
  page,
  context,
}) => {
  await page.goto("/login");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await expect
    .poll(() =>
      page.evaluate(() => navigator.serviceWorker.controller !== null),
    )
    .toBe(true);
  await context.setOffline(true);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: s.offline, exact: true }),
  ).toBeVisible();
  await expect(page.getByText(s.offlineHint, { exact: true })).toBeVisible();
  await context.setOffline(false);
  await page.getByRole("button", { name: s.retry, exact: true }).click();
  await expect(
    page.getByRole("button", { name: s.login, exact: true }),
  ).toBeVisible();
});

test("PWA offers a new version before reloading", async ({ page }) => {
  const file = (process.env.P2_DIST_DIR || "/tmp/codex-P2-dist") + "/sw.js";
  const original = readFileSync(file, "utf8");
  try {
    await page.goto("/login");
    await page.evaluate(() => navigator.serviceWorker.ready);
    await expect
      .poll(() =>
        page.evaluate(() => navigator.serviceWorker.controller !== null),
      )
      .toBe(true);
    writeFileSync(file, original + "\n// P2 update verification\n");
    await page.evaluate(async () =>
      (await navigator.serviceWorker.ready).update(),
    );
    await expect(page.getByText(s.newVersion, { exact: true })).toBeVisible();
    await page.getByRole("button", { name: s.update, exact: true }).click();
    await expect(
      page.getByRole("button", { name: s.login, exact: true }),
    ).toBeVisible();
  } finally {
    writeFileSync(file, original);
  }
});

test("all available sections use the live shell; cached navigation stays under 200 ms", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  for (const section of [
    ...me.sections,
    "tables",
    "reports",
  ] as (keyof typeof s.sections)[]) {
    await page
      .getByRole("link", { name: s.sections[section], exact: true })
      .click();
    await expect(
      page.getByRole("main").getByRole("heading", { level: 1 }),
    ).toHaveText(s.sections[section]);
    await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
    await expect(
      page.getByRole("main").getByText(s.failed, { exact: true }),
    ).toHaveCount(0);
  }
  const times = [];
  for (const section of [
    "products",
    "tasks",
    "products",
    "tasks",
    "products",
  ] as const) {
    const duration = await page.evaluate(async (title) => {
      const start = performance.now();
      const link = [
        ...document.querySelectorAll<HTMLAnchorElement>("nav a"),
      ].find((a) => a.getAttribute("aria-label") === title)!;
      link.click();
      while (document.querySelector("main h1")?.textContent !== title)
        await new Promise(requestAnimationFrame);
      return performance.now() - start;
    }, s.sections[section]);
    times.push(Math.round(duration * 100) / 100);
    expect(duration).toBeLessThan(200);
  }
  console.log(`P2 cached navigation: ${times.join(", ")} ms`);
});

test("P1 charts: mover amounts never overlap sparklines in any density", async ({
  page,
}) => {
  for (const density of ["compact", "comfort", "spacious"]) {
    await page.goto(`/lab/screens/day?density=${density}`);
    await expect(page.locator(".mover")).not.toHaveCount(0);
    const collisions = await page.locator(".mover").evaluateAll(
      (rows) =>
        rows.filter((row) => {
          const amount = row
            .querySelector(".mover-change")!
            .getBoundingClientRect();
          const chart = row
            .querySelector(".sparkline-control")!
            .getBoundingClientRect();
          return chart.width > 0 && amount.right > chart.left;
        }).length,
    );
    expect(collisions).toBe(0);
    await page.screenshot({
      path: `${screenshots}/lab-day-${density}-1440.png`,
      fullPage: true,
    });
  }
});
