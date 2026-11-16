import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { compactCopy as c } from "../src/sections/tasks/copy";
import { p3 } from "../src/i18n/p3";
import { p23 } from "../src/i18n/p23";
import { p24 } from "../src/i18n/p24";
import { tt } from "../src/sections/tasks/tools-copy";
import { todayMoscow, addDays } from "../src/sections/tasks/quick-parser";
const base = "http://127.0.0.1:13168",
  work = "/tmp/codex-P31-work";
const evidence = resolve("../../docs/platform/reports/P31-evidence");
const fixture = () => JSON.parse(readFileSync(work + "/fixture.json", "utf8"));
async function login(
  context: BrowserContext,
  role: string,
  style = { theme: "light", density: "comfort" },
) {
  const account = fixture().accounts[role];
  expect(
    (
      await context.request.post(base + "/api/auth/local/login", {
        headers: { Origin: base },
        data: account,
      })
    ).status(),
  ).toBe(200);
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
  await context.route("**/api/v3/me", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const me = await response.json();
    me.prefs = {
      ...me.prefs,
      ...style,
      open_tabs: [],
      tasks: {
        ...me.prefs.tasks,
        view: "list",
        scope: "team",
        status: "active",
        assignee_id: "",
        source: "",
        overdue: false,
      },
      help_progress: { "shell-v1": "done", "tasks-v1": "done" },
    };
    await route.fulfill({ response, json: me });
  });
}
async function choose(page: Page, label: string, option: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}
async function read(context: BrowserContext, id: string) {
  const response = await context.request.get(base + "/api/v3/tasks/" + id);
  expect(response.status()).toBe(200);
  return response.json();
}
async function quick(page: Page, text: string) {
  await page.getByRole("combobox", { name: c.quick, exact: true }).fill(text);
}
for (const [role, name] of [
  ["head", "Роман"],
  ["manager", "Иван"],
  ["designer", "Анна"],
])
  test(`${role}: quick entry, atomic completion, sheet, keyboard and permissions`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    await page.goto("/tasks");
    await expect(page.locator(".p31-task").first()).toBeVisible();
    await page.locator("main").focus();
    await page.keyboard.press("n");
    await expect(
      page.getByRole("combobox", { name: c.quick, exact: true }),
    ).toBeFocused();
    const title = `P31 быстрый ввод ${role}`;
    await quick(page, `${title} завтра @${name} !! #метка $P31-001`);
    await expect(
      page.locator(".p31-preview").getByText("P31-001", { exact: true }),
    ).toBeVisible();
    const created = page.waitForResponse(
      (r) => r.url().endsWith("/v3/tasks") && r.request().method() === "POST",
    );
    await page
      .getByRole("combobox", { name: c.quick, exact: true })
      .press("Enter");
    const response = await created;
    expect(response.status()).toBe(201);
    const task = await response.json();
    expect(task.title).toBe(title);
    expect(task.assignee_id).toBe(fixture().people[role]);
    expect(task.labels).toEqual(["метка"]);
    expect(task.priority).toBe("high");
    expect(task.due_at.slice(0, 10)).toBe(addDays(todayMoscow(), 1));
    expect(task.product.id).toBe("p31-sku");
    const row = page.locator(
      `.p23-route:not([hidden]) [data-task-id="${task.id}"]`,
    );
    await expect(row).toBeVisible();
    await row.focus();
    await page.keyboard.press("Space");
    const confirm = page.getByRole("dialog", { name: p24.confirmTitle });
    await expect(confirm).toBeVisible();
    expect((await read(context, task.id)).status).toBe("open");
    await confirm
      .getByRole("button", { name: p24.confirm, exact: true })
      .click();
    await expect
      .poll(async () => (await read(context, task.id)).status)
      .toBe("done");
    const first = page.locator(".p31-task").first();
    const initialId = await first.getAttribute("data-task-id");
    await first.locator(".p31-task-title").click();
    await expect(page).toHaveURL(new RegExp("[?&]task=" + initialId));
    await expect(page.locator(".p31-sheet")).toBeVisible();
    expect(await page.locator(".p31-task").count()).toBeGreaterThan(18);
    await page.keyboard.press("ArrowDown");
    await expect(page).not.toHaveURL(
      new RegExp("task=" + initialId + "(?:$|&)"),
    );
    await page.keyboard.press("Escape");
    await expect(page.locator(".p31-sheet")).toHaveCount(0);
    const own = page.locator(`[data-task-id="${fixture().tasks[role]}"]`);
    await own.focus();
    await page.keyboard.press("e");
    const titleField = page
      .locator(".p31-sheet")
      .getByRole("textbox", { name: c.title, exact: true });
    await expect(titleField).toBeVisible();
    await titleField.fill(`P31 изменён ${role}`);
    await titleField.press("Enter");
    await expect
      .poll(async () => (await read(context, fixture().tasks[role])).title)
      .toBe(`P31 изменён ${role}`);
    await page
      .locator(".p31-sheet")
      .getByRole("button", { name: c.close, exact: true })
      .click();

    await own.focus();
    await page.keyboard.press("x");
    await expect(own.getByRole("checkbox")).toBeChecked();
    await page.keyboard.press("x");
    await expect(own.getByRole("checkbox")).not.toBeChecked();
    await page.keyboard.press("Delete");
    const archive = page.getByRole("dialog", { name: p24.confirmTitle });
    await expect(archive).toBeVisible();
    expect((await read(context, fixture().tasks[role])).status).toBe(
      "in_progress",
    );
    await page.keyboard.press("Escape");
    if (role === "head") {
      await own.focus();
      await page.keyboard.press("d");
      const due = page
        .locator(".p31-sheet")
        .getByLabel(p3.due, { exact: true });
      await due.fill(addDays(todayMoscow(), 3));
      await due.press("Enter");
      await expect
        .poll(async () =>
          todayMoscow(
            new Date((await read(context, fixture().tasks[role])).due_at),
          ),
        )
        .toBe(addDays(todayMoscow(), 3));
      await page.locator(".p31-sheet").focus();
      await page.keyboard.press("p");
      const priority = page
        .locator(".p31-sheet")
        .getByRole("combobox", { name: c.priority, exact: true });
      await priority.selectOption("normal");
      await priority.press("Enter");
      await expect
        .poll(async () => (await read(context, fixture().tasks[role])).priority)
        .toBe("normal");
      await page.locator(".p31-sheet").focus();
      await page.keyboard.press("l");
      const labels = page
        .locator(".p31-sheet")
        .getByRole("textbox", { name: c.labels, exact: true });
      await labels.fill("карточки, тест P31");
      await labels.press("Enter");
      await expect
        .poll(async () => (await read(context, fixture().tasks[role])).labels)
        .toEqual(["карточки", "тест P31"]);
      await page
        .locator(".p31-sheet")
        .getByRole("button", { name: c.close, exact: true })
        .click();
    }
    if (role === "designer") {
      await expect(
        page.getByRole("button", { name: c.views.team, exact: true }),
      ).toHaveCount(0);
      const blocked = page.locator('[data-task-id="p31-waiting"]');
      await expect(blocked.locator('[data-action="complete"]')).toBeDisabled();
      const denied = await context.request.post(
        base + "/api/v3/interaction/tasks/p31-head-01",
        { headers: { Origin: base }, data: { version: 1, priority: "high" } },
      );
      expect(denied.status()).toBe(404);
    }
    await page.locator("main").focus();
    await page.keyboard.press("?");
    await expect(page.getByRole("dialog", { name: c.help })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.keyboard.press("Control+k");
    await expect(page.locator("[cmdk-root]")).toBeVisible();
    await page.keyboard.press("Escape");
  });
