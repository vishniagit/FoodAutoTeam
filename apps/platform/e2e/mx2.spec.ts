import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const origin = "http://127.0.0.1:13282";
const report = fileURLToPath(
  new URL("../../../docs/platform/reports/MX2-shots/", import.meta.url),
);
const ownerXlsx = fileURLToPath(
  new URL("../../../.mx2-data/matrix-sanitized.xlsx", import.meta.url),
);
const archiveXlsx = join(process.env.TMPDIR ?? "", "archive.xlsx");
const name = "Название из матрицы";
const marketplaceTitle = "Заголовок WB";
const matrix = "/products?tab=matrix";

async function signIn(context: BrowserContext, role: string, theme: string) {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  const headers = { Origin: origin };
  const login = await context.request.post(origin + "/api/auth/local/login", {
    headers,
    data: { login: "mx2-" + role, password: fixturePassword() },
  });
  expect(login.status()).toBe(200);
  const prefs = await context.request.put(origin + "/api/v3/me/prefs", {
    headers,
    data: {
      theme,
      reduced_motion: true,
      onboarding: { dismissed: true },
      help_progress: Object.fromEntries(
        [
          "shell",
          "home",
          "products",
          "sales",
          "feedback",
          "supply",
          "settings",
          "reports",
          "autopilot",
        ].map((screen) => [screen + "-v1", "skipped"]),
      ),
    },
  });
  expect(prefs.status()).toBe(200);
}

async function screenshot(page: Page, key: string) {
  mkdirSync(report, { recursive: true });
  await page.screenshot({
    path: join(report, key + ".png"),
    animations: "disabled",
  });
}

async function json(page: Page, path: string) {
  const response = await page.request.get(origin + "/api" + path);
  expect(response.status(), path).toBe(200);
  return response.json();
}

async function openMatrix(page: Page) {
  await page.goto(matrix);
  await expect(
    page.getByRole("button", { name: "Сверить матрицу и статусы" }),
  ).toBeVisible();
}

async function upload(page: Page, path: string) {
  await page.locator('input[type="file"][accept=".xlsx"]').setInputFiles(path);
  const dialog = page.getByRole("dialog", { name: "Расхождения матрицы и статусов" });
  await expect(dialog).toBeVisible();
  const statuses = dialog
    .locator("details")
    .filter({ has: page.locator("summary").filter({ hasText: /^Статусы/ }) });
  await expect(statuses).toBeVisible();
  await expect(statuses.getByRole("checkbox", { checked: true })).toHaveCount(
    0,
  );
  await statuses.locator("summary").scrollIntoViewIfNeeded();
  return { dialog, statuses };
}

