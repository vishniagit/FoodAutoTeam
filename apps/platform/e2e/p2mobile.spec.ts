import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { shell as s } from "../src/i18n/shell";
import { mobileCopy as t } from "../src/i18n/mobile";

const origin = "http://127.0.0.1:13112";
const evidence = resolve("../../docs/platform/reports/P2mobile-evidence");
const work = "/tmp/codex-P2mobile-work";
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("=") && !line.startsWith("#"))
    .map((line) => {
      const at = line.indexOf("=");
      return [
        line.slice(0, at),
        line.slice(at + 1).replace(/^["']|["']$/g, ""),
      ];
    }),
);
async function login(context: BrowserContext, role = "head") {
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
}
test.beforeEach(async ({ context }) => {
  await context.route("**/*", async (route) => {
    if (new URL(route.request().url()).hostname !== "127.0.0.1")
      await route.abort();
    else await route.continue();
  });
});
test.afterEach(async ({ context }) => {
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
});

async function ready(
  page: Page,
  path: string,
  theme = "light",
  density = "comfort",
) {
  await page.goto(path);
  await expect(page.locator(".live-shell")).toBeVisible();
  await expect(page.locator("main .skeleton")).toHaveCount(0, {
    timeout: 90_000,
  });
  await page.evaluate(
    ({ theme, density }) => {
      document.documentElement.dataset.theme = theme;
      document.documentElement.dataset.density = density;
    },
    { theme, density },
  );
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
}
async function overflow(page: Page) {
  return page.evaluate(() => ({
    width: innerWidth,
    scroll: document.documentElement.scrollWidth,
    offenders: [...document.querySelectorAll("main *")]
      .filter((el) => {
        const rect = el.getBoundingClientRect();
        return (
          rect.right > innerWidth + 1 &&
          !el.closest(
            ".table-scroll, .table-container, .data-grid, .gdg-wmyidgi",
          )
        );
      })
      .slice(0, 12)
      .map((el) => ({
        tag: el.tagName,
        class: el.className,
        right: el.getBoundingClientRect().right,
      })),
  }));
}

test("before: original acceptance screenshots", async ({ page, context }) => {
  test.skip(process.env.P2MOBILE_BEFORE !== "true");
  await login(context);
  for (const section of ["home", "team", "new-products"]) {
    await ready(page, `/${section}`);
    await page.screenshot({ path: `${evidence}/before-${section}-390.png` });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await ready(page, "/editor");
  const products = await (
    await context.request.get(`${origin}/api/v3/products?limit=1`)
  ).json();
  const sku = products.items[0]?.id;
  if (sku) {
    await ready(page, `/editor?sku=${sku}`);
    await expect(page.locator("[data-fonts-ready=true]")).toBeVisible();
  }
  await page.screenshot({ path: `${evidence}/before-editor-1440.png` });
});

for (const role of ["head", "manager", "designer"] as const) {
  test(`${role}: every permitted section at 390, 430, 768 and 1440; accessible light/dark`, async ({
    page,
    context,
  }) => {
    test.skip(process.env.P2MOBILE_BEFORE === "true");
    await login(context, role);
    const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
    const sections: string[] = [
      ...new Set<string>([
        ...me.sections,
        ...(me.permissions.includes("tables.read") ? ["tables"] : []),
        ...(me.permissions.includes("reports.read") ? ["reports"] : []),
        ...(me.permissions.includes("mp_actions.read") ? ["factory"] : []),
        ...(me.permissions.includes("design.read") ||
        ["sales.read", "mp_actions.read"].every((p) =>
          me.permissions.includes(p),
        )
          ? ["editor"]
          : []),
      ]),
    ];
    const checks: unknown[] = [];
    const failures: unknown[] = [];
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    for (const width of [390, 430, 768, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      for (const section of sections) {
        await ready(page, `/${section}`);
        const dimensions = await overflow(page);
        checks.push({ role, section, width, dimensions });
        writeFileSync(
          `${evidence}/layout-${role}.json`,
          JSON.stringify(checks, null, 2),
        );
        if (dimensions.scroll > width + 1)
          failures.push({ section, width, dimensions });
        if (width === 390 && role === "head")
          await page.screenshot({
            path: `${evidence}/${section}-light-390.png`,
          });
        for (const theme of [390, 1440].includes(width)
          ? ["light", "dark"]
          : ["light"]) {
          await page.evaluate((theme) => {
            document.documentElement.dataset.theme = theme;
          }, theme);
          await page.waitForTimeout(300);
          const result = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({
            role,
            section,
            width,
            theme,
            violations: result.violations,
          });
          writeFileSync(
            `${evidence}/layout-${role}.json`,
            JSON.stringify(checks, null, 2),
          );
          if (result.violations.length)
            failures.push({
              section,
              width,
              theme,
              violations: result.violations.map((v) => ({
                id: v.id,
                nodes: v.nodes.map((n) => n.target),
              })),
            });
        }
        if (
          role === "head" &&
          width === 390 &&
          ["home", "products", "sales", "finance"].includes(section)
        )
          await page.screenshot({ path: `${work}/${section}-dark-390.png` });
        if (
          role === "head" &&
          width === 768 &&
          ["home", "products", "sales", "finance"].includes(section)
        )
          await page.screenshot({ path: `${work}/${section}-light-768.png` });
      }
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: s.menu, exact: true }).click();
    await expect(
      page.getByRole("dialog", { name: t.menu, exact: true }),
    ).toBeVisible();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: s.sections.tasks, exact: true })
      .click();
    await expect(page).toHaveURL(/\/tasks$/);
    await page.getByRole("button", { name: s.assistant, exact: true }).click();
    await expect(page.getByText(t.adminOnly, { exact: true })).toBeVisible();
    await expect(page.locator(".assistant-panel")).toHaveCSS("width", "390px");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.close, exact: true })
      .click();
    expect(errors).toEqual([]);
    expect(failures).toEqual([]);
  });
}