test("head: collapse memory, drag with undo, bulk assignment, calendar and tools", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/tasks");
  await expect(page.locator(".p31-task").first()).toBeVisible();
  const group = page.locator('[data-group="in_progress"]');
  const heading = group.locator(".p31-group-heading");
  await heading.click();
  await expect(heading).toHaveAttribute("aria-expanded", "false");
  await page.reload();
  await expect(
    page.locator('[data-group="in_progress"] .p31-group-heading'),
  ).toHaveAttribute("aria-expanded", "false");
  await page.locator('[data-group="in_progress"] .p31-group-heading').click();
  await page
    .getByRole("searchbox", { name: c.search, exact: true })
    .fill("head · 01");
  const id = "p31-head-01";
  const row = page.locator(`[data-task-id="${id}"]`);
  const before = await read(context, id);
  await row.dragTo(page.locator('[data-group="waiting"] .p31-group-heading'));
  await expect
    .poll(async () => (await read(context, id)).status)
    .toBe("waiting");
  await page
    .getByRole("button", { name: p24.undo, exact: true })
    .last()
    .click();
  await expect
    .poll(async () => (await read(context, id)).status)
    .toBe(before.status);
  await page.getByRole("searchbox", { name: c.search, exact: true }).fill("");
  for (const id of ["p31-manager-01", "p31-manager-02"])
    await page.locator(`[data-task-id="${id}"]`).getByRole("checkbox").click();
  const bar = page.locator(".p24-bulk");
  await bar.getByRole("button", { name: p24.assign, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: p24.assign, exact: true });
  await dialog.getByRole("combobox").click();
  await page.getByRole("option", { name: "Олег", exact: true }).click();
  await dialog.getByRole("button", { name: p24.confirm, exact: true }).click();
  for (const id of ["p31-manager-01", "p31-manager-02"])
    await expect
      .poll(async () => (await read(context, id)).assignee_id)
      .toBe("p31-colleague");
  await choose(page, c.group, c.groups.due);
  await page
    .getByRole("searchbox", { name: c.search, exact: true })
    .fill("head · 02");
  const source = page.locator('[data-task-id="p31-head-02"]');
  // Empty date groups appear on native dragstart. dragTo waits for its target
  // before moving the pointer, so initiate the gesture before locating it.
  const start = await source.boundingBox();
  expect(start).not.toBeNull();
  await page.mouse.move(
    start!.x + start!.width / 2,
    start!.y + start!.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(
    start!.x + start!.width / 2 + 12,
    start!.y + start!.height / 2,
    { steps: 5 },
  );
  const destination = page.locator(
    `[data-group="${todayMoscow()}"] .p31-group-heading`,
  );
  await expect(destination).toBeVisible();
  const end = await destination.boundingBox();
  expect(end).not.toBeNull();
  await page.mouse.move(end!.x + end!.width / 2, end!.y + end!.height / 2, {
    steps: 5,
  });
  await page.mouse.move(end!.x + end!.width / 2 + 1, end!.y + end!.height / 2);
  await page.mouse.up();
  await expect
    .poll(async () =>
      todayMoscow(new Date((await read(context, "p31-head-02")).due_at)),
    )
    .toBe(todayMoscow());
  await page.getByRole("tab", { name: p3.kanban, exact: true }).click();
  await expect(page.locator(".p31-board")).toBeVisible();
  await page.getByRole("tab", { name: p3.calendar, exact: true }).click();
  await expect(page.locator(".p3-calendar")).toBeVisible();
  await page.getByRole("tab", { name: p3.list, exact: true }).click();
  await page.locator(".p31-more > summary").click();
  await page.getByRole("button", { name: tt.templates, exact: true }).click();
  await expect(
    page.getByRole("table", { name: tt.templates, exact: true }),
  ).toBeVisible();
});
test("head: no deadline and server presets stay consistent", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/tasks?view=undated");
  await expect(
    page.getByRole("button", { name: c.views.undated, exact: true }),
  ).toHaveAttribute("aria-current", "page");
  await quick(page, "P31 Когда-нибудь #идеи");
  const created = page.waitForResponse(
    (r) => r.url().endsWith("/v3/tasks") && r.request().method() === "POST",
  );
  await page
    .getByRole("combobox", { name: c.quick, exact: true })
    .press("Enter");
  const task = await (await created).json();
  expect(task.due_at).toBeNull();
  await expect(
    page.locator(`.p23-route:not([hidden]) [data-task-id="${task.id}"]`),
  ).toBeVisible();
  await page.getByRole("button", { name: c.views.today, exact: true }).click();
  await expect(
    page.locator(`.p23-route:not([hidden]) [data-task-id="${task.id}"]`),
  ).toHaveCount(0);
  await page.getByRole("button", { name: c.views.inbox, exact: true }).click();
  await expect(
    page.locator(`.p23-route:not([hidden]) [data-task-id="${task.id}"]`),
  ).toBeVisible();
  await page.locator(".p23-route:not([hidden]) .p31-more > summary").click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: tt.export, exact: true }).click();
  await (await download).saveAs(work + "/tasks.xlsx");
  writeFileSync(
    work + "/export.json",
    JSON.stringify({ title: task.title, undated: true }),
  );
});
test("visual, axe, density and cached navigation", async ({
  page,
  context,
}) => {
  test.setTimeout(240_000);
  const style = { theme: "light", density: "comfort" };
  await login(context, "head", style);
  mkdirSync(evidence, { recursive: true });
  const audits = [];
  const metrics = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"])
      for (const width of [1440, 1920, 390]) {
        style.theme = theme;
        style.density = density;
        await page.setViewportSize({ width, height: 900 });
        await page.goto("/tasks");
        await expect(page.locator(".p31-task").first()).toBeVisible();
        await expect(page.locator("main .skeleton")).toHaveCount(0);
        const audit = await new AxeBuilder({ page }).include("main").analyze();
        audits.push({
          theme,
          density,
          width,
          violations: audit.violations.map((v) => ({
            id: v.id,
            nodes: v.nodes.map((n) => n.target),
          })),
        });
        writeFileSync(evidence + "/axe.json", JSON.stringify(audits, null, 2));
        expect(audit.violations).toEqual([]);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
        const geometry = await page.locator(".p31-task").evaluateAll((es) => ({
          height: es[0].getBoundingClientRect().height,
          visible: es.filter((e) => {
            const r = e.getBoundingClientRect();
            return r.top >= 0 && r.bottom <= innerHeight;
          }).length,
        }));
        metrics.push({ theme, density, width, ...geometry });
        if (density === "comfort" && width === 1440)
          expect(geometry.visible).toBeGreaterThanOrEqual(18);
        if (density === "comfort") expect(geometry.height).toBe(34);
        if (density === "compact") expect(geometry.height).toBe(30);
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}/acceptance-${theme}-${width}.png`,
          });
      }
  writeFileSync(evidence + "/axe.json", JSON.stringify(audits, null, 2));
  writeFileSync(evidence + "/density.json", JSON.stringify(metrics, null, 2));
});
test("sheet accessibility, cached navigation and prototype comparison", async ({
  page,
  context,
}) => {
  const style = { theme: "dark", density: "comfort" };
  await login(context, "head", style);
  await page.goto("/tasks");
  await expect(page.locator(".p31-task").first()).toBeVisible();
  await page.setViewportSize({ width: 390, height: 900 });
  await page.locator(".p31-task-title").first().click();
  await expect(page.locator(".p31-sheet")).toBeVisible();
  expect(
    await page
      .locator(".p31-sheet")
      .evaluate((e) => e.getBoundingClientRect().width),
  ).toBe(390);
  await page.screenshot({ path: evidence + "/sheet-dark-390.png" });
  const sheetAudit = await new AxeBuilder({ page })
    .include(".p31-sheet")
    .analyze();
  writeFileSync(
    evidence + "/sheet-axe.json",
    JSON.stringify({ violations: sheetAudit.violations }, null, 2),
  );
  expect(sheetAudit.violations).toEqual([]);
  // Both routes are primed before measuring real cached application navigation.
  style.theme = "light";
  style.density = "comfort";
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/tasks");
  await page.getByRole("button", { name: p23.help, exact: true }).click();
  await expect(
    page.locator(".p23-route:not([hidden]) .p23-help"),
  ).toBeVisible();
  await page.locator('a[href="/tasks"]').first().click();
  await expect(
    page.locator(".p23-route:not([hidden]) .p31-tasks"),
  ).toBeVisible();
  const navigation = [];
  for (const target of ["help", "tasks", "help", "tasks"]) {
    const ms = await page.evaluate(async (target) => {
      const started = performance.now();
      const control =
        target === "help"
          ? document.querySelector<HTMLElement>(".sidebar-bottom > button")
          : document.querySelector<HTMLElement>('a[href="/tasks"]');
      control!.click();
      const selector =
        target === "help"
          ? ".p23-route:not([hidden]) .p23-help"
          : ".p23-route:not([hidden]) .p31-tasks";
      while (!document.querySelector(selector)) {
        if (performance.now() - started > 2000)
          throw Error("Cached navigation timed out");
        await new Promise(requestAnimationFrame);
      }
      await new Promise(requestAnimationFrame);
      return performance.now() - started;
    }, target);
    navigation.push({ target, ms });
    writeFileSync(
      evidence + "/performance.json",
      JSON.stringify(navigation, null, 2),
    );
    expect(ms).toBeLessThan(200);
  }
  writeFileSync(
    evidence + "/performance.json",
    JSON.stringify(navigation, null, 2),
  );
  for (const theme of ["light", "dark"])
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/lab/screens/tasks");
      await expect(page.locator("main")).toBeVisible();
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
        document.documentElement.dataset.density = "comfort";
      }, theme);
      await page.screenshot({
        path: `${evidence}/prototype-${theme}-${width}.png`,
      });
    }
});