test("matrix status preview and first launch with local sales, feedback and actions", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await signIn(context, "head", "light");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("response", (response) => {
    if (
      response.status() >= 500 &&
      new URL(response.url()).pathname.startsWith("/api/")
    ) {
      failures.push(`${response.status()} ${new URL(response.url()).pathname}`);
    }
  });

  for (const [path, endpoint, key] of [
    ["/sales?tab=abc", "/v3/sales/abc", "05-sales"],
    ["/feedback", "/v3/feedback", "06-feedback"],
    ["/autopilot?tab=queue", "/v3/actions", "07-actions"],
    [
      "/reports?tab=marketplaces",
      "/v3/reports/marketplace-analytics/wb/snapshot",
      "08-reports",
    ],
    ["/supply?tab=stock", "/v3/supply/stock", "09-stock"],
    [
      "/products/mx2-item?tab=audit",
      "/v3/products/audit?category=" + encodeURIComponent("Проверка MX2"),
      "10-product-audit",
    ],
    [
      "/sales?tab=funnel&period=7d&provider=wb",
      "/v3/sales/funnel?period=7d&provider=wb",
      "11-funnel",
    ],
  ]) {
    const data = await json(page, endpoint);
    const wire = JSON.stringify(
      endpoint === "/v3/actions"
        ? data.items.map((item: { preview: unknown }) => item.preview)
        : data,
    );
    expect(wire, endpoint).toContain(name);
    expect(wire, endpoint).not.toContain(marketplaceTitle);
    await page.goto(path);
    await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
    await screenshot(page, key);
  }
  await page.goto("/reports/mx2-report");
  await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
  await screenshot(page, "13-report-builder");

  await openMatrix(page);
  const { dialog, statuses } = await upload(page, ownerXlsx);
  const restore = statuses
    .getByRole("checkbox", { name: /Вернуть в работу/ })
    .first();
  const pause = statuses.getByRole("checkbox", { name: /На паузу/ }).first();
  await expect(restore).toBeVisible();
  await expect(pause).toBeVisible();
  await expect(statuses.getByText(/Сезонность/).first()).toBeVisible();
  await expect(dialog.getByRole("checkbox", { checked: true })).toHaveCount(0);
  await screenshot(page, "01-owner-preview");
  const resumeCode = (await restore.getAttribute("aria-label"))?.split(
    " · ",
  )[0];
  const pauseCode = (await pause.getAttribute("aria-label"))?.split(" · ")[0];
  await restore.check();
  await pause.check();
  await dialog.getByRole("button", { name: "Применить", exact: true }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Изменения применены (2)" }),
  ).toBeVisible();
  await screenshot(page, "02-season-and-pause");
  const resumed = (
    await json(page, `/v3/products/matrix?only_issues=false&q=${resumeCode}`)
  ).items[0];
  const paused = (
    await json(page, `/v3/products/matrix?only_issues=false&q=${pauseCode}`)
  ).items[0];
  expect(resumed.status).toBe("active");
  expect(paused.status).toBe("paused");
  expect(paused.status_reason).toBe("Другое");
  expect(paused.status_note).toContain("Статус в матрице");

  const historical = await json(page, "/v3/sales/abc");
  expect(
    historical.items.some((row: { id: string }) => row.id === "mx2-item"),
  ).toBeTruthy();
  const orderBefore = await json(page, "/v3/supply/replenishment");
  expect(JSON.stringify(orderBefore)).toContain(name);
  const archive = await upload(page, archiveXlsx);
  await expect(
    archive.statuses.getByText("Есть продажи за последние 14 дней"),
  ).toBeVisible();
  await expect(
    archive.statuses.getByText(/Компонент рабочих наборов/),
  ).toBeVisible();
  await screenshot(page, "03-archive-preview");
  await archive.statuses.getByRole("checkbox", { name: /В архив/ }).check();
  await archive.dialog
    .getByRole("button", { name: "Применить", exact: true })
    .click();
  await expect(
    page.getByRole("status").filter({ hasText: "Изменения применены (1)" }),
  ).toBeVisible();
  const lifecycle = await json(
    page,
    "/v3/products/catalog/items/mx2-item/status-history",
  );
  expect(lifecycle.current).toMatchObject({
    status: "archived",
    reason: "discontinued",
  });
  expect(lifecycle.items[0]).toMatchObject({
    from: "active",
    to: "archived",
    reason: "discontinued",
  });
  const registry = await json(page, "/v3/products?q=MX2-ITEM");
  expect(registry.items).toHaveLength(0);
  expect(
    JSON.stringify(await json(page, "/v3/supply/replenishment")),
  ).not.toContain(name);
  const after = await json(page, "/v3/sales/abc");
  expect(
    after.items.find((row: { id: string }) => row.id === "mx2-item"),
  ).toMatchObject(
    historical.items.find((row: { id: string }) => row.id === "mx2-item"),
  );
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Скачать матрицу" }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe("slimteam-matrix.xlsx");
  await download.saveAs(join(process.env.TMPDIR ?? "", "export.xlsx"));
  await page.getByRole("link", { name: "Открыть журнал" }).click();
  await expect(page).toHaveURL(/settings.*tab=audit/);
  await expect(
    page.getByText("Применил изменения из матрицы").first(),
  ).toBeVisible();
  await expect(page.getByText("Отправил товар в архив")).toBeVisible();
  await screenshot(page, "04-journal");
  await page.goto("/supply?tab=replenishment");
  await expect(page.getByRole("tab", { name: "Что заказать" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.getByPlaceholder("Название или код").fill("MX2-ITEM");
  await expect(page.getByText(name, { exact: true })).toHaveCount(0);
  await screenshot(page, "12-replenishment-after");
  expect(failures).toEqual([]);
});

for (const role of ["head", "manager"]) {
  for (const width of [1440, 390]) {
    for (const theme of ["light", "dark"]) {
      test(`${role} · ${width} · ${theme}`, async ({ context, page }) => {
        await page.setViewportSize({
          width,
          height: width === 390 ? 844 : 1000,
        });
        await signIn(context, role, theme);
        await openMatrix(page);
        const issues = page.getByRole("checkbox", {
          name: "Только расхождения",
        });
        if (await issues.isChecked()) await issues.uncheck();
        const pages = await Promise.all(
          [0, 50, 100, 150].map((offset) =>
            json(page, `/v3/products/matrix?only_issues=false&offset=${offset}`),
          ),
        );
        const longest = pages.flatMap((page) => page.items).sort(
          (a, b) => b.name.length - a.name.length,
        )[0];
        await page.getByRole("searchbox").fill(longest.code);
        const row = page
          .getByRole("row")
          .filter({ hasText: longest.name })
          .first();
        await expect(row).toBeVisible();
        if (width === 390) {
          const productCell = row
            .locator("td")
            .filter({ hasText: longest.name })
            .first();
          const next = productCell.locator("+ td");
          const cell = await productCell.boundingBox();
          const nextCell = await next.boundingBox();
          expect(
            cell && nextCell && cell.y + cell.height <= nextCell.y + 1,
          ).toBeTruthy();
          expect(
            await page.evaluate(() => document.documentElement.scrollWidth),
          ).toBeLessThanOrEqual(390);
        }
        const a11y = await new AxeBuilder({ page })
          .include(".mx-table-scroll")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        expect(a11y.violations.map(({ id }) => id)).toEqual([]);
        await row.scrollIntoViewIfNeeded();
        await screenshot(page, `matrix-${role}-${width}-${theme}`);
      });
    }
  }
}