test("notifications: SSE card, counter, receipts, cursor history, platform object and settings", async ({
  context,
  page,
}) => {
  test.skip(process.env.P2MOBILE_BEFORE === "true");
  await login(context);
  await page.addInitScript(() => {
    class Source extends EventTarget {
      onerror = null;
      close() {}
      constructor() {
        super();
        (window as unknown as { source: Source }).source = this;
        setTimeout(() => this.dispatchEvent(new Event("ready")), 5);
      }
    }
    Object.defineProperty(window, "EventSource", { value: Source });
  });
  let unread = 101;
  let seen: unknown[] = [];
  const notice = {
    id: "mobile-notice",
    kind: "task.overdue",
    category: "tasks",
    title: "Проверить карточку товара",
    description: "Срок задачи наступил",
    object_label: "Карточка",
    role: "head",
    role_label: "Руководитель",
    event_count: 3,
    unread: true,
    read_at: null,
    resolved_at: null,
    created_at: new Date().toISOString(),
    last_event_at: new Date().toISOString(),
    href: "/products/mobile-product",
    action_label: "Открыть",
    priority: "warning",
    status_label: "В работе",
    due_at: null,
  };
  await context.route("**/api/notifications/inbox/summary", (route) =>
    route.fulfill({ json: { unread_count: unread } }),
  );
  await context.route("**/api/notifications/inbox?*", (route) => {
    const url = new URL(route.request().url());
    const history = url.searchParams.get("state") === "all";
    const cursor = url.searchParams.has("cursor");
    return route.fulfill({
      json: {
        items: history
          ? [
              {
                ...notice,
                id: cursor ? "older" : "history",
                unread: false,
                resolved_at: new Date().toISOString(),
              },
            ]
          : unread
            ? [notice]
            : [],
        has_more: history && !cursor,
        next_cursor: history && !cursor ? "previous" : null,
        as_of: new Date().toISOString(),
      },
    });
  });
  await context.route("**/api/notifications/inbox/read", async (route) => {
    seen = route.request().postDataJSON().items;
    unread = 0;
    await route.fulfill({ json: { ok: true, unread_count: unread } });
  });
  await ready(page, "/home");
  await expect(
    page.getByRole("button", { name: "Уведомления: 99+", exact: true }),
  ).toBeVisible();
  notice.last_event_at = new Date().toISOString();
  await page.evaluate(() =>
    (window as unknown as { source: EventTarget }).source.dispatchEvent(
      new MessageEvent("notification", {
        data: JSON.stringify({
          id: "mobile-notice",
          kind: "task.overdue",
          event_count: 3,
        }),
      }),
    ),
  );
  await expect(page.locator(".notice-cards article")).toHaveCount(1);
  await page
    .getByRole("button", { name: "Уведомления: 99+", exact: true })
    .click();
  await expect(
    page.getByRole("dialog").getByText("Событий: 3", { exact: false }),
  ).toBeVisible();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.read, exact: true })
    .click();
  await expect(
    page.locator('.topbar button[aria-label="Уведомления: 0"]'),
  ).toBeVisible();
  expect(seen).toEqual([{ id: "mobile-notice", seen_event_count: 3 }]);
  await page.getByRole("tab", { name: t.history, exact: true }).click();
  await page.getByRole("button", { name: t.older, exact: true }).click();
  await expect(page.locator(".notice-item")).toHaveCount(2);
  await expect(
    page.getByRole("dialog").getByText(t.resolved, { exact: true }),
  ).toHaveCount(2);
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const theme of ["light", "dark"])
      for (const density of ["comfort", "compact", "spacious"]) {
        await page.evaluate(
          ({ theme, density }) => {
            document.documentElement.dataset.theme = theme;
            document.documentElement.dataset.density = density;
          },
          { theme, density },
        );
        await page.waitForTimeout(300);
        expect(
          (
            await new AxeBuilder({ page })
              .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
              .analyze()
          ).violations,
        ).toEqual([]);
      }
    await page.screenshot({ path: `${evidence}/notifications-${width}.png` });
  }
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.open, exact: true })
    .first()
    .click();
  await expect(page).toHaveURL(/\/products\/mobile-product$/);
  await page
    .getByRole("button", { name: "Уведомления: 0", exact: true })
    .click();
  await page.getByRole("button", { name: t.configure, exact: true }).click();
  await expect(page).toHaveURL(/\/settings\/notifications$/);
  await expect(
    page.locator('[data-p12-settings="notifications"]'),
  ).toBeVisible();
});

