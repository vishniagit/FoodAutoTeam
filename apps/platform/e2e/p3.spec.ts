import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { shell as s } from "../src/i18n/shell";
import { p3 as t } from "../src/i18n/p3";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = process.env.PLATFORM_BROWSER_ORIGIN ?? "http://127.0.0.1:13114";
const evidence =
  process.env.PLATFORM_EVIDENCE_DIR ?? "/tmp/codex-P3-work/evidence";
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const i = line.indexOf("=");
      return [line.slice(0, i), line.slice(i + 1)];
    }),
);
async function login(page: Page, role = "head") {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  await page.locator('input[name="password"]').evaluate((element, password) => {
    (element as HTMLInputElement).value = password;
  }, accounts[`STAND_${role.toUpperCase()}_PASSWORD`]);
  const started = Date.now();
  await page.getByRole("button", { name: s.login, exact: true }).click();
  await expect(page.locator(".p3-day .day-hero")).toBeVisible();
  await expect(page.locator("main .skeleton")).toHaveCount(0);
  const ready = Date.now() - started;
  writeFileSync(
    `${evidence}/login-${role}.json`,
    JSON.stringify({ role, ready_ms: ready }, null, 2),
  );
  expect(ready).toBeLessThan(2000);
  return (await (await page.request.get(`${origin}/api/v3/me`)).json())
    .prefs as Prefs;
}
async function prefs(context: BrowserContext, value: Prefs) {
  const response = await context.request.put(`${origin}/api/v3/me/prefs`, {
    headers: { Origin: origin },
    data: value,
  });
  expect(response.status()).toBe(200);
}
async function setTaskFilters(
  page: Page,
  original: Prefs,
  view = "list",
  source = "",
) {
  await prefs(page.context(), {
    ...original,
    tasks: {
      view,
      scope: "team",
      source,
      overdue: false,
      assignee_id: "",
      status: "active",
    },
  } as Prefs);
  await page.reload();
  await page.getByRole("link", { name: s.sections.tasks, exact: true }).click();
}
async function create(page: Page, title: string, role = "head", sku?: string) {
  const response = await page.request.post(`${origin}/api/v3/tasks`, {
    headers: { Origin: origin },
    data: {
      title,
      role,
      priority: "normal",
      due_on: new Date().toISOString().slice(0, 10),
      sku_id: sku,
    },
  });
  expect(response.status()).toBe(201);
  return (await response.json()) as components["schemas"]["TaskDetail"];
}
async function closeTask(page: Page, id: string) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const row = await (
      await page.request.get(`${origin}/api/v3/tasks/${id}`)
    ).json();
    if (!row.allowed_transitions?.includes("cancelled")) return;
    const response = await page.request.patch(`${origin}/api/v3/tasks/${id}`, {
      headers: { Origin: origin },
      data: { version: row.version, status: "cancelled" },
    });
    if (response.status() === 409) continue;
    expect(response.status()).toBe(200);
    return;
  }
  throw new Error("P3 cleanup could not obtain a current task version");
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "manager", "designer"])
  test(`${role}: live day, task views, persisted filters and object inspector`, async ({
    page,
    context,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const original = await login(page, role);
    try {
      const data = await (
        await page.request.get(`${origin}/api/v3/myday`)
      ).json();
      expect(await page.locator(".p3-day").innerText()).not.toContain("0.62.0");
      if (!data.visible_blocks.includes("finance"))
        await expect(page.getByText(t.profit, { exact: true })).toHaveCount(0);
      if (role === "designer")
        await expect(
          page.getByText(t.content, { exact: true }).first(),
        ).toBeVisible();
      await page.screenshot({
        path: `${evidence}/${role}-day-1440.png`,
        fullPage: true,
      });
      await setTaskFilters(page, original);
      await expect(page.locator(".p3-tasks")).toBeVisible();
      const tasks = await (
        await page.request.get(`${origin}/api/v3/tasks?limit=1`)
      ).json();
      if (tasks.items.length) {
        await page
          .getByRole("button", {
            name: `${t.inspect}: ${tasks.items[0].title}`,
            exact: true,
          })
          .first()
          .click();
        await expect(page.getByRole("dialog")).toContainText(t.description);
        await expect(page.getByRole("dialog")).toContainText(t.checklist);
        await page
          .getByRole("dialog")
          .getByRole("button", { name: s.open, exact: true })
          .click();
        await expect(page).toHaveURL(new RegExp(`/tasks/${tasks.items[0].id}`));
        await expect(page.locator("main .p3-task-detail")).toContainText(
          t.history,
        );
        await page
          .getByRole("link", { name: s.sections.tasks, exact: true })
          .click();
      }
      await page.getByRole("button", { name: t.overdue, exact: true }).click();
      await page.getByRole("tab", { name: t.kanban, exact: true }).click();
      await expect(page.locator(".p3-board")).toBeVisible();
      await expect
        .poll(
          async () =>
            (await (await page.request.get(`${origin}/api/v3/me`)).json()).prefs
              .tasks.view,
        )
        .toBe("kanban");
      await page.reload();
      await expect(
        page.getByRole("tab", { name: t.kanban, exact: true }),
      ).toHaveAttribute("aria-selected", "true");
      await page.getByRole("tab", { name: t.calendar, exact: true }).click();
      await expect(page.locator(".p3-calendar-day")).toHaveCount(30);
      await page.getByRole("button", { name: t.next, exact: true }).click();
      await expect(page.locator(".p3-calendar-day")).toHaveCount(31);
      if (role === "head")
        await page.screenshot({
          path: `${evidence}/tasks-calendar-1440.png`,
          fullPage: true,
        });
      expect(errors).toEqual([]);
    } finally {
      await prefs(context, original);
    }
  });
test("task creation from section and Ctrl+K, checklist, comments, drag and rejected move", async ({
  page,
  context,
}) => {
  const original = await login(page);
  let id = "";
  let linked = "";
  let commandId = "";
  try {
    await setTaskFilters(page, original, "list", "manual");
    await page.getByRole("button", { name: t.newTask, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByLabel(s.taskTitle)
      .fill("P3 проверка задачи из раздела");
    await page
      .getByRole("dialog")
      .getByLabel(s.due, { exact: true })
      .fill(
        new Date().toISOString().slice(0, 10).split("-").reverse().join("."),
      );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: s.create, exact: true })
      .click();
    await expect(page).toHaveURL(/\/tasks\/[^/]+$/);
    id = page.url().split("/").at(-1)!;
    await page
      .getByLabel(t.newStep, { exact: true })
      .fill("Проверить карточку");
    await page.getByRole("button", { name: t.addStep, exact: true }).click();
    await page
      .getByRole("checkbox", { name: "Проверить карточку", exact: true })
      .check();
    await page
      .getByLabel(t.comment, { exact: true })
      .fill("P3: комментарий через живой API");
    await page.getByRole("button", { name: t.send, exact: true }).click();
    await expect(
      page.getByRole("list", { name: t.comments, exact: true }),
    ).toContainText("P3: комментарий через живой API");
    await page.screenshot({
      path: `${evidence}/task-details-1440.png`,
      fullPage: true,
    });
    await page
      .getByRole("link", { name: s.sections.tasks, exact: true })
      .click();
    await page.getByRole("tab", { name: t.kanban, exact: true }).click();
    const card = page
      .locator(".kanban-item")
      .filter({ hasText: "P3 проверка задачи из раздела" });
    await card.dragTo(
      page.locator('.kanban-column[data-status="in_progress"]'),
    );
    await expect(
      page.locator('.kanban-column[data-status="in_progress"]'),
    ).toContainText("P3 проверка задачи из раздела");
    await expect
      .poll(
        async () =>
          (
            await (
              await page.request.get(`${origin}/api/v3/tasks/${id}`)
            ).json()
          ).status,
      )
      .toBe("in_progress");
    const row = await (
      await page.request.get(`${origin}/api/v3/tasks/${id}`)
    ).json();
    await page.screenshot({
      path: `${evidence}/tasks-kanban-1440.png`,
      fullPage: true,
    });
    // Conflict is a real HTTP rejection; no source API calls are intercepted.
    const conflict = await page.request.patch(`${origin}/api/v3/tasks/${id}`, {
      headers: { Origin: origin },
      data: { version: row.version - 1, status: "waiting" },
    });
    expect(conflict.status()).toBe(409);
    const product = (
      await (await page.request.get(`${origin}/api/v3/products?limit=1`)).json()
    ).items[0];
    const item = await create(
      page,
      "P3 задача со связанным товаром",
      "head",
      product.id,
    );
    linked = item.id;
    await page.goto(`/tasks/${linked}`);
    await page
      .locator("main .p3-task-detail")
      .getByRole("button", {
        name: `${product.code} · ${product.name}`,
        exact: true,
      })
      .click();
    await expect(page).toHaveURL(new RegExp(`/products/${product.id}`));
    await page.keyboard.press("Control+k");
    await page.locator("[cmdk-item]").filter({ hasText: s.createTask }).click();
    await expect(
      page.getByRole("dialog").getByLabel(s.taskTitle),
    ).toBeVisible();
    await page
      .getByRole("dialog")
      .getByLabel(s.taskTitle)
      .fill("P3 задача из Ctrl+K");
    await page
      .getByRole("dialog")
      .getByLabel(s.due, { exact: true })
      .fill(
        new Date().toISOString().slice(0, 10).split("-").reverse().join("."),
      );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: s.create, exact: true })
      .click();
    await expect(page).toHaveURL(/\/tasks\/[^/]+$/);
    commandId = page.url().split("/").at(-1)!;
  } finally {
    if (id) await closeTask(page, id);
    if (linked) await closeTask(page, linked);
    if (commandId) await closeTask(page, commandId);
    await prefs(context, original);
  }
});
test("task SSE updates another user in under five seconds", async ({
  browser,
  page,
  context,
}) => {
  const original = await login(page);
  const task = await create(
    page,
    "P3 межпользовательское SSE",
    "marketplace_manager",
  );
  const other = await browser.newContext({
    baseURL: origin,
    serviceWorkers: "block",
  });
  const viewer = await other.newPage();
  let managerPrefs: Prefs | undefined;
  try {
    managerPrefs = await login(viewer, "manager");
    await setTaskFilters(viewer, managerPrefs, "kanban", "manual");
    await expect(
      viewer.locator('.kanban-column[data-status="open"]'),
    ).toContainText(task.title);
    const start = Date.now();
    expect(
      (
        await page.request.patch(`${origin}/api/v3/tasks/${task.id}`, {
          headers: { Origin: origin },
          data: { version: task.version, status: "in_progress" },
        })
      ).status(),
    ).toBe(200);
    await expect(
      viewer.locator('.kanban-column[data-status="in_progress"]'),
    ).toContainText(task.title, { timeout: 5000 });
    writeFileSync(
      `${evidence}/sse.json`,
      JSON.stringify({ elapsed_ms: Date.now() - start }, null, 2),
    );
  } finally {
    await closeTask(page, task.id);
    if (managerPrefs) await prefs(other, managerPrefs);
    await other.close();
    await prefs(context, original);
  }
});
test("axe light/dark × three densities, screenshots and cached navigation", async ({
  page,
  context,
}) => {
  const original = await login(page);
  const measurements: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context, {
          ...original,
          theme,
          density,
          tasks: {
            view: "list",
            scope: "team",
            source: "",
            assignee_id: "",
            overdue: false,
            status: "active",
          },
        });
        await page.goto("/home");
        await expect(page.locator(".p3-day .day-hero")).toBeVisible();
        await expect(page.locator("main .skeleton")).toHaveCount(0);
        for (const screen of ["home", "tasks"]) {
          if (screen === "tasks") {
            await page
              .getByRole("link", { name: s.sections.tasks, exact: true })
              .click();
            await expect(page.locator(".p3-tasks")).toBeVisible();
          }
          const scan = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          expect(
            scan.violations.map((v) => ({
              id: v.id,
              nodes: v.nodes.map((n) => n.target),
            })),
          ).toEqual([]);
          measurements.push({
            theme,
            density,
            screen,
            violations: scan.violations.length,
          });
        }
      }
    for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      for (const screen of ["home", "tasks"]) {
        await page.goto(`/${screen}`);
        await expect(
          page.locator(screen === "home" ? ".p3-day .day-hero" : ".p3-tasks"),
        ).toBeVisible();
        await expect(page.locator("main .skeleton")).toHaveCount(0);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
        ).toBe(true);
        await page.screenshot({
          path: `${evidence}/${screen}-dark-${width}.png`,
          fullPage: true,
        });
      }
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("/home");
    await expect(page.locator(".p3-day .day-hero")).toBeVisible();
    await page
      .getByRole("link", { name: s.sections.tasks, exact: true })
      .click();
    await expect(page.locator(".p3-tasks")).toBeVisible();
    const ms = await page.evaluate(async () => {
      const start = performance.now();
      (document.querySelector('a[href="/home"]') as HTMLElement).click();
      while (!document.querySelector(".p3-day .day-hero"))
        await new Promise(requestAnimationFrame);
      return performance.now() - start;
    });
    expect(ms).toBeLessThan(200);
    measurements.push({ cached_navigation_ms: ms });
  } finally {
    writeFileSync(
      `${evidence}/accessibility-performance.json`,
      JSON.stringify(measurements, null, 2),
    );
    await prefs(context, original);
  }
});
test("action preview and confirmation reach dry_run_ok without external requests", async ({
  page,
  context,
}) => {
  const original = await login(page);
  let id = "";
  try {
    const response = await page.request.post(`${origin}/api/v3/actions`, {
      headers: { Origin: origin },
      data: {
        provider: "wb",
        kind: "price",
        subject: "P3: тест сухого прогона",
        payload: {
          external_sku: "123",
          price: "100",
          discount: 10,
          before: { external_sku: "123", price: "110", discount: 10 },
        },
      },
    });
    expect(response.status()).toBe(201);
    id = (await response.json()).items[0].id;
    await page.reload();
    await page
      .getByRole("listitem")
      .filter({ hasText: "P3: тест сухого прогона" })
      .getByRole("button", { name: t.openAction })
      .click();
    await expect(page.getByRole("dialog")).toContainText(t.before);
    await expect(page.getByRole("dialog")).toContainText(t.after);
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.confirm, exact: true })
      .click();
    await expect(page.getByRole("dialog")).toContainText(t.confirmed);
    execFileSync(
      new URL("../../../.venv/bin/python", import.meta.url).pathname,
      ["e2e/p3-stand.py", "--dry-run", id],
      {
        env: {
          ...process.env,
          TMPDIR: process.env.TMPDIR ?? "/tmp/codex-P3-work",
          PYTHONDONTWRITEBYTECODE: "1",
        },
        stdio: "pipe",
      },
    );
    await expect(page.getByRole("dialog")).toContainText(t.dryRun);
    const action = await (
      await page.request.get(`${origin}/api/v3/actions/${id}`)
    ).json();
    expect(action.response.external_requests).toBe(0);
    writeFileSync(
      `${evidence}/action-result.json`,
      JSON.stringify(
        {
          status: action.status,
          external_requests: action.response.external_requests,
        },
        null,
        2,
      ),
    );
    await page.screenshot({
      path: `${evidence}/action-dry-run.png`,
      fullPage: true,
    });
  } finally {
    if (id) {
      const action = await (
        await page.request.get(`${origin}/api/v3/actions/${id}`)
      ).json();
      if (["draft", "confirmed"].includes(action.status))
        await page.request.post(`${origin}/api/v3/actions/${id}/cancel`, {
          headers: { Origin: origin },
          data: { version: action.version },
        });
    }
    await prefs(context, original);
  }
});
