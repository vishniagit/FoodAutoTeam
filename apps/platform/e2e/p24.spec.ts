import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { guides } from "../src/help/content";
import { p24 as t } from "../src/i18n/p24";
import { p as productCopy } from "../src/sections/products/copy";
const base = process.env.P24_BASE_URL ?? "http://127.0.0.1:13134",
  evidence = resolve(
    process.env.P24_EVIDENCE_DIR ?? "../../docs/platform/reports/P24-evidence",
  );
const fixture = process.env.P24_FIXTURE === "true";
mkdirSync(evidence, { recursive: true });
async function login(context: BrowserContext, role = "head") {
  await expect
    .poll(async () => {
      try {
        const response = await context.request.get(`${base}/api/v3/me`);
        return [200, 401].includes(response.status());
      } catch {
        return false;
      }
    })
    .toBe(true);
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v3/events")
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: "",
      });
    return ["127.0.0.1", "localhost"].includes(url.hostname) ||
      ["blob:", "data:"].includes(url.protocol)
      ? route.continue()
      : route.abort();
  });
  const secrets = fixture
    ? {}
    : Object.fromEntries(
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
  expect(
    (
      await context.request.post(`${base}/api/auth/local/login`, {
        headers: { Origin: base },
        data: {
          login: `stand-${role}`,
          password: fixture
            ? "fixture-only"
            : secrets[`STAND_${role.toUpperCase()}_PASSWORD`],
        },
      })
    ).status(),
  ).toBe(200);
  if (fixture) {
    const me = await (await context.request.get(`${base}/api/v3/me`)).json();
    expect(
      (
        await context.request.put(`${base}/api/v3/me/prefs`, {
          headers: { Origin: base },
          data: {
            ...me.prefs,
            help_progress: Object.fromEntries(
              ["shell", ...guides.map((g) => g.id)].map((id) => [
                id + "-v1",
                "skipped",
              ]),
            ),
          },
        })
      ).status(),
    ).toBe(200);
  }
}
async function audit(page: Page, selector: string, name: string) {
  const results: Record<string, unknown> = {};
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) =>
          Object.assign(document.documentElement.dataset, { theme, density }),
        { theme, density },
      );
      // Measure settled token colors, after the theme transition has finished.
      await page.evaluate(async () => {
        await new Promise<void>((resolve) =>
          requestAnimationFrame(() => resolve()),
        );
        await Promise.all(
          document
            .getAnimations()
            .filter((animation) =>
              Number.isFinite(
                animation.effect?.getComputedTiming().endTime ?? 0,
              ),
            )
            .map((animation) => animation.finished.catch(() => undefined)),
        );
      });
      results[`${theme}-${density}`] = (
        await new AxeBuilder({ page }).include(selector).analyze()
      ).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      }));
    }
  writeFileSync(
    `${evidence}/axe-${name}.json`,
    JSON.stringify(results, null, 2),
  );
  expect(Object.values(results).flat()).toEqual([]);
}
test("stand: three roles, actual read permissions, menus, keyboard and accessible tasks", async ({
  browser,
}) => {
  test.skip(fixture);
  const results: Record<string, unknown> = {};
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext({ reducedMotion: "reduce" });
    await login(context, role);
    const page = await context.newPage();
    await page.goto("/tasks");
    await expect(page.locator("[data-p24-tasks]")).toBeVisible();
    const tasks = await context.request.get(`${base}/api/v3/tasks?limit=1`);
    expect(tasks.status()).toBe(200);
    const body = await tasks.json();
    results[role] = {
      total: body.total,
      can_update: body.items[0]?.can_update,
    };
    const row = page.locator("[data-interaction-row]").first();
    if (await row.count()) {
      await row.click({ button: "right" });
      await expect(
        page.getByRole("menuitem", { name: t.open, exact: true }),
      ).toBeVisible();
      await page.keyboard.press("Escape");
    }
    await audit(page, "[data-p24-tasks]", `stand-tasks-${role}`);
    if (role === "head")
      for (const width of [1440, 1920, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.evaluate(() =>
          Object.assign(document.documentElement.dataset, {
            theme: "light",
            density: "comfort",
          }),
        );
        await expect
          .poll(() =>
            page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
          )
          .toBe(true);
        await page.screenshot({
          path: `${evidence}/stand-tasks-${width}.png`,
          fullPage: true,
        });
      }
    await context.close();
  }
  writeFileSync(
    `${evidence}/stand-roles.json`,
    JSON.stringify(results, null, 2),
  );
});
test("fixture: context menus on five object types and keyboard-only tasks/products", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  const scenes = [
    ["/tasks", "[data-p24-tasks] [data-interaction-row]"],
    ["/products", ".p4-grid [data-interaction-row]"],
    ["/new-products", ".np-board [data-interaction-row]"],
    [
      "/supply?tab=suppliers",
      '[data-p20-tab="suppliers"] [data-interaction-row]',
    ],
    ["/supply?tab=orders", '[data-p20-tab="orders"] [data-interaction-row]'],
  ];
  for (const [path, selector] of scenes) {
    await page.goto(path);
    const row = page.locator(selector).first();
    await expect(row).toBeVisible();
    await row.click({ button: "right" });
    await expect(
      page.getByRole("menuitem", { name: t.open, exact: true }),
    ).toBeVisible();
    await audit(
      page,
      '[role="menu"]',
      `menu-${path.split("?")[0].slice(1)}${path.includes("?") ? path.split("=")[1] : ""}`,
    );
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toBeHidden();
    await row.focus();
    await expect(row).toBeFocused();
    await page.keyboard.press("Shift+F10");
    await expect(page.getByRole("menu")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toBeHidden();
  }
  for (const [path, selector] of scenes.slice(0, 2)) {
    await page.goto(path);
    const row = page.locator(selector).first();
    await row.focus();
    await page.keyboard.press("?");
    await expect(page.getByRole("dialog", { name: t.shortcuts })).toBeVisible();
    await page.keyboard.press("Escape");
    await row.focus();
    await page.keyboard.press("/");
    await expect(
      page.locator("input").filter({ visible: true }).first(),
    ).toBeFocused();
    await row.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(
      path === "/tasks" ? /\/tasks\/p24-task-/ : /\/products\/p24-sku/,
    );
  }
});
test("fixture: inline edit conflicts refresh the object and Escape cancels", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  await page.goto("/tasks");
  const task = (
    await (await context.request.get(`${base}/api/v3/tasks?limit=1`)).json()
  ).items[0];
  const row = page.locator(`[data-task-id="${task.id}"]`);
  await expect(row).toBeVisible();
  await row.locator('[data-action="status"]').dblclick();
  await row.getByRole("combobox").selectOption("in_progress");
  await page.keyboard.press("Escape");
  expect(
    (
      await (
        await context.request.get(`${base}/api/v3/tasks/${task.id}`)
      ).json()
    ).version,
  ).toBe(task.version);
  await row.locator('[data-action="status"]').dblclick();
  await row.getByRole("combobox").selectOption("in_progress");
  expect(
    (
      await context.request.post(`${base}/api/v3/tasks/${task.id}/comments`, {
        data: { version: task.version, text: "Параллельный комментарий P24" },
      })
    ).status(),
  ).toBe(201);
  await row.getByRole("button", { name: t.save, exact: true }).click();
  await expect(row.getByRole("alert")).toHaveText(t.conflict);
  expect(
    (
      await (
        await context.request.get(`${base}/api/v3/tasks/${task.id}`)
      ).json()
    ).status,
  ).toBe("open");
  await page.screenshot({ path: `${evidence}/inline-conflict.png` });
});
test("fixture: select twenty filtered tasks, assign with progress, undo all twenty", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  await page.goto("/tasks");
  await page.getByRole("button", { name: /^Выделить все по фильтру/ }).click();
  const bulk = page.getByRole("complementary", { name: t.selection });
  await expect(bulk).toContainText(t.selected(20));
  await audit(page, ".p24-bulk", "bulk");
  await bulk.getByRole("button", { name: t.assign, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: t.assign, exact: true });
  await dialog.getByRole("combobox").click();
  await page.getByRole("option", { name: "Менеджер P24", exact: true }).click();
  await dialog.getByRole("button", { name: t.confirm, exact: true }).click();
  await expect(dialog.getByRole("status")).toContainText(t.result(20, 0));
  const assigned = (
    await (await context.request.get(`${base}/api/v3/tasks?limit=200`)).json()
  ).items;
  expect(
    assigned.filter(
      (r: { assignee_id: string }) => r.assignee_id === "p24-manager",
    ),
  ).toHaveLength(20);
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.getByRole("button", { name: t.undo, exact: true }).click();
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(`${base}/api/v3/tasks?limit=200`)
          ).json()
        ).items.filter((r: { assignee_id: string }) => r.assignee_id !== null)
          .length,
    )
    .toBe(0);
});
test("fixture: drag task onto matching employee and undo reassignment", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  await page.goto("/team");
  await page.getByRole("tab", { name: "Нагрузка и сроки" }).click();
  const source = page.locator("[data-p24-drag-task]").first(),
    target = page.locator(".p24-drop").filter({
      has: page.getByRole("button", { name: "Менеджер P24", exact: true }),
    });
  await expect(source).toBeVisible();
  const id = await source.getAttribute("data-p24-drag-task");
  await source.dragTo(target, {
    sourcePosition: { x: 8, y: 8 },
    targetPosition: { x: 8, y: 8 },
  });
  await expect
    .poll(
      async () =>
        (await (await context.request.get(`${base}/api/v3/tasks/${id}`)).json())
          .assignee_id,
    )
    .toBe("p24-manager");
  await page.getByRole("button", { name: t.undo, exact: true }).click();
  await expect
    .poll(
      async () =>
        (await (await context.request.get(`${base}/api/v3/tasks/${id}`)).json())
          .assignee_id,
    )
    .toBe(null);
  await page.screenshot({ path: `${evidence}/workload-drag.png` });
});
test("fixture: manual checklist order persists, undo restores it, card accepts a file", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  const id = "p24-task-00",
    before = await (
      await context.request.get(`${base}/api/v3/tasks/${id}`)
    ).json();
  const checklist = [
    { key: "", label: "Проверить состав", done: false },
    { key: "", label: "Проверить фото", done: false },
  ];
  expect(
    (
      await context.request.patch(`${base}/api/v3/tasks/${id}`, {
        data: { version: before.version, checklist },
      })
    ).status(),
  ).toBe(200);
  await page.goto(`/tasks/${id}`);
  await page.getByRole("button", { name: `${t.down}: 1`, exact: true }).click();
  await expect
    .poll(
      async () =>
        (await (await context.request.get(`${base}/api/v3/tasks/${id}`)).json())
          .checklist[0].label,
    )
    .toBe("Проверить фото");
  await page.getByRole("button", { name: t.undo, exact: true }).click();
  await expect
    .poll(
      async () =>
        (await (await context.request.get(`${base}/api/v3/tasks/${id}`)).json())
          .checklist[0].label,
    )
    .toBe("Проверить состав");
  const transfer = await page.evaluateHandle(() => {
    const value = new DataTransfer();
    value.items.add(
      new File(["Задание P24"], "Задание-P24.txt", { type: "text/plain" }),
    );
    return value;
  });
  await page
    .locator(".p3-task-detail")
    .dispatchEvent("drop", { dataTransfer: transfer });
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(`${base}/api/v3/files/task/${id}`)
          ).json()
        ).attachments.length,
    )
    .toBe(1);
  const files = await (
    await context.request.get(`${base}/api/v3/files/task/${id}`)
  ).json();
  expect(files.attachments[0].file_name).toBe("Задание-P24.txt");
  await page.screenshot({ path: `${evidence}/checklist-file.png` });
});
test("fixture: product can be dragged onto the editor in navigation", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  await page.goto("/products");
  const source = page.locator(".p4-grid [data-interaction-row]").first();
  await expect(source).toBeVisible();
  await source.dragTo(
    page.getByRole("link", { name: "Редактор", exact: true }),
  );
  await expect(page).toHaveURL(/\/editor\?sku=p24-sku/);
});
test("fixture: interaction screen, accessibility and prototype comparison", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  await page.goto("/tasks");
  await expect(page.locator("[data-p24-tasks]")).toBeVisible();
  await audit(page, "[data-p24-tasks]", "fixture-tasks");
  for (const width of [1440, 1920, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(() =>
      Object.assign(document.documentElement.dataset, {
        theme: "light",
        density: "comfort",
      }),
    );
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      )
      .toBe(true);
    await page.screenshot({
      path: `${evidence}/fixture-tasks-${width}.png`,
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/lab/screens/tasks?theme=light&density=comfort");
  await page.screenshot({
    path: `${evidence}/prototype-tasks-1440.png`,
    fullPage: true,
  });
  await page.goto("/products");
  await expect(page.locator(".p4-grid [data-interaction-row]")).toBeVisible();
  await page.screenshot({
    path: `${evidence}/fixture-products-1440.png`,
    fullPage: true,
  });
  await page.goto("/lab/screens/products?theme=light&density=comfort");
  await page.screenshot({
    path: `${evidence}/prototype-products-1440.png`,
    fullPage: true,
  });
});
test("fixture: three roles preserve visibility and assignment permissions", async ({
  browser,
}) => {
  test.skip(!fixture);
  const results: Record<string, unknown> = {};
  let managerTasks = 0;
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext();
    await login(context, role);
    const page = await context.newPage();
    await page.goto("/tasks");
    await expect(page.locator("[data-p24-tasks]")).toBeVisible();
    const data = await (
      await context.request.get(`${base}/api/v3/tasks?limit=1`)
    ).json();
    const me = await (await context.request.get(`${base}/api/v3/me`)).json();
    if (role === "head") {
      managerTasks = data.total;
      expect(managerTasks).toBeGreaterThanOrEqual(20);
    }
    expect(data.total).toBe(role === "designer" ? 0 : managerTasks);
    results[role] = {
      total: data.total,
      team_write: me.permissions.includes("team.write"),
    };
    if (role !== "head") {
      const denied = await context.request.post(
        `${base}/api/v3/interaction/tasks/p24-task-00`,
        {
          data: {
            version: data.items[0]?.version ?? 1,
            assignee_id: "p24-colleague",
          },
        },
      );
      expect([403, 404]).toContain(denied.status());
      expect(me.permissions.includes("team.write")).toBe(false);
    }
    await audit(page, "[data-p24-tasks]", `fixture-role-${role}`);
    await context.close();
  }
  writeFileSync(
    `${evidence}/fixture-roles.json`,
    JSON.stringify(results, null, 2),
  );
});
test("fixture: product card accepts a file and its menu creates a linked task", async ({
  page,
  context,
}) => {
  test.skip(!fixture);
  await login(context);
  await page.goto("/products/p24-sku");
  const before = await (
    await context.request.get(`${base}/api/v3/files/product/p24-sku`)
  ).json();
  const transfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(
      new File(["Описание товара"], "Товар-P24.txt", { type: "text/plain" }),
    );
    return data;
  });
  await page
    .locator(".p4-detail")
    .dispatchEvent("drop", { dataTransfer: transfer });
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(`${base}/api/v3/files/product/p24-sku`)
          ).json()
        ).attachments.length,
    )
    .toBe(before.attachments.length + 1);
  await page.goto("/products");
  await page
    .locator(".p4-grid [data-interaction-row]")
    .click({ button: "right" });
  await page.getByRole("menuitem", { name: t.task, exact: true }).click();
  const dialog = page.getByRole("dialog", {
    name: productCopy.task,
    exact: true,
  });
  await dialog
    .getByRole("textbox", { name: productCopy.taskTitle, exact: true })
    .fill("Задача по товару P24");
  await dialog.getByLabel(productCopy.due, { exact: true }).fill("10.12.2026");
  await dialog
    .getByRole("button", { name: productCopy.task, exact: true })
    .click();
  await expect(dialog).toBeHidden();
  const tasks = await (
    await context.request.get(
      `${base}/api/v3/tasks?q=${encodeURIComponent("Задача по товару P24")}`,
    )
  ).json();
  expect(tasks.total).toBe(1);
  expect(tasks.items[0].product.id).toBe("p24-sku");
  await page.goto("/supply?tab=suppliers");
  await page
    .locator('[data-p20-tab="suppliers"] [data-interaction-row]')
    .click({ button: "right" });
  await page.getByRole("menuitem", { name: t.task, exact: true }).click();
  const supplierTask = page.getByRole("dialog", { name: t.task, exact: true });
  await supplierTask
    .getByRole("textbox", { name: t.task, exact: true })
    .fill("Задача поставщику P24");
  await supplierTask.getByLabel(t.due, { exact: true }).fill("2026-12-10");
  await supplierTask
    .getByRole("button", { name: t.confirm, exact: true })
    .click();
  await expect(supplierTask).toBeHidden();
  const created = await (
    await context.request.get(
      `${base}/api/v3/tasks?q=${encodeURIComponent("Задача поставщику P24")}`,
    )
  ).json();
  const task = await (
    await context.request.get(`${base}/api/v3/tasks/${created.items[0].id}`)
  ).json();
  expect(
    task.comments.some((row: { text: string }) =>
      row.text.endsWith("/supply?tab=suppliers&selected=p24-supplier"),
    ),
  ).toBe(true);
});
