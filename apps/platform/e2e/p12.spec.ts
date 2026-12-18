import { randomBytes } from "node:crypto";
import {
  test,
  expect,
  type Page,
  type BrowserContext,
  type APIRequestContext,
} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { p12 as t } from "../src/i18n/p12";
import { shell as s } from "../src/i18n/shell";
import { copy3 } from "../src/i18n/iteration3";
const origin = `http://${process.env.P12_BIND_HOST ?? "127.0.0.1"}:13118`;
const evidence = resolve("../../docs/platform/reports/P12-evidence");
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
type Prefs = Record<string, unknown>;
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
async function prefs(request: APIRequestContext, value: Prefs) {
  expect(
    (
      await request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: value,
      })
    ).status(),
  ).toBe(200);
}
async function settings(page: Page) {
  await page
    .getByRole("link", { name: s.sections.settings, exact: true })
    .click();
  await expect(page.locator("[data-p12-settings]")).toBeVisible();
}
async function supplyTab(page: Page, id: keyof typeof t.tabs) {
  await page.getByRole("tab", { name: t.tabs[id], exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.tabs[id], exact: true }),
  ).toBeVisible();
  await expect(page.locator(`[data-p12-tab="${id}"] .skeleton`)).toHaveCount(0);
}
async function settingsTab(page: Page, id: keyof typeof t.settingsTabs) {
  if (id === "sessions") {
    await page.goto("/settings?tab=sessions");
    await expect(page.locator("#settings-sessions")).toBeVisible();
    return;
  }
  const link = page.getByRole("link", { name: t.settingsTabs[id], exact: true }).filter({ visible: true }).first();
  if (id === "automation") {
    await link.click();
    await expect(page).toHaveURL(/\/autopilot\?tab=rules$/);
    await settings(page);
    return;
  }
  if (!(await link.count())) return;
  await link.click();
  const panel = page.locator(`[data-p12-settings="${id}"]`).filter({ visible: true });
  await expect(panel).toBeVisible();
  await expect(panel.locator(".skeleton")).toHaveCount(0);
}
test.beforeEach(async ({ context }) => {
  await context.route("**/*", async (route) => {
    const host = new URL(route.request().url()).hostname;
    if (!["127.0.0.1", "127.0.0.2", "localhost"].includes(host))
      await route.abort();
    else await route.continue();
  });
});
test.afterEach(async ({ context }) => {
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
});
test("head: all supply and settings screens use live data; selected products create an audited task", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  let taskId: string | undefined;
  try {
    await prefs(context.request, {
      ...me.prefs,
      theme: "light",
      density: "comfort",
      open_tabs: [],
    });
    await page.goto("/supply");
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    for (const id of Object.keys(t.tabs) as (keyof typeof t.tabs)[]) {
      await supplyTab(page, id);
      await page.screenshot({
        path: `${evidence}/supply-${id}-light-comfort-1440.png`,
      });
    }
    await supplyTab(page, "replenishment");
    const selected = page.locator(
      '[data-p12-tab="replenishment"] tbody [role="checkbox"]',
    );
    await selected.nth(0).check();
    await selected.nth(1).check();
    await page
      .getByRole("button", { name: `${t.createTask} · 2`, exact: true })
      .click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByRole("listitem")).toHaveCount(2);
    await expect(
      dialog.getByRole("combobox", { name: t.role, exact: true }),
    ).toContainText(t.roles.head);
    const created = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/supply/task") && r.request().method() === "POST",
    );
    await dialog
      .getByRole("button", { name: t.createTask, exact: true })
      .click();
    const response = await created;
    expect(response.status()).toBe(201);
    const task = await response.json();
    taskId = task.id;
    expect(task.comments[0].text.split("\n")).toHaveLength(2);
    expect(task.title).toBe("Пополнение склада · 2 поз.");
    await settings(page);
    for (const id of Object.keys(
      t.settingsTabs,
    ) as (keyof typeof t.settingsTabs)[]) {
      await settingsTab(page, id);
      await page.screenshot({
        path: `${evidence}/settings-${id}-light-comfort-1440.png`,
      });
    }
    expect(errors).toEqual([]);
  } finally {
    if (taskId) {
      const task = await (
        await context.request.get(`${origin}/api/v3/tasks/${taskId}`)
      ).json();
      expect(
        (
          await context.request.patch(`${origin}/api/v3/tasks/${taskId}`, {
            headers: { Origin: origin },
            data: { version: task.version, status: "cancelled" },
          })
        ).status(),
      ).toBe(200);
      writeFileSync(
        `${evidence}/task-cleanup.json`,
        JSON.stringify({ id: taskId, status: "cancelled" }, null, 2),
      );
    }
    await prefs(context.request, me.prefs);
  }
});
test("head: invitation, acceptance, login, role change, password reset and disable on stand", async ({
  page,
  context,
  browser,
}) => {
  await login(context, "head");
  const userLogin = `p12-${Date.now()}`;
  const initialPassword = randomBytes(24).toString("base64url");
  const changedPassword = randomBytes(24).toString("base64url");
  let userId: string | undefined;
  let newcomer: BrowserContext | undefined;
  try {
    await page.goto("/settings");
    await settingsTab(page, "users");
    await page.getByRole("button", { name: t.invite, exact: true }).click();
    let dialog = page.getByRole("dialog");
    await dialog
      .getByLabel(t.person, { exact: true })
      .fill("P12 проверка приглашения");
    await dialog.getByLabel(t.login, { exact: true }).fill(userLogin);
    const create = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/admin/users") && r.request().method() === "POST",
    );
    await dialog.getByRole("button", { name: t.save, exact: true }).click();
    const response = await create;
    expect(response.status()).toBe(201);
    userId = (await response.json()).user.id;
    const link = await page
      .getByRole("textbox", { name: t.link, exact: true })
      .innerText();
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await page.getByRole("button", { name: t.copy, exact: true }).click();
    expect(
      (await page.evaluate(() => navigator.clipboard.readText())) === link,
    ).toBe(true);
    // Never screenshot the invitation or retain its secret in artifacts.
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.close, exact: true })
      .click();
    await expect(
      page.getByRole("textbox", { name: t.link, exact: true }),
    ).toHaveCount(0);
    newcomer = await browser.newContext({
      baseURL: origin,
      serviceWorkers: "block",
    });
    const userPage = await newcomer.newPage();
    await userPage.goto(link);
    await userPage
      .getByLabel(s.newPassword, { exact: true })
      .fill(initialPassword);
    await userPage.getByRole("button", { name: s.accept, exact: true }).click();
    await expect(
      userPage.getByRole("link", { name: s.sections.settings, exact: true }),
    ).toBeVisible();
    expect(new URL(userPage.url()).hash).toBe("");
    const newSession = await newcomer.request.post(
      `${origin}/api/auth/local/login`,
      {
        headers: { Origin: origin },
        data: { login: userLogin, password: initialPassword },
      },
    );
    expect(newSession.status()).toBe(200);
    await userPage.goto("/settings");
    for (const [label, option] of [
      [s.theme, s.themes.dark],
      [copy3.density, copy3.densities.compact],
    ]) {
      await userPage
        .getByRole("combobox", { name: label, exact: true })
        .click();
      await userPage.getByRole("option", { name: option, exact: true }).click();
    }
    await userPage
      .getByRole("button", { name: copy3.accents.blue, exact: true })
      .click();
    await expect
      .poll(async () => {
        const current = await (
          await newcomer!.request.get(`${origin}/api/v3/me`)
        ).json();
        return [
          current.prefs.theme,
          current.prefs.density,
          current.prefs.direction,
          current.prefs.accent,
        ].join(":");
      })
      .toBe("dark:compact:b:blue");
    await userPage
      .getByRole("button", { name: s.passwordTitle, exact: true })
      .click();
    await userPage
      .getByLabel(s.oldPassword, { exact: true })
      .fill(initialPassword);
    await userPage
      .getByLabel(s.newPassword, { exact: true })
      .fill(changedPassword);
    const passwordChanged = userPage.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/auth/password") &&
        r.request().method() === "POST",
    );
    await userPage
      .getByRole("button", { name: s.savePassword, exact: true })
      .click();
    expect((await passwordChanged).status()).toBe(200);
    expect(
      (
        await newcomer.request.post(`${origin}/api/auth/local/login`, {
          headers: { Origin: origin },
          data: { login: userLogin, password: changedPassword },
        })
      ).status(),
    ).toBe(200);
    await page.getByRole("button", { name: t.refresh, exact: true }).click();
    await expect(
      page.getByRole("row").filter({ hasText: userLogin }),
    ).toContainText(t.active);
    const row = page.getByRole("row").filter({ hasText: userLogin });
    await row.getByRole("button", { name: t.changeRoles, exact: true }).click();
    dialog = page.getByRole("dialog");
    await dialog
      .getByRole("checkbox", { name: t.roles.marketplace_manager, exact: true })
      .check();
    await dialog.getByRole("button", { name: t.save, exact: true }).click();
    await expect(row).toContainText(t.roles.marketplace_manager);
    await row.getByRole("button", { name: t.reset, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.confirm, exact: true })
      .click();
    await expect(
      page.getByRole("textbox", { name: t.link, exact: true }),
    ).toBeVisible();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.close, exact: true })
      .click();
    await row.getByRole("button", { name: t.disable, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.confirm, exact: true })
      .click();
    await expect(row).toContainText(t.inactive);
    const disabled = await newcomer.request.post(
      `${origin}/api/auth/local/login`,
      {
        headers: { Origin: origin },
        data: { login: userLogin, password: changedPassword },
      },
    );
    expect(disabled.status()).toBe(401);
    writeFileSync(
      `${evidence}/user-lifecycle.json`,
      JSON.stringify(
        {
          user_id: userId,
          login: userLogin,
          invite_accepted: true,
          login_succeeded: true,
          roles_changed: true,
          password_reset: true,
          password_changed: true,
          appearance_saved: true,
          disabled: true,
        },
        null,
        2,
      ),
    );
  } finally {
    if (userId) {
      const users = await (
        await context.request.get(`${origin}/api/v3/admin/users`)
      ).json();
      const user = users.items.find((u: { id: string }) => u.id === userId);
      if (user?.active)
        expect(
          (
            await context.request.put(
              `${origin}/api/v3/admin/users/${userId}`,
              {
                headers: { Origin: origin },
                data: {
                  version: user.version,
                  roles: user.roles,
                  active: false,
                },
              },
            )
          ).status(),
        ).toBe(200);
    }
    await newcomer?.close();
    await page.evaluate(() => navigator.clipboard.writeText(""));
  }
});
test("personal notification settings roundtrip and terminate only other sessions", async ({
  page,
  context,
  browser,
}) => {
  await login(context, "designer");
  const initial = await (
    await context.request.get(`${origin}/api/v3/settings/notifications`)
  ).json();
  const extra = await browser.newContext();
  await login(extra, "designer");
  try {
    await page.goto("/settings");
    await settingsTab(page, "notifications");
    await page.getByLabel(t.quietStart, { exact: true }).fill("23:00");
    await page.getByLabel(t.quietEnd, { exact: true }).fill("08:00");
    const response = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/settings/notifications") &&
        r.request().method() === "PUT",
    );
    await page.getByRole("button", { name: t.save, exact: true }).click();
    expect((await response).status()).toBe(200);
    await page.reload();
    await settingsTab(page, "notifications");
    await expect(page.getByLabel(t.quietStart, { exact: true })).toHaveValue(
      "23:00",
    );
    await settingsTab(page, "sessions");
    await page.getByRole("button", { name: t.endOthers, exact: true }).click();
    const revoked = page.waitForResponse((r) =>
      r.url().endsWith("/v3/settings/sessions/revoke-others"),
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.confirm, exact: true })
      .click();
    expect((await revoked).status()).toBe(200);
    expect((await extra.request.get(`${origin}/api/v3/me`)).status()).toBe(401);
    expect((await context.request.get(`${origin}/api/v3/me`)).status()).toBe(
      200,
    );
  } finally {
    const current = await (
      await context.request.get(`${origin}/api/v3/settings/notifications`)
    ).json();
    expect(
      (
        await context.request.put(`${origin}/api/v3/settings/notifications`, {
          headers: { Origin: origin },
          data: {
            ...initial.preferences,
            version: current.preferences.version,
          },
        })
      ).status(),
    ).toBe(200);
    await extra.close();
  }
});
for (const role of ["manager", "designer"] as const)
  test(`${role}: role-safe screens and direct API denial`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    await page.goto("/supply");
    await expect(
      page.getByRole("tab", { name: t.tabs.replenishment, exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: new RegExp(`^${t.createTask}`) }),
    ).toHaveCount(0);
    for (const id of ["stock", "marketplace", "stuck", "turnover"] as const)
      await supplyTab(page, id);
    await settings(page);
    await expect(
      page.getByRole("link", { name: t.settingsTabs.users, exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("link", { name: t.settingsTabs.audit, exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("link", { name: t.settingsTabs.automation, exact: true }),
    ).toHaveCount(0);
    for (const id of [
      "profile",
      "integrations",
      "notifications",
      "sessions",
    ] as const)
      await settingsTab(page, id);
    for (const path of [
      "/v3/admin/users",
      "/v3/supply/replenishment",
      "/v3/settings/audit",
      "/v3/settings/automation",
    ])
      expect((await context.request.get(`${origin}/api${path}`)).status()).toBe(
        403,
      );
  });
test("axe all screens × light/dark × three densities; responsive evidence and cached navigation", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  const checks: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context.request, {
          ...me.prefs,
          theme,
          density,
          open_tabs: [],
        });
        await page.goto("/supply");
        for (const id of Object.keys(t.tabs) as (keyof typeof t.tabs)[]) {
          await supplyTab(page, id);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({
            theme,
            density,
            screen: `supply/${id}`,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
        await settings(page);
        for (const id of Object.keys(
          t.settingsTabs,
        ) as (keyof typeof t.settingsTabs)[]) {
          await settingsTab(page, id);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({
            theme,
            density,
            screen: `settings/${id}`,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
      }
    for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      for (const section of ["supply", "settings"] as const) {
        await page.goto(`/${section}`);
        if (section === "supply") await supplyTab(page, "replenishment");
        else await settingsTab(page, "integrations");
        await page.screenshot({
          path: `${evidence}/live-${section}-dark-spacious-${width}.png`,
        });
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
      }
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("/supply");
    await supplyTab(page, "replenishment");
    await settings(page);
    const elapsed = await page.evaluate(async () => {
      const start = performance.now();
      return new Promise<number>((resolve) => {
        const observer = new MutationObserver(() => {
          if (document.querySelector('[data-p12-tab="replenishment"] table')) {
            observer.disconnect();
            resolve(performance.now() - start);
          }
        });
        observer.observe(document.getElementById("content")!, {
          subtree: true,
          childList: true,
        });
        (
          document.querySelector('a[href="/supply"]') as HTMLAnchorElement
        ).click();
      });
    });
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_transition_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
    for (const [theme, density, width] of [
      ["light", "comfort", 1440],
      ["dark", "spacious", 1920],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto(
        `/lab/screens/products?theme=${theme}&density=${density}&direction=a`,
      );
      await expect(page.getByRole("table")).toBeVisible();
      await page.screenshot({
        path: `${evidence}/prototype-products-${theme}-${density}-${width}.png`,
      });
    }
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(checks, null, 2));
    await prefs(context.request, me.prefs);
  }
});
