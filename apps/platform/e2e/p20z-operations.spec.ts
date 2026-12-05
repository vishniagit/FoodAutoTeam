import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { createHash } from "node:crypto";

const origin = "http://127.0.0.1:13126";
const base = `${origin}/api/v3/supply/procurement`;
const evidence = resolve("../../docs/platform/reports/P20-evidence");
const fixture = () => JSON.parse(readFileSync("/tmp/codex-P20-work/fixture.json", "utf8"));
const headers = { Origin: origin };
const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Moscow" });
const later = (days: number) => {
  const value = new Date(`${today()}T12:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
};
const displayDate = (value: string) => value.split("-").reverse().join(".");

async function login(context: BrowserContext) {
  const response = await context.request.post(`${origin}/api/auth/local/login`, {
    headers, data: fixture().accounts.head,
  });
  expect(response.status()).toBe(200);
}
async function tab(page: Page, name: string) {
  await page.getByRole("tab", { name, exact: true }).click();
  await expect(page.locator(".p12-supply .skeleton")).toHaveCount(0);
}
async function select(page: Page, label: string, name: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name, exact: true }).click();
}
async function currentStock(context: BrowserContext) {
  const response = await context.request.get(`${base}/capabilities`);
  expect(response.status()).toBe(200);
  const sku = (await response.json()).skus.find((row: { id: string }) => row.id === fixture().sku_id);
  expect(sku).toBeTruthy();
  return sku;
}

test.beforeEach(async ({ context }) => {
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname)) await route.abort();
    else await route.continue();
  });
  await login(context);
});

test("head: SKU conditions bind a checked quote and fractional procurement parameters save through forms", async ({ page, context }) => {
  const f = fixture(), sku = await currentStock(context);
  const quote = await context.request.post(`${base}/supplier-quotes`, { headers, data: {
    supplier_id: f.supplier_id, sku_id: f.sku_id, quantity: 20, unit_price: "12.35",
    rate_date: today(), source: "P20 synthetic quote for conditions UI",
  } });
  expect(quote.status(), await quote.text()).toBe(201);
  const quoteId = (await quote.json()).id;
  await page.goto("/supply");
  await tab(page, "Условия по товарам");
  await page.locator('[data-p20-tab="conditions"] tbody tr').filter({ hasText: sku.name })
    .getByRole("button", { name: "Условия и история", exact: true }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Номер документа / основание", { exact: true })).toBeVisible();
  await select(page, "Зарегистрированное основание", "Коммерческое предложение");
  await dialog.getByLabel("Идентификатор основания", { exact: true }).fill(quoteId);
  const reference = page.waitForResponse((r) => r.url().includes(`/conditions/reference/quote/${quoteId}`));
  await dialog.getByRole("button", { name: "Проверить основание", exact: true }).click();
  expect((await reference).status()).toBe(200);
  await expect(dialog.getByRole("status")).toContainText("Основание проверено");
  await dialog.getByLabel("Условия", { exact: true }).fill("P20 проверенные условия по зарегистрированному КП");
  await dialog.getByLabel("Номер документа / основание", { exact: true }).fill("P20 КП для условий SKU");
  const save = page.waitForResponse((r) => r.url().endsWith(`/conditions/pair/${f.sku_id}/${f.supplier_id}`) && r.request().method() === "PUT");
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await save).status()).toBe(200);
  await expect(dialog).toHaveCount(0);
  const pair = await (await context.request.get(`${base}/conditions/pair/${f.sku_id}/${f.supplier_id}`)).json();
  expect(pair.binding.reference_kind).toBe("quote");
  expect(pair.binding.reference_id).toBe(quoteId);
  expect(pair.binding.source_current).toBe(true);

  await tab(page, "Параметры закупок");
  await page.locator('[data-p20-tab="parameters"] tbody tr').filter({ hasText: sku.name })
    .getByRole("button", { name: "Изменить", exact: true }).click();
  dialog = page.getByRole("dialog");
  for (const [label, value] of Object.entries({ "Цена за единицу, ₽": "0.5", "Производство, дней": "7",
    "Доставка, дней": "1", "Минимальная партия": "10", "Кратность": "5", "Срок годности, дней": "180",
    "Страховой запас, дней": "7", "Источник параметров": "P20 тестовый документ параметров" }))
    await dialog.getByLabel(label, { exact: true }).fill(value);
  const parameter = page.waitForResponse((r) => r.url().endsWith("/parameters/batch") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await parameter).status()).toBe(200);
  await expect(dialog).toHaveCount(0);
  const parameters = await (await context.request.get(`${base}/parameters`)).json();
  const item = parameters.items.find((row: { sku_id: string }) => row.sku_id === f.sku_id);
  expect(Number(item.unit_price)).toBe(0.5);
  expect(item.moq).toBe(10);
  expect(item.pack_units).toBe(5);
  writeFileSync(`${evidence}/ui-conditions-parameters.json`, JSON.stringify({
    sku_id: f.sku_id, quote_id: quoteId, binding_id: pair.binding.id, conditions_version: pair.binding.version,
    source_current: pair.binding.source_current, parameter_version: item.version,
    unit_price: item.unit_price, moq: item.moq, pack_units: item.pack_units, all_mutations_via_forms: true,
  }, null, 2));
});

test("head: later arrival risk is previewed and its immutable evidence saved through forms", async ({ page, context }) => {
  const f = fixture();
  const conditions = await (await context.request.get(`${base}/order-conditions?sku_id=${f.sku_id}&supplier_id=${f.supplier_id}`)).json();
  const created = await context.request.post(`${base}/orders`, { headers, data: {
    supplier_id: f.supplier_id, sku_id: f.sku_id, quantity: 20, unit_cost: "12.35", expected_on: today(),
    note: "P20 synthetic risk scenario order", conditions_fingerprint: conditions.fingerprint,
  } });
  expect(created.status(), await created.text()).toBe(201);
  const orderId = (await created.json()).id;
  await page.goto("/supply");
  await tab(page, "Риски поставок");
  // The newly created draft is first; every live scenario stays in the fixture tenant.
  await page.locator('[data-p20-tab="risks"] tbody tr').first()
    .getByRole("button", { name: "Оценить перенос", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Новая дата поступления", { exact: true }).fill(displayDate(later(7)));
  await dialog.getByLabel("Горизонт оценки, дней", { exact: true }).fill("14");
  const preview = page.waitForResponse((r) => r.url().endsWith(`/risks/${orderId}/preview`) && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Рассчитать риск", exact: true }).click();
  const response = await preview;
  expect(response.status(), await response.text()).toBe(200);
  const data = await response.json();
  await expect(dialog.getByRole("heading", { name: "Недостаточно данных", exact: true })).toBeVisible();
  await expect(dialog).toContainText("Целевой заказ не подтверждён");
  await expect(dialog).not.toContainText("target_order_not_confirmed");
  const record = page.waitForResponse((r) => r.url().endsWith(`/risks/${orderId}/record`) && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Сохранить оценку", exact: true }).click();
  const saved = await record;
  expect(saved.status(), await saved.text()).toBe(201);
  await expect(dialog).toHaveCount(0);
  const history = await (await context.request.get(`${base}/risks/${orderId}/history`)).json();
  expect(history.items).toHaveLength(1);
  const order = await (await context.request.get(`${base}/orders/${orderId}`)).json();
  expect(order.expected_on).toBe(today());
  writeFileSync(`${evidence}/ui-risk.json`, JSON.stringify({ order_id: orderId, evidence_id: history.items[0].id,
    state: data.state, expected_on_before: today(), scenario_expected_on: later(7), expected_on_after: order.expected_on,
    preview_hash: data.preview_hash, all_mutations_via_forms: true }, null, 2));
});

test("head: quarantine, approved disposal, release and FEFO issue change only the fixture stock through forms", async ({ page, context }) => {
  const initial = await currentStock(context);
  const lots = await (await context.request.get(`${base}/inventory/quarantine`)).json();
  const lot = lots.find((row: { sku_id: string; remaining: number; expired: boolean; quarantined: boolean }) =>
    row.sku_id === initial.id && row.remaining >= 4 && !row.expired && !row.quarantined);
  expect(lot).toBeTruthy();
  await page.goto("/supply");
  await tab(page, "Карантин и списание");
  const row = page.locator('[data-p20-tab="quarantine"] tbody tr').filter({ hasText: lot.lot });
  await row.getByRole("button", { name: "В карантин", exact: true }).click();
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel("Основание", { exact: true }).fill("P20 UI проверка упаковки партии");
  const quarantine = page.waitForResponse((r) => r.url().endsWith(`/inventory/lots/${lot.id}/quarantine`) && r.request().method() === "PUT");
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await quarantine).status()).toBe(200);
  await expect(dialog).toHaveCount(0);
  await row.getByRole("button", { name: "Заявка на списание", exact: true }).click();
  dialog = page.getByRole("dialog");
  const reference = `P20-UI-DISPOSAL-${Date.now()}`;
  await dialog.getByLabel("Номер заявки", { exact: true }).fill(reference);
  await dialog.getByLabel("Количество, шт.", { exact: true }).fill("2");
  await dialog.getByLabel("Причина", { exact: true }).fill("P20 UI подтверждённый дефект");
  const create = page.waitForResponse((r) => r.url().endsWith("/inventory/disposals") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Создать заявку", exact: true }).click();
  const disposal = await create;
  expect(disposal.status(), await disposal.text()).toBe(201);
  const disposalId = (await disposal.json()).id;
  await expect(dialog).toHaveCount(0);
  const card = page.locator('[data-p20-tab="quarantine"] .card').filter({ hasText: reference });
  for (const action of ["Согласовать", "Подтвердить списание"]) {
    await card.getByRole("button", { name: action, exact: true }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Основание решения", { exact: true }).fill("P20 UI решение руководителя");
    if (action === "Подтвердить списание") await dialog.getByLabel("Номер подтверждающего документа", { exact: true }).fill("P20-UI-ACT");
    const save = page.waitForResponse((r) => r.url().endsWith(`/inventory/disposals/${disposalId}`) && r.request().method() === "PATCH");
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    expect((await save).status()).toBe(200);
    await expect(dialog).toHaveCount(0);
  }
  expect((await currentStock(context)).stock).toBe(initial.stock - 2);
  await row.getByRole("button", { name: "Снять карантин", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Основание", { exact: true }).fill("P20 UI остаток партии проверен");
  const release = page.waitForResponse((r) => r.url().endsWith(`/inventory/lots/${lot.id}/quarantine`) && r.request().method() === "PUT");
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await release).status()).toBe(200);
  await expect(dialog).toHaveCount(0);
  await tab(page, "Выдача со склада");
  await page.getByRole("button", { name: "Выдать со склада", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Количество, шт.", { exact: true }).fill("1");
  const plan = page.waitForResponse((r) => r.url().includes("/inventory/plan?") && r.request().method() === "GET");
  await dialog.getByRole("button", { name: "Проверить партии", exact: true }).click();
  const planned = await plan;
  expect(planned.status()).toBe(200);
  expect((await planned.json()).available).toBe(true);
  await dialog.getByLabel("Номер документа", { exact: true }).fill(`P20-UI-ISSUE-${Date.now()}`);
  await dialog.getByLabel("Назначение выдачи", { exact: true }).fill("P20 UI выдача для проверки FEFO");
  const issue = page.waitForResponse((r) => r.url().endsWith("/inventory/issues") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Подтвердить выдачу", exact: true }).click();
  const issued = await issue;
  expect(issued.status(), await issued.text()).toBe(201);
  const result = await issued.json();
  await expect(dialog).toHaveCount(0);
  const final = await currentStock(context);
  expect(final.stock).toBe(initial.stock - 3);
  const after = (await (await context.request.get(`${base}/inventory/quarantine`)).json()).find((r: { id: string }) => r.id === lot.id);
  expect(after.quarantined).toBe(false);
  writeFileSync(`${evidence}/ui-quarantine-disposal-issue.json`, JSON.stringify({
    receipt_id: lot.id, disposal_id: disposalId, issue_id: result.id, stock_before: initial.stock,
    stock_after: final.stock, disposed_units: 2, issued_units: 1, allocations: result.allocations,
    quarantine_released: !after.quarantined, all_mutations_via_forms: true,
  }, null, 2));
});

test("head: receipt documents and photo upload and download through the order card preserve bytes", async ({ page, context }) => {
  const lifecycle = JSON.parse(readFileSync(`${evidence}/ui-lifecycle.json`, "utf8"));
  const workspace = await (await context.request.get(`${base}/workspace`)).json();
  const index = workspace.items.findIndex((row: { id: string }) => row.id === lifecycle.order_id);
  expect(index).toBeGreaterThanOrEqual(0);
  const stock = (await currentStock(context)).stock;
  const document = Buffer.from("P20 синтетический акт приёмки. Тест сохранения и скачивания документа.\n", "utf8");
  const photo = readFileSync(resolve("public/icon-192.png"));
  const sha256 = (value: Buffer) => createHash("sha256").update(value).digest("hex");
  await page.goto("/supply");
  await tab(page, "Заказы поставщикам");
  await select(page, "Статус заказов", "Все");
  await page.locator('[data-p20-tab="orders"] tbody tr').nth(index).locator(".p12-product").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Фото и документы", exact: true }).click();
  await dialog.getByLabel("Документ PDF или TXT", { exact: true }).setInputFiles({
    name: "P20-act.txt", mimeType: "text/plain", buffer: document,
  });
  await dialog.getByLabel("Описание документа", { exact: true }).fill("P20 UI тестовый акт с расхождениями");
  const uploadDocument = page.waitForResponse((r) => r.url().endsWith(`/receipts/${lifecycle.receipt_id}/attachments`) && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Загрузить документ", exact: true }).click();
  const documentResult = await uploadDocument;
  expect(documentResult.status(), await documentResult.text()).toBe(201);
  await expect(dialog.getByLabel("Документ PDF или TXT", { exact: true })).toHaveCount(0);

  // Reopen so the photo uses the receipt revision changed by its attachment.
  await dialog.getByRole("button", { name: "Фото и документы", exact: true }).click();
  await dialog.getByLabel("Фото приёмки", { exact: true }).setInputFiles({
    name: "P20-photo.png", mimeType: "image/png", buffer: photo,
  });
  await dialog.getByLabel("Основание / документ", { exact: true }).fill("P20 UI тест фото, используется локальная иконка");
  const uploadPhoto = page.waitForResponse((r) => r.url().endsWith(`/receipts/${lifecycle.receipt_id}/evidence`) && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  const photoResult = await uploadPhoto;
  expect(photoResult.status(), await photoResult.text()).toBe(201);
  await expect(dialog.getByLabel("Фото приёмки", { exact: true })).toHaveCount(0);
  await dialog.getByRole("button", { name: "Фото и документы", exact: true }).click();

  const downloaded: Record<string, { bytes: number; sha256: string }> = {};
  for (const [name, source] of [["P20-act.txt", document], ["P20-photo.png", photo]] as const) {
    const downloadPromise = page.waitForEvent("download");
    await dialog.getByRole("button", { name, exact: true }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toBe(name);
    const stream = await download.createReadStream();
    expect(stream).not.toBeNull();
    const chunks: Buffer[] = [];
    for await (const chunk of stream!) chunks.push(Buffer.from(chunk));
    const bytes = Buffer.concat(chunks);
    expect(bytes.equals(source)).toBe(true);
    expect(sha256(bytes)).toBe(sha256(source));
    downloaded[name] = { bytes: bytes.length, sha256: sha256(bytes) };
  }
  expect((await currentStock(context)).stock).toBe(stock);
  writeFileSync(`${evidence}/ui-receipt-documents.json`, JSON.stringify({
    order_id: lifecycle.order_id, receipt_id: lifecycle.receipt_id,
    uploaded_and_downloaded_via_forms: true, bytes_verified: downloaded,
    stock_before: stock, stock_after: stock,
  }, null, 2));
});
