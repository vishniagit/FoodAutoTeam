import { expect, test, type Page } from "@playwright/test";
import { t } from "../src/sections/tables/copy";
import { waitForScreen } from "./doc-shots";

const origin = process.env.DOC_ORIGIN!;

async function signIn(page: Page, role: "head" | "manager", fixtureId: string) {
  const allowedDelete = `/api/v3/tables/${fixtureId}`;
  await page.context().route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort("blockedbyclient");
    if (
      ["GET", "HEAD"].includes(request.method()) ||
      (request.method() === "PUT" && url.pathname === "/api/v3/me/prefs") ||
      (request.method() === "DELETE" && url.pathname === allowedDelete)
    ) return route.continue();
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
  if (await tour.count()) {
    await tour.getByRole("button", { name: "Пропустить" }).click();
  }
}

test("TBLDEL head deletes the open table after explicit confirmation", async ({ page }) => {
  const id = "doc-table-0";
  const name = "Себестоимость упаковки";
  await signIn(page, "head", id);
  await open(page, `/tables/${id}`);
  const actions = page.locator(".p1089-table-toolbar").getByRole("button", { name: t.actions, exact: true });
  const dialog = page.getByRole("dialog", { name: t.deleteTableQuestion(name) });
  await actions.press("ArrowDown");
  const remove = page.getByRole("menuitem", { name: t.deleteTable, exact: true });
  await expect(remove).toHaveAttribute("data-danger", "true");
  await remove.press("Enter");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: t.close, exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(actions).toBeFocused();
  const before = await page.request.get(`/api/v3/tables/${id}`);
  expect(before.ok()).toBe(true);
  const { version } = await before.json();

  await actions.press("ArrowDown");
  await remove.press("Enter");
  const deleted = page.waitForResponse((response) =>
    response.request().method() === "DELETE" && response.url().endsWith(`/api/v3/tables/${id}`),
  );
  await dialog.getByRole("button", { name: t.remove, exact: true }).click();
  const response = await deleted;
  expect(response.ok()).toBe(true);
  expect(response.request().postDataJSON()).toEqual({ version });
  await expect(page).toHaveURL(/\/tables(?:\?.*)?$/);
  await expect(page.getByTestId("tables-list")).toBeVisible();
  await expect(page.getByRole("button", { name: `Действия блока: ${name}` })).toHaveCount(0);
  await expect(page.getByText(t.deletedTables(1), { exact: true })).toBeVisible();
  expect((await page.request.get(`/api/v3/tables/${id}`)).status()).toBe(404);
});

test("TBLDEL manager can delete their own card and sees the restriction on a shared table", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "manager", "doc-table-1");
  await open(page, "/tables?tab=shared");
  const shared = "План промо на четыре недели";
  await page.getByRole("button", { name: `Действия блока: ${shared}` }).click();
  await expect(page.getByRole("menuitem", { name: t.deletePermission })).toHaveAttribute("aria-disabled", "true");
  await expect(page.getByRole("menuitem", { name: t.remove, exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: shared, exact: true }).click();
  const actions = page.locator(".p1089-table-toolbar").getByRole("button", { name: t.actions, exact: true });
  await actions.click();
  await expect(page.getByRole("menuitem", { name: t.deleteTable, exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");

  await open(page, "/tables?tab=own");
  const own = "Обратная связь о вкусах";
  await expect(page.getByRole("checkbox", { name: t.selectTable(own) })).toBeVisible();
  const cardMenu = page.getByRole("button", { name: `Действия блока: ${own}` });
  await cardMenu.click();
  await page.getByRole("menuitem", { name: t.remove, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: t.deleteTableQuestion(own) });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: t.cancel, exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(cardMenu).toBeFocused();
  await cardMenu.click();
  await page.getByRole("menuitem", { name: t.remove, exact: true }).click();
  await dialog.getByRole("button", { name: t.remove, exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("checkbox", { name: t.selectTable(own) })).toHaveCount(0);
  await expect(page.getByText(t.deletedTables(1), { exact: true })).toBeVisible();
});
