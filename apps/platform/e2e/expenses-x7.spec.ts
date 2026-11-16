import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { f } from "../src/sections/finance/copy";
import { x7 as t } from "../src/sections/finance/x7-copy";
const russianDate = (value: string) => value.split("-").reverse().join(".");
import { moscowDate } from "../src/sections/finance/model";
const evidence = new URL(
  "../../../docs/platform/reports/X7-evidence/",
  import.meta.url,
).pathname;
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
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page
    .getByLabel(s.username, { exact: true })
    .fill(role === "finance" ? "stand-x7-finance" : `stand-${role}`);
  await page.locator('input[name="password"]').evaluate(
    (el, password) => {
      (el as HTMLInputElement).value = password;
    },
    accounts[
      `STAND_${role === "finance" ? "HEAD" : role.toUpperCase()}_PASSWORD`
    ],
  );
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/auth/local/login") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: s.login, exact: true }).click();
  expect((await response).status()).toBe(200);
  await expect(
    page.getByRole("navigation", { name: s.navigation }),
  ).toBeVisible();
  const me = await (await page.request.get("/api/v3/me")).json();
  const saved = await page.request.put("/api/v3/me/prefs", {
    headers: { origin: "http://127.0.0.1:13174" },
    data: {
      ...me.prefs,
      help_progress: {
        ...me.prefs.help_progress,
        "shell-v1": "skipped",
        "finance-v1": "skipped",
      },
    },
  });
  expect(saved.status()).toBe(200);
}
async function choose(
  page: Page,
  label: string,
  name: string,
  scope = page.locator("body"),
) {
  await scope.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name, exact: true }).click();
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "finance"])
  test(`${role}: keyboard entry, recurring, rule, five suggestions and P&L`, async ({
    page,
    context,
  }) => {
    await login(page, role);
    const marker = `X7-${role}-${Date.now()}`;
    const today = moscowDate();
    const month = today.slice(0, 7);
    await page.goto(`/finance?tab=expenses&months=${month}`);
    const quick = page.getByRole("region", { name: t.quick });
    await expect(quick).toBeVisible();
    const created: string[] = [];
    for (let i = 0; i < 3; i++) {
      await page.keyboard.press("Control+n");
      await expect(quick.getByLabel(f.amount, { exact: true })).toBeFocused();
      await page.keyboard.type("12,34");
      await page.keyboard.press("Tab");
      await expect(
        quick.getByRole("combobox", { name: f.category, exact: true }),
      ).toBeFocused();
      await choose(page, f.category, "Аренда", quick);
      await quick.getByLabel(f.counterparty, { exact: true }).fill(marker);
      await quick
        .getByLabel(f.comment, { exact: true })
        .fill(`Платёж ${i + 1}`);
      const save = page.waitForResponse(
        (r) =>
          r.url().endsWith("/v3/expenses") && r.request().method() === "POST",
      );
      await quick.getByLabel(f.comment, { exact: true }).press("Enter");
      const response = await save;
      expect(response.status()).toBe(201);
      created.push((await response.json()).id);
      await expect(quick.getByLabel(f.amount, { exact: true })).toHaveValue("");
    }
    await quick.getByRole("button", { name: t.repeat }).click();
    await expect(quick.getByLabel(f.amount, { exact: true })).toHaveValue(
      "12.34",
    );
    await expect(quick.getByLabel(f.date, { exact: true })).toHaveValue(
      russianDate(today),
    );
    await page.goto(
      `/finance?tab=expenses&months=${month}&expense=${created[0]}`,
    );
    await page.getByRole("button", { name: t.regular, exact: true }).click();
    const dialog = page.getByRole("dialog", { name: t.newRecurring });
    await dialog.getByLabel(t.starts, { exact: true }).fill("01.12.2026");
    await dialog.getByLabel(t.ends, { exact: true }).fill("28.02.2027");
    await dialog.getByLabel(t.day, { exact: true }).fill("5");
    const regular = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/finance/recurring") &&
        r.request().method() === "POST",
    );
    await dialog.getByRole("button", { name: f.save, exact: true }).click();
    expect((await regular).status()).toBe(201);
    const pending: string[] = [];
    for (let i = 0; i < 5; i++) {
      const response = await context.request.post("/api/v3/expenses", {
        headers: { origin: "http://127.0.0.1:13174" },
        data: {
          paid_on: today,
          period: `${month}-01`,
          amount: "12.35",
          account: "manual",
          kind: "unclassified",
          category_code: "",
          counterparty: marker + "-разбор",
          note: "X7 приёмка",
        },
      });
      expect(response.status()).toBe(201);
      pending.push((await response.json()).id);
    }
    await page.goto(`/finance?tab=expenses&months=${month}&expenseTab=review`);
    await page
      .getByLabel(t.reviewSearch, { exact: true })
      .fill(marker + "-разбор");
    for (const id of pending)
      await page
        .getByRole("checkbox", {
          name: `${t.selected}: ${marker}-разбор`,
          exact: true,
        })
        .filter({ visible: true })
        .nth(pending.indexOf(id))
        .check();
    await page.getByRole("button", { name: t.rule, exact: true }).click();
    const rule = page.getByRole("dialog", { name: t.rule });
    await choose(page, f.category, "Аренда", rule);
    await rule.getByRole("button", { name: t.preview, exact: true }).click();
    await expect(rule).toContainText(`${t.affected}: 5`);
    await rule.getByRole("button", { name: t.confirm, exact: true }).click();
    await expect(rule).toHaveCount(0);
    await page
      .getByRole("button", { name: `${t.acceptAll} · 5`, exact: true })
      .click();
    const confirm = page.getByRole("dialog");
    await expect(confirm).toContainText(`${t.selected}: 5`);
    await expect(confirm).toContainText("61,75");
    await confirm.getByRole("button", { name: t.confirm, exact: true }).click();
    await expect(confirm).toHaveCount(0);
    const classified = await context.request.get(
      `/api/v3/expenses/suggestions?ids=${pending.join(",")}`,
    );
    expect(
      (await classified.json()).items.every(
        (item: { expense: { category_code: string; review: boolean } }) =>
          item.expense.category_code === "rent" && !item.expense.review,
      ),
    ).toBe(true);
    await page.goto(`/finance?tab=source&month=${month}&source=company_opex`);
    await page.locator('a[href$="pnl=company_opex"]:visible').click();
    await expect(page).toHaveURL(/tab=expenses/);
    await expect(page).toHaveURL(/pnl=company_opex/);
    await page.goto(
      `/finance?tab=expenses&month=${month}&expense=${created[0]}`,
    );
    await page.getByRole("link", { name: new RegExp(t.pnl) }).click();
    await expect(page).toHaveURL(/source=company_opex/);
    await page.goto(`/finance?tab=expenses&months=${month}`);
    await page.getByRole("region", { name: t.quick }).waitFor();
    await page.screenshot({
      path: `${evidence}${role}-journal-1440-light.png`,
      fullPage: true,
    });
  });
