import { test, expect, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { f3 } from "../src/sections/autopilot/f3-copy";
import { tt } from "../src/sections/tasks/tools-copy";
import { p3 } from "../src/i18n/p3";
import { p24 } from "../src/i18n/p24";
import { t as autopilot } from "../src/sections/autopilot/copy";
const origin = "http://127.0.0.1:13148";
const evidence = resolve("../../docs/platform/reports/F3-evidence");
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
  mkdirSync(evidence, { recursive: true });
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
for (const theme of ["light", "dark"] as const)
  test(`head: ${theme} task confirmation, reopen, full rule trial, templates, recurring and readable P7`, async ({
    page,
    context,
  }) => {
    await login(context, "head");
    const me = await (await context.request.get(origin + "/api/v3/me")).json();
    expect(
      (
        await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: { ...me.prefs, theme, density: "comfort", open_tabs: [] },
        })
      ).status(),
    ).toBe(200);
    const audits: unknown[] = [];
    async function capture(name: string, selector = "main") {
      const audit = await new AxeBuilder({ page }).include(selector).analyze();
      audits.push({
        name,
        theme,
        violations: audit.violations.map((v) => ({
          id: v.id,
          nodes: v.nodes.map((n) => n.target),
        })),
      });
      writeFileSync(
        `${evidence}/axe-scenario-${theme}.json`,
        JSON.stringify(audits, null, 2),
      );
      await page.screenshot({ path: `${evidence}/${name}-${theme}-1440.png` });
      expect(audit.violations).toEqual([]);
    }
    const initial = await (
      await context.request.get(origin + "/api/v3/tasks/f3-browser-task-0")
    ).json();
    if (initial.status !== "in_progress")
      expect(
        (
          await context.request.patch(
            origin + "/api/v3/tasks/f3-browser-task-0",
            {
              headers: { Origin: origin },
              data: { version: initial.version, status: "in_progress" },
            },
          )
        ).status(),
      ).toBe(200);
    expect(
      (
        await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: {
            ...me.prefs,
            theme,
            density: "comfort",
            open_tabs: [],
            tasks: {
              ...me.prefs.tasks,
              view: "kanban",
              scope: "team",
              status: "active",
              source: "manual",
              overdue: false,
            },
          },
        })
      ).status(),
    ).toBe(200);
    await page.goto("/tasks");
    await page
      .getByRole("combobox", {
        name: `${p3.move}: F3 проверка карточки 2`,
        exact: true,
      })
      .click();
    await page
      .getByRole("option", { name: p3.statuses.done, exact: true })
      .click();
    await expect(
      page.getByRole("dialog").filter({ hasText: p24.confirmTitle }),
    ).toBeVisible();
    expect(
      (
        await (
          await context.request.get(origin + "/api/v3/tasks/f3-browser-task-1")
        ).json()
      ).status,
    ).toBe("in_progress");
    await page.keyboard.press("Escape");
    expect(
      (
        await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: {
            ...me.prefs,
            theme,
            density: "comfort",
            open_tabs: [],
            tasks: {
              ...me.prefs.tasks,
              view: "list",
              scope: "team",
              status: "active",
              source: "",
              overdue: false,
            },
          },
        })
      ).status(),
    ).toBe(200);
    await page.goto("/tasks/f3-browser-task-0");
    await expect(
      page.getByRole("heading", {
        name: "F3 проверка карточки 1",
        exact: true,
      }),
    ).toBeVisible();
    await page.getByRole("combobox", { name: p3.move, exact: true }).click();
    await page
      .getByRole("option", { name: p3.statuses.done, exact: true })
      .click();
    const dialog = page
      .getByRole("dialog")
      .filter({ hasText: p24.confirmTitle });
    await expect(dialog).toBeVisible();
    const task = await (
      await context.request.get(origin + "/api/v3/tasks/f3-browser-task-0")
    ).json();
    expect(task.status).toBe("in_progress");
    await dialog
      .getByRole("button", { name: p24.confirm, exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: f3.reopen, exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: f3.reopen, exact: true }).click();
    await expect(
      page.getByRole("combobox", { name: p3.move, exact: true }),
    ).toBeVisible();
    await expect
      .poll(
        async () =>
          (
            await (
              await context.request.get(
                origin + "/api/v3/tasks/f3-browser-task-0",
              )
            ).json()
          ).status,
      )
      .toBe("in_progress");
    await page.goto("/autopilot");
    await page.getByRole("tab", { name: tt.rules, exact: true }).click();
    await expect(
      page.getByRole("columnheader", { name: f3.workdays, exact: true }),
    ).toBeVisible();
    const rule = page.getByRole("row").filter({ hasText: "S6 ·" });
    await rule.getByRole("button", { name: tt.edit, exact: true }).click();
    await expect(page.getByText(f3.trialWarning)).toBeVisible();
    await page.getByRole("button", { name: tt.trial, exact: true }).click();
    await expect(page.getByLabel(tt.preview, { exact: true })).toBeVisible();
    await capture("rule-trial", '[role="dialog"]');
    await page.keyboard.press("Escape");
    await page.goto("/tasks");
    await page.getByRole("button", { name: tt.templates, exact: true }).click();
    await expect(
      page.getByRole("table", { name: tt.templates, exact: true }),
    ).toBeVisible();
    await capture("templates", "main");
    await page.getByRole("tab", { name: tt.recurring, exact: true }).click();
    await page
      .getByRole("button", { name: tt.newSchedule, exact: true })
      .click();
    await page
      .getByRole("combobox", { name: tt.frequency, exact: true })
      .click();
    await page
      .getByRole("option", { name: tt.frequencies.month, exact: true })
      .click();
    await page
      .getByRole("combobox", { name: tt.monthday, exact: true })
      .click();
    await page
      .getByRole("option", { name: f3.workingMonthEnd, exact: true })
      .click();
    await expect(
      page.getByRole("checkbox", { name: f3.moveToWorkday, exact: true }),
    ).toBeVisible();
    await capture("recurring", '[role="dialog"]');
    await page.keyboard.press("Escape");
    await page.getByRole("tab", { name: f3.duties, exact: true }).click();
    await expect(
      page.getByRole("heading", { name: f3.duties, exact: true }),
    ).toBeVisible();
    await capture("duties", "main");
    await page.goto("/settings/calendar");
    await expect(
      page.getByRole("button", { name: f3.calendarPreset, exact: true }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: f3.calendarPreset, exact: true })
      .click();
    const calendarAudit = await new AxeBuilder({ page })
      .include("main")
      .analyze();
    audits.push({
      name: "calendar",
      theme,
      violations: calendarAudit.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
    });
    expect(calendarAudit.violations).toEqual([]);
    await page.goto("/home#action=f3-browser-action");
    const preview = page.getByRole("dialog").filter({ hasText: p3.preview });
    await expect(
      preview.getByText("Новое название для проверки F3"),
    ).toBeVisible();
    await expect(preview.getByRole("img")).toBeVisible();
    await expect(preview.locator("pre")).toHaveCount(0);
    await expect(preview.getByText("nmID", { exact: true })).toHaveCount(0);
    await expect(preview.locator(".f3-decision")).toBeVisible();
    expect(
      await preview
        .locator(".f3-decision")
        .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
    ).toBe(true);
    await capture("day-action", '[role="dialog"]');
    await page.keyboard.press("Escape");
    await page.goto("/autopilot");
    await page.getByRole("tab", { name: autopilot.queue, exact: true }).click();
    const action = await (
      await context.request.get(origin + "/api/v3/actions/f3-browser-action")
    ).json();
    const row = page
      .getByRole("row")
      .filter({ hasText: action.preview.product.name })
      .first();
    await row
      .getByRole("button", { name: autopilot.open, exact: true })
      .click();
    await expect(
      page.getByText("Новое название для проверки F3"),
    ).toBeVisible();
    await capture("queue-action", '[role="dialog"]');
  });