test("administrator assistant: pending answer, Markdown, context, rating, history and deletion on mock", async ({
  page,
  context,
}) => {
  test.skip(process.env.P2MOBILE_BEFORE === "true");
  await login(context);
  await context.route("**/api/v3/me", async (route) => {
    const response = await route.fetch();
    const me = await response.json();
    await route.fulfill({ json: { ...me, roles: ["admin"] } });
  });
  const reply = {
    id: "answer-1",
    role: "assistant",
    text: "## Результат\n**Готово**. [Товары](/products)\n<img src=x onerror=alert(1)>",
    rating: null,
  };
  let asked: Record<string, unknown> = {},
    polls = 0,
    rated = false,
    deleted = false;
  await context.route("**/api/assistant/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/status"))
      return route.fulfill({
        json: {
          available: true,
          problems: [],
          budget: { monthly_limit: "100", spent: "2", reserved: "0" },
        },
      });
    if (path.endsWith("/ask")) {
      asked = route.request().postDataJSON();
      return route.fulfill({
        status: 202,
        json: { call_id: "call-1", status: "pending" },
      });
    }
    if (path.includes("/answers/"))
      return route.fulfill({
        json:
          polls++ < 1
            ? { status: "pending" }
            : {
                status: "done",
                conversation_id: "conversation-1",
                message: reply,
              },
      });
    if (path.endsWith("/rating")) {
      rated = route.request().postDataJSON().rating === 1;
      return route.fulfill({ json: { ...reply, rating: rated ? 1 : null } });
    }
    if (route.request().method() === "DELETE") {
      deleted = true;
      return route.fulfill({ json: { deleted: true } });
    }
    if (path.endsWith("/conversations"))
      return route.fulfill({
        json: {
          items: deleted
            ? []
            : [{ id: "conversation-1", title: "Карточка товара" }],
        },
      });
    return route.fulfill({
      json: {
        messages: [
          { id: "question-1", role: "user", text: "Что проверить?" },
          { ...reply, rating: rated ? 1 : null },
        ],
      },
    });
  });
  await ready(page, "/products");
  await page.getByRole("button", { name: s.assistant, exact: true }).click();
  await expect(page.getByText("Видит: Товары", { exact: true })).toBeVisible();
  await page
    .getByRole("textbox", { name: t.question, exact: true })
    .fill("Что проверить?");
  await page
    .getByRole("textbox", { name: t.question, exact: true })
    .press("Shift+Enter");
  await expect(page.getByRole("textbox", { name: t.question })).toHaveValue(
    "Что проверить?\n",
  );
  await page
    .getByRole("textbox", { name: t.question, exact: true })
    .press("Enter");
  await expect(page.getByText(t.waiting, { exact: true })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Результат", exact: true }),
  ).toBeVisible();
  expect(asked).toMatchObject({
    page: "/products",
    background: true,
    question: "Что проверить?",
  });
  await expect(page.locator(".assistant-panel img")).toHaveCount(0);
  await page.getByRole("button", { name: t.good, exact: true }).click();
  await expect(
    page.getByRole("button", { name: t.good, exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const theme of ["light", "dark"]) {
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
      }, theme);
      await page.waitForTimeout(300);
      expect(
        (
          await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze()
        ).violations,
      ).toEqual([]);
    }
    await expect(
      page.getByRole("heading", { name: "Результат", exact: true }),
    ).toBeVisible();
    await page.screenshot({ path: `${evidence}/assistant-${width}.png` });
  }
  await page.getByRole("button", { name: t.delete, exact: true }).click();
  await page.getByRole("button", { name: t.confirm, exact: true }).click();
  await expect(page.getByText(t.welcome, { exact: true })).toBeVisible();
  expect(deleted).toBe(true);
  await page.getByRole("button", { name: t.close, exact: true }).click();
  await ready(page, "/editor");
  const products = await (
    await context.request.get(`${origin}/api/v3/products?limit=1`)
  ).json();
  if (products.items[0]?.id) {
    await ready(page, `/editor?sku=${products.items[0].id}`);
    await expect(page.locator("[data-fonts-ready=true]")).toBeVisible();
    await page.screenshot({ path: `${evidence}/editor-after-1440.png` });
  }
  writeFileSync(
    `${evidence}/assistant-mock.json`,
    JSON.stringify({ polls, rated, deleted, asked }, null, 2),
  );
});

