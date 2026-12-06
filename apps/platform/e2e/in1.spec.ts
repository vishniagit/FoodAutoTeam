import { expect, test, type Page } from "@playwright/test";
import { quickInput as t } from "../src/i18n/in1-copy";
import { x14 as wizard } from "../src/i18n/x14";
import { waitForScreen } from "./doc-shots";

const origin = process.env.DOC_ORIGIN!;
const postPaths = new Set([
  "/api/v3/supply/procurement/parameters/bulk/preview",
  "/api/v3/supply/procurement/parameters/bulk/apply",
  "/api/v3/imports/inspect",
  "/api/v3/imports/preview",
  "/api/v3/imports/procurement/apply",
  "/api/v3/finance/cost-import/apply",
]);

async function signIn(page: Page, role: "head" | "manager") {
  await page.context().route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (
      url.origin === origin &&
      (["GET", "HEAD"].includes(request.method()) ||
        (request.method() === "POST" && postPaths.has(url.pathname)) ||
        (request.method() === "PUT" && url.pathname === "/api/v3/me/prefs"))
    )
      return route.continue();
    return route.abort("blockedbyclient");
  });
  const login = await page.request.post("/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: `doc-${role}`, password: "doc-local-fixture-only" },
  });
  expect(login.ok()).toBe(true);
}

async function open(page: Page, path: string) {
  await page.goto(path);
  await waitForScreen(page);
  const tour = page.locator(".p23-tour-progress").filter({ visible: true });
  if (await tour.count())
    await tour.getByRole("button", { name: "Пропустить" }).click();
}

async function spreadsheet(
  page: Page,
  file: string,
  content: string,
  target: string,
) {
  await page.getByLabel(wizard.file, { exact: true }).setInputFiles({
    name: file,
    mimeType: "text/csv",
    buffer: Buffer.from(content),
  });
  await page.getByRole("button", { name: wizard.inspect, exact: true }).click();
  await expect(page.getByRole("combobox", { name: wizard.target })).toHaveText(
    target,
  );
  await page.getByRole("button", { name: wizard.next, exact: true }).click();
  await page.getByRole("button", { name: wizard.preview, exact: true }).click();
  await expect(page.getByRole("table", { name: wizard.preview })).toBeVisible();
}

const download = async (page: Page, label: string) => {
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: label, exact: true }).click();
  expect((await file).suggestedFilename()).toMatch(/\.xlsx$/);
};

async function importConfirmed(page: Page) {
  await page
    .getByRole("checkbox", { name: wizard.confirm, exact: true })
    .check();
  await page.getByRole("button", { name: wizard.apply, exact: true }).click();
  await expect(page.getByRole("heading", { name: wizard.saved })).toBeVisible();
}

test("IN1 параметры из Моего дня: фильтр, шаблон, выбор и сохранение пачки", async ({
  page,
}) => {
  await signIn(page, "head");
  await open(page, "/home");
  await download(page, t.parameterTemplate);
  await page
    .getByRole("link", { name: /Товары без параметров закупки/ })
    .click();
  await expect(page).toHaveURL(/\/supply\?tab=parameters&missing=true/);
  await expect(
    page.getByRole("checkbox", { name: t.missingParameters, exact: true }),
  ).toBeChecked();
  const product = page.getByRole("checkbox", {
    name: t.selectProduct("Арахис в кунжуте"),
  });
  const all = page.getByRole("checkbox", { name: t.selectAll });
  await all.check();
  await expect(product).toBeChecked();
  await all.uncheck();
  await product.check();
  await page
    .getByRole("button", { name: t.bulkParameters, exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: t.bulkParameters,
    exact: true,
  });
  await dialog.getByRole("combobox", { name: t.supplier }).click();
  await page
    .getByRole("option", { name: "Северные зёрна", exact: true })
    .click();
  await dialog.getByLabel(t.fields.lead_days, { exact: true }).fill("12");
  await dialog.getByLabel(t.fields.moq, { exact: true }).fill("24");
  await dialog.getByLabel(t.fields.pack_units, { exact: true }).fill("6");
  await dialog
    .getByRole("button", { name: t.previewAction, exact: true })
    .click();
  await expect(dialog.getByText(t.changed(1), { exact: false })).toBeVisible();
  await expect(dialog.getByRole("table", { name: t.preview })).toContainText(
    "Северные зёрна",
  );
  await dialog.getByRole("button", { name: t.apply, exact: true }).click();
  await expect(page.getByText(t.saved(1))).toBeVisible();
  await expect(product).toHaveCount(0);
});

