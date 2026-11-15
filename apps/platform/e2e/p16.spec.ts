import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { resolve } from "node:path";
import { tt as t } from "../src/sections/tasks/tools-copy";
const origin = "http://127.0.0.1:13116";
const evidence = resolve("../../docs/platform/reports/P16-evidence");
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [l.slice(0, i), l.slice(i + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(
  context: BrowserContext,
  role: "head" | "manager" | "designer",
) {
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
async function tools(page: Page) {
  await page.goto("/tasks");
  await page.getByRole("button", { name: t.templates, exact: true }).click();
  await expect(page.getByRole("table", { name: t.templates })).toBeVisible();
}
test.beforeEach(async ({ context }) => {
  mkdirSync(evidence, { recursive: true });
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
test("head: thresholds, dry trial, history, templates, schedules, calendar and filtered workbook", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/autopilot");
  await page.getByRole("tab", { name: t.rules, exact: true }).click();
  const row = page.getByRole("row").filter({ hasText: "S6 ·" });
  await row.getByRole("button", { name: t.edit, exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("combobox", { name: t.mode, exact: true }).click();
  await page.getByRole("option", { name: t.active, exact: true }).click();
  await dialog.getByLabel(t.thresholds.rating, { exact: true }).fill("3");
  await dialog.getByRole("button", { name: t.trial, exact: true }).click();
  await expect(dialog.getByLabel(t.preview).getByRole("listitem")).toHaveCount(
    1,
  );
  await dialog.getByLabel(t.thresholds.rating, { exact: true }).fill("4");
  await dialog.getByRole("button", { name: t.trial, exact: true }).click();
  await expect(dialog.getByLabel(t.preview).getByRole("listitem")).toHaveCount(
    2,
  );
  await page.screenshot({ path: `${evidence}/rule-trial-1440.png` });
  await dialog.getByRole("button", { name: t.save, exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await row.getByRole("button", { name: t.history, exact: true }).click();
  await expect(
    page
      .getByRole("dialog")
      .getByText(t.thresholds.rating + ": 4", { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await tools(page);
  const template = page
    .getByRole("row")
    .filter({ hasText: "Согласовать карточку товара" });
  await template.getByRole("button", { name: t.edit, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByLabel(t.steps, { exact: true })
    .fill("Сверить фото\nПроверить состав P16");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.save, exact: true })
    .click();
  await template.getByRole("button", { name: t.start, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.start, exact: true })
    .click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await page.getByRole("tab", { name: t.recurring, exact: true }).click();
  await page.getByRole("button", { name: t.newSchedule, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByLabel(t.name, { exact: true })
    .fill("Проверка P16 по рабочим дням");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.save, exact: true })
    .click();
  const schedule = page
    .getByRole("row")
    .filter({ hasText: "Проверка P16 по рабочим дням" });
  await schedule.getByRole("button", { name: t.pause, exact: true }).click();
  await expect(schedule).toContainText(t.paused);
  await page.goto("/settings/calendar");
  await expect(
    page.getByRole("heading", { name: t.calendar, exact: true }),
  ).toBeVisible();
  await page.getByLabel(t.date, { exact: true }).first().fill("07.01.2030");
  await page.getByLabel(t.reason, { exact: true }).fill("Праздник P16");
  await page.getByRole("button", { name: t.addDay, exact: true }).click();
  const calendarRefreshed = page.waitForResponse(
    (response) =>
      response.request().method() === "GET" &&
      response.url().endsWith("/v3/settings/calendar"),
  );
  await page.getByRole("button", { name: t.save, exact: true }).click();
  await calendarRefreshed;
  await expect(page.getByText("Праздник P16", { exact: false })).toBeVisible();
  await page.getByLabel(t.date, { exact: true }).last().fill("07.01.2030");
  await page
    .getByRole("button", { name: t.deadlinePreview, exact: true })
    .click();
  await expect(
    page.getByText(t.deadline + ":", { exact: false }),
  ).toContainText("08.01.2030");
  await page.goto("/tasks");
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: t.export, exact: true }).click();
  const download = await downloaded;
  const file = resolve(process.env.P16_OUTPUT_DIR!, "tasks.xlsx");
  await download.saveAs(file);
  const check = spawnSync(
    resolve("../../.venv/bin/python"),
    [
      "-c",
      "from openpyxl import load_workbook; import sys; w=load_workbook(sys.argv[1]); assert w.sheetnames==['Задачи','Условия выгрузки']; print(w['Задачи'].max_row-1)",
      file,
    ],
    { encoding: "utf8" },
  );
  expect(check.status, check.stderr).toBe(0);
  const listing = await (
    await context.request.get(`${origin}/api/v3/tasks`)
  ).json();
  expect(Number(check.stdout.trim())).toBe(listing.total);
  const apiStarted = performance.now();
  expect(
    (
      await context.request.get(`${origin}/api/v3/autopilot/task-rules`)
    ).status(),
  ).toBe(200);
  const responseMs = performance.now() - apiStarted;
  await tools(page);
  await page.getByRole("tab", { name: t.recurring, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.recurring, exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("tab", { name: t.templates, exact: true }).click();
  const cachedMs = await page.evaluate(async (label) => {
    const button = [
      ...document.querySelectorAll<HTMLElement>(".p3-tasks [role=tab]"),
    ].find((element) => element.textContent === label)!;
    const started = performance.now();
    button.click();
    await new Promise<void>((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
    );
    return performance.now() - started;
  }, t.recurring);
  expect(cachedMs).toBeLessThan(200);
  expect(responseMs).toBeLessThan(500);
  writeFileSync(
    `${evidence}/performance.json`,
    JSON.stringify(
      {
        cached_tab_ms: cachedMs,
        task_rules_api_ms: responseMs,
        source: "isolated fixture",
      },
      null,
      2,
    ),
  );
});
test("approval through My Day and notifications, requester result and role restrictions", async ({
  page,
  context,
  browser,
}) => {
  const requester = await browser.newContext();
  await login(requester, "designer");
  const initial = await (
    await requester.request.get(`${origin}/api/v3/tasks/tools/approvals`)
  ).json();
  const route = initial.routes.find(
    (r: { roles: string[] }) => r.roles.length === 1 && r.roles[0] === "head",
  );
  const request = await requester.request.post(
    `${origin}/api/v3/tasks/tools/approvals`,
    {
      headers: { Origin: origin },
      data: { title: "Решение P16", template_id: route.id },
    },
  );
  expect(request.status()).toBe(201);
  await login(context, "head");
  await page.goto("/home");
  await page.getByRole("button", { name: t.decide, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.approve, exact: true })
    .click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  const mine = await (
    await requester.request.get(
      `${origin}/api/v3/tasks/tools/approvals?scope=mine`,
    )
  ).json();
  expect(mine.items[0].status).toBe("approved");
  const notices = await (
    await requester.request.get(`${origin}/api/notifications/inbox?state=all`)
  ).json();
  expect(
    notices.items.some((n: { title: string }) =>
      n.title.includes("Решение P16"),
    ),
  ).toBe(true);
  await page
    .getByRole("button", { name: /^Уведомления/ })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: t.approvals, exact: true }).last(),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await requester.close();
  for (const role of ["manager", "designer"] as const) {
    await login(context, role);
    await page.goto("/tasks");
    await page.getByRole("button", { name: t.templates, exact: true }).click();
    await expect(
      page.getByRole("button", { name: t.edit, exact: true }),
    ).toHaveCount(0);
    await page.goto("/settings/calendar");
    await expect(
      page.getByRole("button", { name: t.save, exact: true }),
    ).toHaveCount(0);
    if (role === "manager") {
      await page.goto("/autopilot");
      await page.getByRole("tab", { name: t.rules, exact: true }).click();
      await expect(
        page.getByRole("button", { name: t.edit, exact: true }),
      ).toHaveCount(0);
    }
  }
});
test("accessibility, responsive evidence and P1 comparison", async ({
  page,
  context,
}) => {
  test.setTimeout(180_000);
  await login(context, "head");
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  const audits: unknown[] = [];
  for (const theme of ["light", "dark"] as const)
    for (const density of ["compact", "comfort", "spacious"] as const) {
      expect(
        (
          await context.request.put(`${origin}/api/v3/me/prefs`, {
            headers: { Origin: origin },
            data: { ...me.prefs, theme, density, open_tabs: [] },
          })
        ).status(),
      ).toBe(200);
      await page.setViewportSize({
        width: theme === "dark" && density === "spacious" ? 1920 : 1440,
        height: 1000,
      });
      const screens: [string, () => Promise<void>][] = [
        [
          "rules",
          async () => {
            await page.goto("/autopilot");
            await page.getByRole("tab", { name: t.rules, exact: true }).click();
            await expect(
              page.getByRole("table", { name: t.rules }),
            ).toBeVisible();
          },
        ],
        ["templates", async () => tools(page)],
        [
          "recurring",
          async () => {
            await tools(page);
            await page
              .getByRole("tab", { name: t.recurring, exact: true })
              .click();
            await expect(
              page
                .getByRole("heading", { name: t.recurring, exact: true })
                .first(),
            ).toBeVisible();
          },
        ],
        [
          "approvals",
          async () => {
            await tools(page);
            await page
              .getByRole("tab", { name: t.approvals, exact: true })
              .click();
            await expect(
              page.getByRole("heading", { name: t.approvals, exact: true }),
            ).toBeVisible();
          },
        ],
        [
          "calendar",
          async () => {
            await page.goto("/settings/calendar");
            await expect(
              page.getByRole("heading", { name: t.calendar, exact: true }),
            ).toBeVisible();
          },
        ],
      ];
      for (const [screen, open] of screens) {
        await open();
        if (screen === "rules" && theme === "light" && density === "compact") {
          const full = await new AxeBuilder({ page }).analyze();
          writeFileSync(
            `${evidence}/axe-full-shell.json`,
            JSON.stringify(full.violations, null, 2),
          );
        }
        const audit = await new AxeBuilder({ page })
          .include(
            screen === "rules"
              ? "[data-autopilot]"
              : screen === "calendar"
                ? ".p12-settings"
                : ".p3-tasks",
          )
          .analyze();
        audits.push({ screen, theme, density, violations: audit.violations });
        expect(audit.violations).toEqual([]);
        if (
          (theme === "light" && density === "comfort") ||
          (theme === "dark" && density === "spacious")
        )
          await page.screenshot({
            path: `${evidence}/${screen}-${theme}-${density}-${theme === "dark" ? 1920 : 1440}.png`,
          });
        if (theme === "light" && density === "comfort") {
          await page.setViewportSize({ width: 390, height: 844 });
          await expect
            .poll(() =>
              page.evaluate(
                () => document.documentElement.scrollWidth <= window.innerWidth,
              ),
            )
            .toBe(true);
          await page.screenshot({ path: `${evidence}/${screen}-390.png` });
          await page.setViewportSize({ width: 1440, height: 1000 });
        }
      }
    }
  writeFileSync(`${evidence}/axe.json`, JSON.stringify(audits, null, 2));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/lab/screens/tasks?theme=light&density=comfort&direction=a");
  await page.screenshot({
    path: `${evidence}/P1-tasks-light-comfort-1440.png`,
  });
});
test("legacy comparison pages use only the isolated P16 API", async ({
  page,
  context,
}) => {
  test.setTimeout(90_000);
  await login(context, "head");
  const legacyStatus = [];
  for (const path of [
    "/team/rules",
    "/settings/automation",
    "/tasks/approvals",
    "/tasks/templates",
    "/tasks/recurring",
    "/settings/calendar",
  ]) {
    const response = await context.request.get(`http://127.0.0.1:13096${path}`);
    legacyStatus.push({ path, status: response.status() });
  }
  writeFileSync(
    `${evidence}/legacy-status.json`,
    JSON.stringify(legacyStatus, null, 2),
  );

  await context.route("http://127.0.0.1:13096/api/**", async (route) => {
    if (route.request().method() !== "GET")
      return route.fulfill({
        status: 403,
        contentType: "application/json",
        body: '{"detail":"Read-only comparison"}',
      });
    const url = new URL(route.request().url());
    const response = await route.fetch({
      url: `http://127.0.0.1:13117${url.pathname.replace(/^\/api/, "")}${url.search}`,
      headers: { ...route.request().headers(), origin },
    });
    await route.fulfill({ response });
  });
  for (const [screen, path, title] of [
    ["rules", "/team/rules", "Правила задач"],
    ["automation", "/settings/automation", "Автоматизация"],
    ["approvals", "/tasks/approvals", "Согласования"],
    ["templates", "/tasks/templates", "Шаблоны"],
    ["recurring", "/tasks/recurring", "Повторяющиеся"],
    ["calendar", "/settings/calendar", "Рабочий график"],
  ]) {
    if (legacyStatus.find((row) => row.path === path)?.status !== 200) continue;
    await page.goto(`http://127.0.0.1:13096${path}`);
    const heading = page
      .getByRole("heading", { name: title, exact: true })
      .first();
    let rendered = false;
    try {
      await expect(heading).toBeVisible({ timeout: 3000 });
      rendered = true;
    } catch {
      /* Existing audit server is outside P16. */
    }
    const row = legacyStatus.find((row) => row.path === path)! as {
      path: string;
      status: number;
      rendered?: boolean;
    };
    row.rendered = rendered;
    writeFileSync(
      `${evidence}/legacy-status.json`,
      JSON.stringify(legacyStatus, null, 2),
    );
    if (!rendered) continue;
    await page.screenshot({ path: `${evidence}/legacy-${screen}-1440.png` });
  }
  test.skip(
    !legacyStatus.some((row) => (row as { rendered?: boolean }).rendered),
    "Existing audit server :13096 returns HTTP 500 or an empty page; P16 must not restart it",
  );
});
