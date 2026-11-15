import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
const origin = "http://127.0.0.1:13152";
const evidence = new URL(
  "../../../docs/platform/reports/F5-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [l.slice(0, i), l.slice(i + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(context: BrowserContext, role: string) {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: origin },
      data: {
        login: "stand-" + role,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
  return (await context.request.get(origin + "/api/v3/me")).json();
}
async function downloaded(
  page: Page,
  button: string,
  role: string,
  section: string,
) {
  const pending = page.waitForEvent("download");
  await page.getByRole("button", { name: button, exact: true }).first().click();
  const file = await pending;
  expect(file.suggestedFilename()).toMatch(/.+-.+-.+\.xlsx$/);
  expect(file.suggestedFilename()).toContain(section);
  const path = `/tmp/codex-F5-browser/${role}-${section}.xlsx`;
  await file.saveAs(path);
  const result = spawnSync(
    "/home/vishnia/Foodautoteam-wt/F5/.venv/bin/python",
    [
      "-c",
      `
import sys
from openpyxl import load_workbook
book=load_workbook(sys.argv[1]); meta=dict(book['Условия выгрузки'].values)
assert meta['Автор'] and meta['Время МСК'] and meta['Фильтры']
assert all(c.data_type=='s' for p in book for row in p for c in row if isinstance(c.value,str))
assert all(c.number_format=='#,##0.00\\\\ "₽"' for p in book for row in p for c in row if '₽' in c.number_format)
print(len(book.sheetnames),meta['Количество строк'])
`,
      path,
    ],
    { encoding: "utf8" },
  );
  expect(result.status, result.stderr).toBe(0);
  return {
    filename: file.suggestedFilename(),
    sheetsAndRows: result.stdout.trim(),
  };
}
for (const role of ["head", "manager", "designer"]) {
  test(`${role}: scoped exports, server filenames and literal XLSX cells`, async ({
    context,
    page,
  }) => {
    const me = await login(context, role);
    const files: unknown[] = [];
    await page.goto("/tasks");
    files.push(await downloaded(page, "Выгрузить xlsx", role, "задачи"));
    const request = {
      headers: { Origin: origin },
      data: { kind: "expenses", months: "2026-10" },
    };
    const finance = await context.request.post(
      origin + "/api/v3/finance/export",
      request,
    );
    expect(finance.status()).toBe(
      me.permissions.includes("finance.read") ? 200 : 403,
    );
    if (me.permissions.includes("sales.read")) {
      await page.goto("/sales");
      files.push(await downloaded(page, "Скачать xlsx", role, "продажи"));
    }
    await page.goto("/products");
    files.push(await downloaded(page, "Полная выгрузка xlsx", role, "товары"));
    if (me.permissions.includes("finance.read")) {
      for (const tab of ["pnl", "expenses", "marketplace"]) {
        await page.goto("/finance?tab=" + tab);
        files.push(await downloaded(page, "Скачать XLSX", role, "финансы"));
      }
    }
    writeFileSync(
      evidence + role + "-downloads.json",
      JSON.stringify(files, null, 2) + "\n",
    );
  });
}
test("shared export control: themes, densities and three viewport widths", async ({
  context,
  page,
}) => {
  const me = await login(context, "head");
  const audits: unknown[] = [];
  try {
    for (const theme of ["light", "dark"])
      for (const density of ["compact", "comfort", "spacious"]) {
        expect(
          (
            await context.request.put(origin + "/api/v3/me/prefs", {
              headers: { Origin: origin },
              data: { ...me.prefs, theme, density },
            })
          ).status(),
        ).toBe(200);
        await page.goto("/tasks");
        await expect(
          page.getByRole("button", { name: "Выгрузить xlsx", exact: true }),
        ).toBeVisible();
        const results = await new AxeBuilder({ page })
          .include(".p17-output")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        expect(results.violations).toEqual([]);
        audits.push({ theme, density, violations: results.violations.length });
      }
    await context.request.put(origin + "/api/v3/me/prefs", {
      headers: { Origin: origin },
      data: { ...me.prefs, theme: "light", density: "comfort" },
    });
    await page.goto("/tasks");
    for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.screenshot({ path: evidence + `export-control-${width}.png` });
    }
  } finally {
    await context.request.put(origin + "/api/v3/me/prefs", {
      headers: { Origin: origin },
      data: me.prefs,
    });
  }
  writeFileSync(
    evidence + "accessibility.json",
    JSON.stringify(audits, null, 2) + "\n",
  );
});

test("chart snapshot: descriptive filename and XLSX formats", async ({
  context,
  page,
}) => {
  await login(context, "head");
  await page.goto("/sales");
  await page.locator(".chart-export summary").first().click();
  const file = await downloaded(
    page,
    "Скачать XLSX · снимок экрана",
    "head",
    "графики",
  );
  expect(file.filename).toContain("снимок-экрана");
  writeFileSync(
    evidence + "chart-download.json",
    JSON.stringify(file, null, 2) + "\n",
  );
});