test("IN1 новая цель мастера: предпросмотр параметров и запись из файла", async ({
  page,
}) => {
  await signIn(page, "head");
  await open(page, "/supply?tab=parameters");
  await page
    .getByRole("link", { name: t.importParameters, exact: true })
    .click();
  await spreadsheet(
    page,
    "Параметры.csv",
    "Код товара;Срок поставки, дней\nTO-155;13",
    t.procurement,
  );
  await expect(page.getByRole("table", { name: wizard.preview })).toContainText(
    "13",
  );
  await importConfirmed(page);
  await expect(
    page.getByRole("link", { name: t.returnParameters }),
  ).toHaveAttribute("href", "/supply?tab=parameters");
});

test("IN1 себестоимость из Моего дня: фильтр, XLSX и применение мастера", async ({
  page,
}) => {
  await signIn(page, "head");
  await open(page, "/home");
  await download(page, t.costTemplate);
  await page.getByRole("link", { name: /Товары без себестоимости/ }).click();
  await expect(page).toHaveURL(/\/finance\?tab=costs&missing=true/);
  await expect(
    page.getByRole("checkbox", { name: t.missingCosts, exact: true }),
  ).toBeChecked();
  await page.getByRole("link", { name: t.importCosts, exact: true }).click();
  await spreadsheet(
    page,
    "Себестоимость.csv",
    "Код товара;Себестоимость\nTO-155;184,50",
    "Себестоимость",
  );
  await page
    .getByLabel(wizard.note, { exact: true })
    .fill("Учебная себестоимость из файла");
  await importConfirmed(page);
});

test("IN1 рамка фокуса в тёмной матрице на 390 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await signIn(page, "head");
  const me = await page.request.get("/api/v3/me");
  const { prefs } = await me.json();
  const updated = await page.request.put("/api/v3/me/prefs", {
    headers: { Origin: origin },
    data: { ...prefs, theme: "dark" },
  });
  expect(updated.ok()).toBe(true);
  await open(page, "/products?tab=matrix");
  const action = { name: "Изменить название и штрихкод", exact: true };
  const cell = page
    .getByRole("cell")
    .filter({ has: page.getByRole("button", action) })
    .first();
  const button = cell.getByRole("button", action);
  await cell.getByRole("link").focus();
  await page.keyboard.press("Tab");
  await expect(button).toBeFocused();
  const fits = await button.evaluate((element) => {
    const bounds = element.getBoundingClientRect();
    const styles = getComputedStyle(element);
    const width = parseFloat(styles.outlineWidth);
    if (!element.matches(":focus-visible") || styles.outlineStyle === "none" || width <= 0)
      return false;
    const ring = Math.max(0, width + parseFloat(styles.outlineOffset));
    for (
      let parent = element.parentElement;
      parent;
      parent = parent.parentElement
    ) {
      if (getComputedStyle(parent).overflowX === "visible") continue;
      const area = parent.getBoundingClientRect();
      const left = area.left + parent.clientLeft;
      if (bounds.left - ring < left - 1 || bounds.right + ring > left + parent.clientWidth + 1)
        return false;
    }
    return true;
  });
  expect(fits).toBe(true);
});

test("IN1 менеджер без прав записи не получает кнопки быстрого ввода", async ({
  page,
}) => {
  await signIn(page, "manager");
  await open(page, "/home");
  await expect(
    page.getByRole("button", { name: t.parameterTemplate, exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: t.costTemplate, exact: true }),
  ).toHaveCount(0);
  for (const route of [
    "/api/v3/supply/procurement/parameters/workspace",
    "/api/v3/imports/templates/missing-costs",
  ]) {
    expect((await page.request.get(route)).status()).toBe(403);
  }
});