test("mobile object screens and desktop P1 comparison", async ({
  page,
  context,
}) => {
  test.skip(process.env.P2MOBILE_BEFORE === "true");
  await login(context);
  const checks: unknown[] = [];
  const products = await (
    await context.request.get(`${origin}/api/v3/products?limit=1`)
  ).json();
  const tables = await (
    await context.request.get(`${origin}/api/v3/tables`)
  ).json();
  const reports = await (
    await context.request.get(`${origin}/api/v3/reports`)
  ).json();
  const objects = [
    ...(products.items?.[0]?.id
      ? [
          `/products/${products.items[0].id}`,
          `/editor?sku=${products.items[0].id}`,
        ]
      : []),
    ...(tables.items?.[0]?.id ? [`/tables/${tables.items[0].id}`] : []),
    ...(reports.items?.[0]?.id ? [`/reports/${reports.items[0].id}`] : []),
  ];
  for (const path of objects) {
    await ready(page, path);
    const dimensions = await overflow(page);
    checks.push({ path, dimensions });
    expect(
      dimensions.scroll,
      JSON.stringify({ path, ...dimensions }),
    ).toBeLessThanOrEqual(391);
    for (const theme of ["light", "dark"]) {
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
      }, theme);
      await page.waitForTimeout(300);
      const axe = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze();
      checks.push({ path, theme, violations: axe.violations });
      writeFileSync(
        `${evidence}/objects.json`,
        JSON.stringify(checks, null, 2),
      );
      expect(axe.violations).toEqual([]);
    }
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await ready(page, "/home");
  await page.screenshot({ path: `${evidence}/home-light-1440.png` });
  await page.goto("/lab/screens/day");
  await expect(page.locator(".skeleton")).toHaveCount(0);
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.density = "comfort";
  });
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${evidence}/p1-day-light-1440.png` });
});

test.describe("PWA production", () => {
  test.use({ serviceWorkers: "allow" });
  test("manifest, activated worker, device toggle and API-free cache", async ({
    page,
    context,
  }) => {
    test.skip(process.env.P2MOBILE_PREVIEW !== "true");
    await context.grantPermissions(["notifications"]);
    await login(context);
    const entered = Date.now();
    await ready(page, "/home");
    const entryMs = Date.now() - entered;
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
    });
    const manifest = await (
      await context.request.get(`${origin}/manifest.webmanifest`)
    ).json();
    expect(manifest.display).toBe("standalone");
    expect(
      manifest.icons.map((icon: { sizes: string }) => icon.sizes),
    ).toContain("192x192");
    await page.getByRole("button", { name: /^Уведомления:/ }).click();
    await page.getByRole("button", { name: t.browserOff, exact: true }).click();
    await expect(
      page.getByText(t.browserEnabled, { exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: t.browserOn, exact: true }).click();
    await expect(
      page.getByText(t.browserDisabled, { exact: true }),
    ).toBeVisible();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.close, exact: true })
      .click();
    await page.getByRole("button", { name: s.menu, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: s.sections.products, exact: true })
      .click();
    await expect(page.locator(".p4-products")).toBeVisible();
    await page.getByRole("button", { name: s.menu, exact: true }).click();
    const transitionMs = await page.evaluate(
      (home) =>
        new Promise<number>((resolve) => {
          const started = performance.now();
          const button = [
            ...document.querySelectorAll<HTMLButtonElement>(
              ".mobile-navigation nav button",
            ),
          ].find((button) => button.textContent?.trim() === home)!;
          const check = () => {
            if (
              location.pathname === "/home" &&
              document.querySelector("main .p3-day") &&
              !document.querySelector("main .skeleton")
            )
              requestAnimationFrame(() => resolve(performance.now() - started));
            else requestAnimationFrame(check);
          };
          button.click();
          check();
        }),
      s.sections.home,
    );
    const cached = await page.evaluate(async () => {
      const keys = await caches.keys(),
        urls: string[] = [];
      for (const key of keys)
        urls.push(
          ...(await (await caches.open(key)).keys()).map(
            (request) => new URL(request.url).pathname,
          ),
        );
      return urls;
    });
    expect(cached.length).toBeGreaterThan(10);
    expect(cached.some((url) => url.startsWith("/api/"))).toBe(false);
    writeFileSync(
      `${evidence}/pwa.json`,
      JSON.stringify(
        {
          manifest,
          cached,
          permission: await page.evaluate(() => Notification.permission),
          entryMs,
          transitionMs,
        },
        null,
        2,
      ),
    );
    expect(entryMs).toBeLessThan(2000);
    expect(transitionMs).toBeLessThan(200);
  });
});

test("notification preferences digest and assistant object context and unavailability", async ({
  page,
  context,
}) => {
  test.skip(process.env.P2MOBILE_BEFORE === "true");
  await login(context);
  await ready(page, "/settings/notifications");
  await expect(
    page.getByRole("heading", { name: t.digest, exact: true }),
  ).toBeVisible();
  await expect(page.locator(".notification-digest")).toBeVisible();
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const theme of ["light", "dark"]) {
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
      }, theme);
      await page.waitForTimeout(300);
      expect(
        (
          await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze()
        ).violations,
      ).toEqual([]);
    }
    if (width === 390)
      await page.screenshot({
        path: `${evidence}/settings-notifications-390.png`,
      });
  }
  await context.route("**/api/v3/me", async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      json: { ...(await response.json()), roles: ["admin"] },
    });
  });
  await context.route("**/api/assistant/status", (route) =>
    route.fulfill({
      json: {
        available: false,
        problems: ["Codex недоступен: повторите позже"],
        budget: { monthly_limit: "100", spent: "99", reserved: "1" },
      },
    }),
  );
  await context.route("**/api/assistant/conversations", (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  const products = await (
    await context.request.get(`${origin}/api/v3/products?limit=1`)
  ).json();
  expect(products.items.length).toBeGreaterThan(0);
  const product = products.items[0];
  await ready(page, `/products/${product.id}`);
  await page.getByRole("button", { name: s.assistant, exact: true }).click();
  await expect(
    page.getByText(`Видит: Товары → ${product.name}`, { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Codex недоступен: повторите позже", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: t.send, exact: true }),
  ).toBeDisabled();
});

test("role home album at 390", async ({ page, context }) => {
  test.skip(process.env.P2MOBILE_BEFORE === "true");
  for (const role of ["head", "manager", "designer"]) {
    await login(context, role);
    await ready(page, "/home");
    await page.screenshot({ path: `${work}/role-${role}-390.png` });
    await context.request.post(`${origin}/api/auth/logout`, {
      headers: { Origin: origin },
    });
  }
});

test("phone KPI columns remain two after lazy section styles load", async ({
  page,
  context,
}) => {
  test.skip(process.env.P2MOBILE_BEFORE === "true");
  await login(context);
  for (const section of ["home", "sales", "finance"]) {
    await ready(page, `/${section}`);
    const columns = await page
      .locator("main .kpi-grid")
      .evaluateAll((grids) =>
        grids.map(
          (grid) =>
            getComputedStyle(grid).gridTemplateColumns.split(" ").length,
        ),
      );
    expect(columns.length).toBeGreaterThan(0);
    expect(columns.every((count) => count === 2)).toBe(true);
    expect((await overflow(page)).scroll).toBeLessThanOrEqual(391);
    await page.screenshot({ path: `${evidence}/${section}-light-390.png` });
    await page.evaluate(() => {
      document.documentElement.dataset.theme = "dark";
    });
    await page.waitForTimeout(300);
    expect(
      (
        await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
    await page.screenshot({ path: `${work}/${section}-dark-390.png` });
  }
});