for (const role of ["head", "manager", "designer"])
  test(`${role}: tasks, all themes and densities at 1440/1920/390`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    const audits = [];
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        const me = await (
          await context.request.get(origin + "/api/v3/me")
        ).json();
        const changed = await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: { ...me.prefs, theme, density, open_tabs: [] },
        });
        expect(changed.status()).toBe(200);
        const width =
          density === "compact" ? 390 : density === "spacious" ? 1920 : 1440;
        await page.setViewportSize({ width, height: 1000 });
        await page.goto("/tasks");
        await expect(page.locator(".p3-tasks")).toBeVisible({
          timeout: 15_000,
        });
        await expect(page.locator("main .skeleton")).toHaveCount(0);
        const audit = await new AxeBuilder({ page }).include("main").analyze();
        audits.push({
          role,
          theme,
          density,
          width,
          violations: audit.violations.map((v) => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.map((n) => n.target),
          })),
        });
        await page.screenshot({
          path: `${evidence}/tasks-${role}-${theme}-${density}-${width}.png`,
        });
        expect(audit.violations).toEqual([]);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
      }
    writeFileSync(
      `${evidence}/axe-${role}.json`,
      JSON.stringify(audits, null, 2),
    );
    await page.setViewportSize({ width: 1440, height: 1000 });
    const downloaded = page.waitForEvent("download");
    const exported = page.waitForResponse((response) =>
      response.url().includes("/v3/tasks/tools/export"),
    );
    await page.getByRole("button", { name: tt.export, exact: true }).click();
    await (await downloaded).saveAs(`/tmp/codex-F3-browser/tasks-${role}.xlsx`);
    const response = await exported;
    expect(response.status()).toBe(200);
    const query = new URL(response.url()).search;
    const matching = await (
      await context.request.get(origin + "/api/v3/tasks" + query)
    ).json();
    writeFileSync(
      `/tmp/codex-F3-browser/export-${role}.json`,
      JSON.stringify({ role, total: matching.total, query }),
    );
    // Prime both sections before measuring a real in-app cached transition.
    await page.goto("/home");
    await expect(page.locator(".p3-day")).toBeVisible();
    await page.locator('a[href="/tasks"]').first().click();
    await expect(page.locator(".p3-tasks")).toBeVisible();
    const navigation = [];
    for (const target of ["home", "tasks", "home", "tasks"]) {
      const ms = await page.evaluate(async (target) => {
        const started = performance.now();
        (document.querySelector(`a[href="/${target}"]`) as HTMLElement).click();
        const selector = target === "home" ? ".p3-day" : ".p3-tasks";
        while (!document.querySelector(selector)) {
          if (performance.now() - started > 2000)
            throw new Error("Navigation timed out");
          await new Promise(requestAnimationFrame);
        }
        await new Promise(requestAnimationFrame);
        return performance.now() - started;
      }, target);
      navigation.push({ target, ms });
    }
    writeFileSync(
      `${evidence}/performance-${role}.json`,
      JSON.stringify(navigation, null, 2),
    );
    for (const { ms } of navigation) expect(ms).toBeLessThan(200);
  });
