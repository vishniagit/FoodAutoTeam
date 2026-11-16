import {
  test,
  expect,
  type BrowserContext,
  type Page,
  type Locator,
} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const origin = "http://127.0.0.1:13170";
const evidence = new URL(
  "../../../docs/platform/reports/R3-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
test.beforeAll(async ({ request }) => {
  await expect
    .poll(
      async () => {
        try {
          return (await request.get(`${origin}/api/health`)).status();
        } catch {
          return 0;
        }
      },
      { timeout: 30000 },
    )
    .toBe(200);
});
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const i = line.indexOf("=");
      return [line.slice(0, i), line.slice(i + 1).replace(/^["']|["']$/g, "")];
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
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  // Only the disposable clone is changed. Suppress tours without exposing credentials.
  await context.request.put(`${origin}/api/v3/me/prefs`, {
    headers: { Origin: origin },
    data: {
      ...me.prefs,
      open_tabs: [],
      reduced_motion: true,
      help_progress: {
        ...me.prefs.help_progress,
        "shell-v1": "skipped",
        "reports-v1": "skipped",
      },
    },
  });
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return ["127.0.0.1", "localhost"].includes(url.hostname) ||
      ["data:", "blob:"].includes(url.protocol)
      ? route.continue()
      : route.abort();
  });
  return me;
}
async function choose(page: Page | Locator, name: string, value: string) {
  await page.getByRole("combobox", { name, exact: true }).click();
  const root = "page" in page ? page.page() : page;
  await root.getByRole("option", { name: value, exact: true }).click();
}
async function settle(page: Page) {
  await expect(page.locator("[data-testid=reports-screen]")).toBeVisible();
  await expect(page.locator("main .skeleton-wrap")).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
}
async function doc(context: BrowserContext, path: string) {
  const response = await context.request.get(`${origin}/api/v3${path}`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}
async function post(context: BrowserContext, path: string, data: unknown) {
  const response = await context.request.post(`${origin}/api/v3${path}`, {
    headers: { Origin: origin },
    data,
  });
  expect(response.ok(), `POST ${path}: ${response.status()}`).toBeTruthy();
  return response.json();
}
for (const role of ["head", "manager", "designer"]) {
  test(`${role}: three steps, rule persistence and allowed starters`, async ({
    context,
    page,
  }) => {
    const me = await login(context, role);
    await page.goto("/reports?tab=builder");
    await settle(page);
    await expect(page.locator(".r3-step")).toHaveCount(3);
    await page.locator(".r3-metrics > summary").click();
    await page
      .getByRole("searchbox", { name: "Найти метрику" })
      .fill("Продано");
    await page.getByRole("checkbox", { name: "Продано", exact: true }).check();
    await page.getByRole("checkbox", { name: "Площадка", exact: true }).check();
    await choose(page, "Правило периода", "30 дней");
    await page.getByRole("tab", { name: "Столбцы", exact: true }).click();
    await page
      .getByRole("textbox", { name: "Название отчёта" })
      .fill(`R3 ${role}: правило 30 дней`);
    await expect(page.locator("[data-testid=report-result]")).toBeVisible();
    if (me.permissions.includes("reports.write")) {
      const saving = page.waitForResponse(
        (response) =>
          response.url().endsWith("/api/v3/reports") &&
          response.request().method() === "POST",
      );
      await page
        .getByRole("button", { name: "Сохранить отчёт", exact: true })
        .click();
      const saved = await (await saving).json();
      expect(saved.query.period.relative).toBe("last_30_days");
      await page.goto(`/reports/${saved.id}`);
      await settle(page);
      await expect(
        page.getByRole("combobox", { name: "Правило периода" }),
      ).toHaveText("30 дней");
      expect(
        (await doc(context, `/reports/${saved.id}`)).query.period.relative,
      ).toBe("last_30_days");
      await expect(page.locator(".r3-report-result .chart-views")).toBeHidden();
      if (role === "head") {
        await page
          .getByRole("button", { name: "Расписание", exact: true })
          .click();
        await expect(page.getByRole("dialog")).toBeVisible();
        await page.keyboard.press("Escape");
        await page
          .getByRole("button", { name: "В дашборд", exact: true })
          .click();
        await expect(
          page.getByRole("dialog", { name: "В дашборд" }),
        ).toBeVisible();
        await page
          .getByRole("button", { name: "Добавить", exact: true })
          .click();
        await expect(page.locator("[data-dashboard-id]")).toBeVisible();
        await expect(
          page.locator("[data-dashboard-id] [data-testid=report-result]"),
        ).toHaveCount(1);
      }
    }
    await page.goto("/reports?tab=dashboards");
    await settle(page);
    const starters = await doc(context, "/dashboards/starters");
    if (role !== "head") {
      expect(
        starters.items.some(
          (item: { key: string }) => item.key === "finance_month",
        ),
      ).toBe(false);
      await expect(
        page.getByText("Финансы: месяц", { exact: true }),
      ).toHaveCount(0);
    }
    await expect(
      page.getByRole("heading", { name: "Начать с шаблона" }),
    ).toBeVisible();
  });
}
test("head: starter, one data request, own period, drag, width, CAS, export", async ({
  context,
  page,
}) => {
  await login(context);
  await page.goto("/reports?tab=dashboards");
  await settle(page);
  let dataRequests = 0;
  page.on("request", (request) => {
    if (/\/api\/v3\/dashboards\/[^/]+\/data$/.test(request.url()))
      dataRequests++;
  });
  const createdResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/dashboards/starters/sales_week") &&
      response.request().method() === "POST",
  );
  await page
    .locator(".card")
    .filter({
      has: page.getByRole("heading", { name: "Продажи: неделя", exact: true }),
    })
    .getByRole("button", { name: "Создать дашборд" })
    .click();
  const created = await (await createdResponse).json();
  await expect(page.locator("[data-testid=report-result]")).toHaveCount(4);
  expect(dataRequests).toBe(1);
  const before = dataRequests;
  await choose(page, "Правило периода", "30 дней");
  await expect.poll(() => dataRequests).toBe(before + 1);
  const savingDashboard = page.waitForResponse(
    (response) =>
      response.request().method() === "PUT" &&
      response.url().endsWith(`/dashboards/${created.id}`),
  );
  await page
    .getByRole("button", { name: "Сохранить дашборд", exact: true })
    .click();
  expect((await savingDashboard).ok()).toBeTruthy();
  await expect(
    page.getByRole("button", { name: "Сохранить дашборд", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Править дашборд" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Править дашборд" }).click();
  const first = page.locator("[data-widget-index='0']");
  await first
    .getByRole("textbox", { name: "Заголовок виджета" })
    .fill("Собственный период");
  await choose(
    page.locator("[data-widget-index='0']"),
    "Правило периода",
    "7 дней",
  );
  const firstBlock = page.locator("[data-block='widget:0']");
  const secondBlock = page.locator("[data-block='widget:1']");
  const transfer = await page.evaluateHandle(() => new DataTransfer());
  await firstBlock
    .getByRole("button", {
      name: "Переместить: Собственный период",
      exact: true,
    })
    .dispatchEvent("dragstart", { dataTransfer: transfer });
  await secondBlock.dispatchEvent("dragover", { dataTransfer: transfer });
  await secondBlock.dispatchEvent("drop", { dataTransfer: transfer });
  await choose(firstBlock, "Ширина блока: Собственный период", "1/2 строки");
  const savingLayout = page.waitForResponse(
    (response) =>
      response.request().method() === "PUT" &&
      response.url().endsWith(`/dashboards/${created.id}`),
  );
  await page
    .getByRole("button", { name: "Сохранить дашборд", exact: true })
    .click();
  expect((await savingLayout).ok()).toBeTruthy();
  await expect(
    page.getByRole("button", { name: "Сохранить дашборд", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Править дашборд" }),
  ).toBeVisible();
  const saved = await doc(context, `/dashboards/${created.id}`);
  expect(saved.period.relative).toBe("last_30_days");
  const own = saved.widgets.find(
    (widget: { title: string }) => widget.title === "Собственный период",
  );
  expect(own.period.relative).toBe("last_7_days");
  expect(own.width).toBe(6);
  expect(saved.widgets[0].report_id).not.toBe(created.widgets[0].report_id);
  await page.reload();
  await settle(page);
  await expect(page.locator("[data-testid=report-result]")).toHaveCount(4);
  expect((await doc(context, `/dashboards/${created.id}`)).widgets).toEqual(
    saved.widgets,
  );
  await expect(page.getByText("Свой период", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Выгрузить", exact: true }).click();
  await (await download).saveAs("/tmp/codex-R3-work/dashboard.xlsx");
  await page.getByRole("button", { name: "Править дашборд" }).click();
  await page
    .getByRole("textbox", { name: "Название дашборда" })
    .fill("Черновик после конфликта");
  const concurrent = await context.request.put(
    `${origin}/api/v3/dashboards/${created.id}`,
    {
      headers: { Origin: origin },
      data: {
        name: "Изменено параллельно",
        version: saved.version,
        widgets: saved.widgets,
        period: saved.period,
        acl: saved.acl,
      },
    },
  );
  expect(concurrent.ok()).toBeTruthy();
  await page
    .getByRole("button", { name: "Сохранить дашборд", exact: true })
    .click();
  await expect(page.getByText(/Ваш черновик сохранён на экране/)).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Название дашборда" }),
  ).toHaveValue("Черновик после конфликта");
  await page
    .getByRole("button", { name: "Загрузить актуальную версию" })
    .click();
  await expect(
    page.getByRole("textbox", { name: "Название дашборда" }),
  ).toHaveValue("Изменено параллельно");
  writeFileSync(
    `${evidence}/workflow.json`,
    JSON.stringify(
      {
        dashboard: created.id,
        saved,
        oneInitialDataRequest: true,
        conflictPreservedDraft: true,
      },
      null,
      2,
    ),
  );
});
test("widget failure stays local", async ({ context, page }) => {
  await login(context);
  const query = {
    source: "system",
    metrics: ["units"],
    dimensions: ["provider"],
    period: { since: "2026-10-01", until: "2026-10-31" },
  };
  const good = await post(context, "/reports", {
    name: "Рабочий отчёт R3",
    query,
    kind: "bar",
  });
  const bad = await post(context, "/reports", {
    name: "Удалённый отчёт R3",
    query,
    kind: "table",
  });
  const dash = await post(context, "/dashboards", {
    name: "Ошибки виджетов R3",
    widgets: [
      { report_id: good.id, width: 6 },
      { report_id: bad.id, x: 6, width: 6 },
    ],
  });
  const removed = await context.request.delete(
    `${origin}/api/v3/reports/${bad.id}`,
    { headers: { Origin: origin }, data: { version: bad.version } },
  );
  expect(removed.ok()).toBeTruthy();
  await page.goto(`/reports?tab=dashboards&dashboard=${dash.id}`);
  await settle(page);
  await expect(
    page.locator("[data-widget-index='0'] [data-testid=report-result]"),
  ).toBeVisible();
  await expect(
    page.locator("[data-widget-index='1'] [role=alert]"),
  ).toBeVisible();
});
test("visual matrix and axe: list, builder, dashboard, edit", async ({
  context,
  page,
}) => {
  await login(context);
  const starter = await post(context, "/dashboards/starters/sales_week", {});
  const axe: unknown[] = [];
  for (const theme of ["light", "dark"])
    for (const width of [1440, 1920, 390]) {
      await context.route("**/api/v3/me", async (route) => {
        const response = await route.fetch();
        const me = await response.json();
        me.prefs = {
          ...me.prefs,
          theme,
          density: "comfort",
          help_progress: {
            ...me.prefs.help_progress,
            "shell-v1": "skipped",
            "reports-v1": "skipped",
          },
        };
        await route.fulfill({ response, json: me });
      });
      await page.setViewportSize({ width, height: 1000 });
      for (const [screen, path] of [
        ["builder", "/reports?tab=builder&template=orders"],
        ["list", "/reports?tab=dashboards"],
        ["dashboard", `/reports?tab=dashboards&dashboard=${starter.id}`],
      ]) {
        await page.goto(path);
        await settle(page);
        if (screen === "dashboard")
          await expect(page.locator("[data-testid=report-result]")).toHaveCount(
            4,
          );
        await page.screenshot({
          path: `${evidence}/${screen}-${width}-${theme}.png`,
          fullPage: true,
        });
        const result = await new AxeBuilder({ page }).analyze();
        axe.push({ screen, width, theme, violations: result.violations });
        expect(result.violations).toEqual([]);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
        ).toBeTruthy();
      }
      await context.unroute("**/api/v3/me");
    }
  for (const theme of ["light", "dark"])
    for (const density of ["compact", "comfort", "spacious"]) {
      await context.route("**/api/v3/me", async (route) => {
        const response = await route.fetch();
        const me = await response.json();
        me.prefs = { ...me.prefs, theme, density };
        await route.fulfill({ response, json: me });
      });
      await page.setViewportSize({ width: 1440, height: 1000 });
      await page.goto(`/reports?tab=dashboards&dashboard=${starter.id}`);
      await settle(page);
      await page.getByRole("button", { name: "Править дашборд" }).click();
      const result = await new AxeBuilder({ page }).analyze();
      axe.push({
        screen: "edit",
        theme,
        density,
        violations: result.violations,
      });
      expect(result.violations).toEqual([]);
      await context.unroute("**/api/v3/me");
    }
  writeFileSync(`${evidence}/axe.json`, JSON.stringify(axe, null, 2));
});

test("empty result offers all four examples", async ({ context, page }) => {
  await login(context);
  await page.goto("/reports?tab=builder&template=orders");
  await settle(page);
  await choose(page, "Правило периода", "Свои даты");
  await page.getByLabel("С даты", { exact: true }).fill("2000-01-01");
  await page.getByLabel("По дату", { exact: true }).fill("2000-01-02");
  await expect(page.locator(".r3-result .r3-examples button")).toHaveCount(4);
  await page
    .getByRole("button", { name: "Продажи по дням", exact: true })
    .click();
  await expect(
    page.getByRole("combobox", { name: "Правило периода" }),
  ).toHaveText("30 дней");
  await expect(page.locator("[data-testid=report-result]")).toBeVisible();
});