test("manager has no finance navigation or expense access", async ({
  page,
  context,
}) => {
  await login(page, "manager");
  await expect(
    page
      .getByRole("navigation", { name: s.navigation })
      .getByRole("link", { name: s.sections.finance, exact: true }),
  ).toHaveCount(0);
  for (const path of [
    "/v3/finance/recurring",
    "/v3/expenses/suggestions?period=2026-11",
    "/v3/expenses/source-review",
  ])
    expect((await context.request.get("/api" + path)).status()).toBe(403);
  await page.goto("/finance?tab=expenses");
  await expect(page.getByTestId("finance")).toHaveCount(0);
});
test("Ctrl+K creates repeated expenses and attaches a receipt through P22", async ({
  page,
  context,
}) => {
  await login(page, "head");
  await page.goto("/finance?tab=expenses&month=2026-11");
  await page.getByRole("button", { name: t.tabs.journal, exact: true }).click();
  await expect(page.getByRole("region", { name: t.quick })).toBeVisible();
  await page.keyboard.press("Control+k");
  const command = page.getByRole("dialog", { name: s.search, exact: true });
  await command.getByRole("combobox").fill("Новый расход");
  await page.getByRole("option", { name: "Новый расход", exact: true }).click();
  const form = page.getByRole("dialog", { name: "Новый расход", exact: true });
  await form.getByLabel(f.amount, { exact: true }).fill("19,90");
  await choose(page, f.category, "Аренда", form);
  await form.getByLabel(f.counterparty, { exact: true }).fill("X7 чек");
  const payload = {
    name: "x7-receipt.pdf",
    mimeType: "application/pdf",
    buffer: (() => {
      const prefix = "%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n";
      return Buffer.from(
        prefix +
          "xref\n0 2\n0000000000 65535 f \n0000000009 00000 n \ntrailer\n<< /Size 2 /Root 1 0 R >>\nstartxref\n" +
          prefix.length +
          "\n%%EOF\n",
      );
    })(),
  };
  await form.getByLabel(t.receipt, { exact: true }).setInputFiles(payload);
  const saved = page.waitForResponse(
    (r) => r.url().endsWith("/v3/expenses") && r.request().method() === "POST",
  );
  await form.getByLabel(f.comment, { exact: true }).press("Enter");
  const row = await (await saved).json();
  await expect(form.getByLabel(f.amount, { exact: true })).toHaveValue("");
  await expect(form).toBeVisible();
  const files = await context.request.get(
    `/api/v3/files/cash_operation/${row.id}`,
  );
  expect(files.status()).toBe(200);
  expect((await files.json()).attachments).toHaveLength(1);
});
test("expenses accessibility, themes, widths and cached transition", async ({
  page,
}) => {
  await login(page, "head");
  const checks: unknown[] = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await page.setViewportSize({ width: 1440, height: 1000 });
      await page.addInitScript(
        ({ theme, density }) => {
          document.documentElement.dataset.theme = theme;
          document.documentElement.dataset.density = density;
        },
        { theme, density },
      );
      await page.goto("/finance?tab=expenses&month=2026-11");
      await page
        .getByRole("button", { name: t.tabs.journal, exact: true })
        .click();
      await expect(page.getByRole("region", { name: t.quick })).toBeVisible();
      await page.evaluate(
        ({ theme, density }) => {
          document.documentElement.dataset.theme = theme;
          document.documentElement.dataset.density = density;
        },
        { theme, density },
      );
      for (const subtab of [t.tabs.journal, t.tabs.review, t.tabs.recurring]) {
        await page.getByRole("button", { name: subtab, exact: true }).click();
        await page.waitForTimeout(700);
        const result = await new AxeBuilder({ page }).analyze();
        checks.push({ theme, density, subtab, violations: result.violations });
        writeFileSync(`${evidence}axe.json`, JSON.stringify(checks, null, 2));
        console.log(
          `axe ${theme} ${density} ${subtab}: ${result.violations.length}`,
        );
        expect(result.violations).toEqual([]);
      }
      if (density === "comfort")
        for (const width of [1440, 1920, 390]) {
          await page.setViewportSize({ width, height: 1000 });
          await page
            .getByRole("button", { name: t.tabs.journal, exact: true })
            .click();
          await page.screenshot({
            path: `${evidence}journal-${width}-${theme}.png`,
            fullPage: true,
          });
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth + 1,
            ),
          ).toBe(true);
        }
    }
  writeFileSync(`${evidence}axe.json`, JSON.stringify(checks, null, 2));
});
test("review and recurring screenshots, cached transitions and P1 comparison", async ({
  page,
}) => {
  await login(page, "head");
  for (const theme of ["light", "dark"])
    for (const width of [1440, 1920, 390])
      for (const subtab of ["review", "recurring"]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.goto(
          `/finance?tab=expenses&month=2026-10&expenseTab=${subtab}`,
        );
        await expect(
          page.getByRole("button", {
            name: t.tabs[subtab as "review" | "recurring"],
            exact: true,
          }),
        ).toHaveAttribute("aria-pressed", "true");
        await expect(page.locator(".p6-finance .skeleton-wrap:visible")).toHaveCount(0);
        await page.evaluate((theme) => {
          document.documentElement.dataset.theme = theme;
          document.documentElement.dataset.density = "comfort";
        }, theme);
        await page.screenshot({
          path: `${evidence}${subtab}-${width}-${theme}.png`,
        });
      }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/finance?tab=expenses&month=2026-11");
  await page.getByRole("button", { name: t.tabs.journal, exact: true }).click();
  await expect(page.getByRole("region", { name: t.quick })).toBeVisible();
  const samples: number[] = [];
  for (const tab of [t.tabs.recurring, t.tabs.review, t.tabs.recurring]) {
    await page.getByRole("button", { name: tab, exact: true }).click();
    await page.waitForTimeout(300);
    const ms = await page.evaluate(
      ({ label, quick }) =>
        new Promise<number>((resolve) => {
          const button = [...document.querySelectorAll("button")].find(
            (b) => b.checkVisibility() && b.textContent?.trim() === label,
          )!;
          const started = performance.now();
          button.click();
          function check() {
            if (
              [
                ...document.querySelectorAll(`section[aria-label="${quick}"]`),
              ].some((el) => el.checkVisibility())
            )
              resolve(performance.now() - started);
            else if (performance.now() - started > 1000) resolve(1000);
            else requestAnimationFrame(check);
          }
          requestAnimationFrame(check);
        }),
      { label: t.tabs.journal, quick: t.quick },
    );
    samples.push(ms);
  }
  writeFileSync(
    `${evidence}cached-transitions.json`,
    JSON.stringify({ samples_ms: samples, budget_ms: 200 }, null, 2),
  );
  expect(Math.max(...samples)).toBeLessThan(200);
  await page.goto("/lab/screens/pnl");
  await page.waitForTimeout(1300);
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.density = "comfort";
  });
  await page.screenshot({ path: `${evidence}p1-pnl-1440-light.png` });
  await page.goto("/finance?tab=pnl&month=2026-10");
  await page.waitForTimeout(1300);
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.density = "comfort";
  });
  await page.screenshot({ path: `${evidence}live-pnl-1440-light.png` });
});
