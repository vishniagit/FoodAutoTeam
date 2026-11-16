/** Live stand is read-only: only authentication and GETs reach its API. */
import { test, expect, type BrowserContext } from "@playwright/test";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
const origin = "http://127.0.0.1:13190",
  evidence = resolve("../../docs/platform/reports/T1-evidence");
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const at = line.indexOf("=");
      return [
        line.slice(0, at),
        line.slice(at + 1).replace(/^["']|["']$/g, ""),
      ];
    }),
);
async function login(context: BrowserContext, role: string) {
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: "http://127.0.0.1:13111" },
      data: {
        login: "stand-" + role,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
}
test("three live roles: calendar matches November API, no stand mutations", async ({
  page,
  context,
}) => {
  const results: unknown[] = [];
  await context.route("**/*", (route) => {
    const request = route.request(),
      url = new URL(request.url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname))
      return route.abort();
    if (
      url.pathname.startsWith("/api/") &&
      !["GET", "HEAD"].includes(request.method())
    )
      return route.abort();
    return route.continue();
  });
  await context.route("**/api/v3/me/prefs", (route) =>
    route.fulfill({ json: route.request().postDataJSON() }),
  );
  for (const role of ["head", "manager", "designer"]) {
    await login(context, role);
    const api = await (
      await context.request.get(
        origin + "/api/v3/tasks/calendar?month=2026-11&limit=200",
      )
    ).json();
    await page.goto("/tasks?tab=calendar");
    if (api.total)
      await expect(page.locator(".t1-calendar-chip").first()).toBeVisible();
    else
      await expect(
        page.getByText("В этом представлении задач нет", { exact: true }),
      ).toBeVisible();
    const count = await page
      .locator(".p23-route:not([hidden]) .p31-pagination")
      .textContent();
    expect(count).toContain(`${api.items.length} / ${api.total}`);
    await page.screenshot({
      path: `${evidence}/calendar-${role}-1440-light.png`,
    });
    results.push({
      role,
      month: api.month,
      api_total: api.total,
      screen_count: count?.trim(),
      visible_chips: await page.locator(".t1-calendar-chip:visible").count(),
    });
  }
  writeFileSync(
    evidence + "/live-browser-calendar.json",
    JSON.stringify(results, null, 2),
  );
});
test("live before-after pairs at 1440, 1920, 390 in both themes", async ({
  page,
  context,
}) => {
  mkdirSync(evidence, { recursive: true });
  await login(context, "head");
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(
      new URL(route.request().url()).hostname,
    ) &&
    (route.request().method() === "GET" ||
      !route.request().url().includes("/api/"))
      ? route.continue()
      : route.abort(),
  );
  await context.route("**/api/v3/me/prefs", (route) =>
    route.fulfill({ json: route.request().postDataJSON() }),
  );
  for (const theme of ["light", "dark"]) {
    await context.route("**/api/v3/me", async (route) => {
      const response = await route.fetch(),
        me = await response.json();
      me.prefs = {
        ...me.prefs,
        theme,
        density: "comfort",
        help_progress: { "shell-v1": "skipped", "tasks-v1": "skipped" },
        open_tabs: [],
        tasks: {
          view: "list",
          scope: "team",
          status: "active",
          overdue: false,
          assignee_id: "",
          source: "",
        },
      };
      await route.fulfill({ response, json: me });
    });
    for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto("/tasks");
      await expect(page.locator(".t1-rule-group").first()).toBeVisible();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      await page.screenshot({
        path: `${evidence}/after-${width}-${theme}.png`,
      });
    }
    await context.unroute("**/api/v3/me");
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("tab", { name: "Календарь", exact: true }).click();
  await expect(page.locator(".t1-calendar-chip").first()).toBeVisible();
  const elapsed = await page.evaluate(async () => {
    const target = [
      ...document.querySelectorAll<HTMLButtonElement>('[role="tab"]'),
    ].find((node) => node.textContent === "Список")!;
    const start = performance.now();
    target.dispatchEvent(
      new MouseEvent("mousedown", { bubbles: true, button: 0 }),
    );
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
    return performance.now() - start;
  });
  await expect(page.locator(".p31-list")).toBeVisible();
  writeFileSync(
    evidence + "/cache-timing.json",
    JSON.stringify(
      { cached_calendar_to_list_ms: elapsed, budget_ms: 200 },
      null,
      2,
    ),
  );
  expect(elapsed).toBeLessThan(200);
});
