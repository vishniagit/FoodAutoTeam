import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const origin = "http://127.0.0.1:13126";
const base = `${origin}/api/v3/supply/procurement`;
const evidence = resolve("../../docs/platform/reports/P20-evidence");
const work = "/tmp/codex-P20-work";
const fixture = () => JSON.parse(readFileSync(`${work}/fixture.json`, "utf8"));
const today = () =>
  new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Moscow" });
const future = () => `${new Date().getUTCFullYear() + 1}-12-31`;
test.describe.configure({ mode: "serial" });
test.beforeAll(async ({ request }) => {
  await expect
    .poll(
      async () => {
        if (!existsSync(`${work}/fixture.json`)) return false;
        try {
          return (await request.get(`${origin}/api/docs`)).status() === 200;
        } catch {
          return false;
        }
      },
      { timeout: 30_000 },
    )
    .toBe(true);
});

async function login(
  context: BrowserContext,
  role: "head" | "manager" | "designer",
) {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      headers: { Origin: origin },
      data: fixture().accounts[role],
    },
  );
  expect(response.status()).toBe(200);
}
async function tab(page: Page, name: string) {
  await page.getByRole("tab", { name, exact: true }).click();
  await expect(page.locator(".p12-supply .skeleton")).toHaveCount(0);
}
test.beforeEach(async ({ context }) => {
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname)) await route.abort();
    else await route.continue();
  });
});

test("head: real stand order, approval, discrepancy receipt, stock, print and numeric XLSX", async ({
  context,
}) => {
  await login(context, "head");
  const f = fixture();
  const put = await context.request.put(
    `${base}/conditions/pair/${f.sku_id}/${f.supplier_id}`,
    {
      headers: { Origin: origin },
      data: {
        version: 0,
        sku_version: 1,
        supplier_version: 1,
        assignment: "primary",
        state: "active",
        lead_days: 7,
        moq: 10,
        pack_units: 5,
        source_ref: "P20 тестовый документ",
        effective_on: today(),
        idempotency_key: crypto.randomUUID(),
      },
    },
  );
  expect(put.status(), await put.text()).toBe(200);
  const recommendations = await (
    await context.request.get(`${origin}/api/v3/supply/replenishment`)
  ).json();
  const recommendation = recommendations.data.items.find(
    (r: { id: string }) => r.id === f.sku_id,
  );
  expect(recommendation.quantity).toBeGreaterThan(0);
  const request = {
    idempotency_key: crypto.randomUUID(),
    items: [
      {
        sku_id: f.sku_id,
        sku_version: 1,
        supplier_id: f.supplier_id,
        supplier_version: 1,
        quantity: 20,
        unit_cost: "12.35",
        expected_on: today(),
        conditions_fingerprint: recommendation.conditions_fingerprint,
        recommendation_hash: recommendation.recommendation_hash,
      },
    ],
  };
  const preview = await context.request.post(`${base}/orders/preview`, {
    headers: { Origin: origin },
    data: request,
  });
  expect(preview.status(), await preview.text()).toBe(200);
  const create = await context.request.post(`${base}/orders/batch`, {
    headers: { Origin: origin },
    data: request,
  });
  expect(create.status(), await create.text()).toBe(201);
  const batch = await create.json(),
    id = batch.orders[0].id;
  const replay = await context.request.post(`${base}/orders/batch`, {
    headers: { Origin: origin },
    data: request,
  });
  expect((await replay.json()).unchanged).toBe(true);
  const initial = await (
    await context.request.get(`${base}/orders/${id}`)
  ).json();
  const approval = await context.request.post(
    `${base}/orders/${id}/approvals`,
    {
      headers: { Origin: origin },
      data: {
        title: "P20 тест согласования заказа",
        template_id: f.template_id,
        object_type: "purchase_order",
        object_id: id,
        object_version: initial.version,
      },
    },
  );
  expect(approval.status(), await approval.text()).toBe(201);
  const route = await approval.json();
  const decision = await context.request.post(
    `${base}/approvals/${route.id}/decision`,
    {
      headers: { Origin: origin },
      data: { version: route.version, decision: "approve", role: "head" },
    },
  );
  expect(decision.status(), await decision.text()).toBe(200);
  let order = initial;
  for (const action of ["approve", "ship"]) {
    const response = await context.request.patch(`${base}/orders/${id}`, {
      headers: { Origin: origin },
      data: {
        version: order.version,
        action,
        conditions_fingerprint: order.conditions.fingerprint,
      },
    });
    expect(response.status(), await response.text()).toBe(200);
    order = await (await context.request.get(`${base}/orders/${id}`)).json();
  }
  const receipt = await context.request.post(`${base}/orders/${id}/receipt`, {
    headers: { Origin: origin },
    data: {
      version: order.version,
      received: 18,
      defective: 2,
      lot: "P20-LOT-ACCEPTANCE",
      expires_on: future(),
      close_order: true,
      note: "P20 тест: недостача 2, брак 2",
    },
  });
  expect(receipt.status(), await receipt.text()).toBe(201);
  const result = await (
    await context.request.get(`${base}/orders/${id}`)
  ).json();
  expect(result.status).toBe("received");
  expect(result.registered_stock).toBe(16);
  expect(result.receipts[0].defective).toBe(2);
  expect(
    (await context.request.get(`${base}/orders/${id}/print`)).headers()[
      "content-type"
    ],
  ).toContain("text/html");
  const output = await context.request.post(`${base}/orders/${id}/export`, {
    headers: { Origin: origin },
  });
  expect(output.status()).toBe(200);
  const file = await output.json();
  writeFileSync(
    `${work}/order.xlsx`,
    Buffer.from(file.content_base64, "base64"),
  );
  writeFileSync(
    `${evidence}/lifecycle.json`,
    JSON.stringify(
      {
        order_id: id,
        receipt_id: result.receipts[0].id,
        approval: (await decision.json()).status,
        quantity: 20,
        received: 18,
        defective: 2,
        registered_stock_before: 0,
        registered_stock_after: result.registered_stock,
        unit_cost: result.unit_cost,
        total: result.total,
        replay_unchanged: true,
        conditions_frozen: !!result.conditions_basis.fingerprint,
        external_writes: batch.external_writes,
      },
      null,
      2,
    ),
  );
});

test("head: replenishment to approval and discrepancy receipt through platform forms", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/supply");
  await expect(
    page.getByRole("checkbox", { name: /Выбрать: P20/ }),
  ).toBeVisible();
  await page.getByRole("checkbox", { name: /Выбрать: P20/ }).check();
  await page.getByRole("button", { name: /^Заказать ·/ }).click();
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel("Количество, шт.", { exact: true }).fill("20");
  await dialog.getByLabel("Цена за единицу, ₽", { exact: true }).fill("12.35");
  const preview = page.waitForResponse(
    (r) =>
      r.url().endsWith("/orders/preview") && r.request().method() === "POST",
  );
  await dialog
    .getByRole("button", { name: "Предпросмотр заказа", exact: true })
    .click();
  expect((await preview).status()).toBe(200);
  const create = page.waitForResponse(
    (r) => r.url().endsWith("/orders/batch") && r.request().method() === "POST",
  );
  await dialog
    .getByRole("button", { name: "Создать заказы", exact: true })
    .click();
  const created = await create;
  expect(created.status()).toBe(201);
  const id = (await created.json()).orders[0].id;
  await expect(dialog).toHaveCount(0);
  await tab(page, "Заказы поставщикам");
  const row = page.locator('[data-p20-tab="orders"] tbody tr').first();
  await row.locator(".p12-product").click();
  dialog = page.getByRole("dialog");
  await dialog
    .getByRole("button", { name: "Запросить согласование", exact: true })
    .click();
  const approval = page.waitForResponse(
    (r) => r.url().endsWith("/approvals") && r.request().method() === "POST",
  );
  await dialog
    .getByRole("button", { name: "Отправить на согласование", exact: true })
    .click();
  expect((await approval).status()).toBe(201);
  await dialog.getByRole("button", { name: "Одобрить", exact: true }).click();
  const decision = page.waitForResponse(
    (r) => r.url().endsWith("/decision") && r.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await decision).status()).toBe(200);
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  for (const name of ["Согласовать", "В пути"]) {
    await row.getByRole("button", { name, exact: true }).click();
    dialog = page.getByRole("dialog");
    const update = page.waitForResponse(
      (r) =>
        r.url().endsWith(`/orders/${id}`) && r.request().method() === "PATCH",
    );
    await dialog.getByRole("button", { name, exact: true }).click();
    expect((await update).status()).toBe(200);
    await expect(dialog).toHaveCount(0);
  }
  await row.getByRole("button", { name: "Принять", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog
    .getByLabel("Фактически принято, шт.", { exact: true })
    .fill("18");
  await dialog.getByLabel("Из них брак, шт.", { exact: true }).fill("2");
  await dialog.getByLabel("Номер партии", { exact: true }).fill("P20-UI-LOT");
  await dialog
    .getByLabel("Годен до", { exact: true })
    .fill(`31.12.${new Date().getUTCFullYear() + 1}`);
  const receive = page.waitForResponse(
    (r) =>
      r.url().endsWith(`/orders/${id}/receipt`) &&
      r.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Принять", exact: true }).click();
  expect((await receive).status()).toBe(201);
  await expect(dialog).toHaveCount(0);
  await page
    .getByRole("combobox", { name: "Статус заказов", exact: true })
    .click();
  await page.getByRole("option", { name: "Все", exact: true }).click();
  const result = await (
    await context.request.get(`${base}/orders/${id}`)
  ).json();
  expect(result.status).toBe("received");
  expect(result.registered_stock).toBe(32);
  const download = page.waitForEvent("download");
  await row.getByRole("button", { name: "XLSX", exact: true }).click();
  await (await download).saveAs(`${work}/order-ui.xlsx`);
  await page.screenshot({
    path: `${evidence}/order-ui-received-discrepancy-1440.png`,
  });
  writeFileSync(
    `${evidence}/ui-lifecycle.json`,
    JSON.stringify(
      {
        order_id: id,
        receipt_id: result.receipts[0].id,
        quantity: 20,
        received: 18,
        defective: 2,
        stock_before: 16,
        stock_after: result.registered_stock,
        all_mutations_via_forms: true,
      },
      null,
      2,
    ),
  );
});

test("head: supplier create/edit, contacts and contract through platform forms", async ({
  page,
  context,
}) => {
  const supplierName = `P20 UI тест поставщика ${Date.now()}`;
  await login(context, "head");
  await page.goto("/supply");
  await tab(page, "Поставщики");
  await page
    .getByRole("button", { name: "Новый поставщик", exact: true })
    .click();
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel("Название", { exact: true }).fill(supplierName);
  await dialog.getByLabel("Страна", { exact: true }).fill("Россия");
  const create = page.waitForResponse(
    (r) =>
      r.url().endsWith("/procurement/suppliers") &&
      r.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await create).status()).toBe(201);
  await expect(dialog).toHaveCount(0);
  await page
    .locator("tbody tr")
    .filter({ hasText: supplierName })
    .getByRole("button")
    .click();
  dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Изменить", exact: true }).click();
  await dialog
    .getByLabel("Название", { exact: true })
    .fill(`${supplierName} · правка`);
  const edit = page.waitForResponse(
    (r) =>
      /\/procurement\/suppliers\/[^/]+$/.test(r.url()) &&
      r.request().method() === "PUT",
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await edit).status()).toBe(200);
  await dialog
    .getByRole("button", { name: "Изменить контакты и реквизиты", exact: true })
    .click();
  await dialog
    .getByLabel("Юридическое наименование", { exact: true })
    .fill("ООО P20 тест");
  await dialog
    .getByLabel("Контакты", { exact: true })
    .fill("P20 тестовый контакт; не настоящий адрес");
  await dialog
    .getByLabel("Основание сведений", { exact: true })
    .fill("P20 тестовый документ профиля");
  const profile = page.waitForResponse(
    (r) => r.url().endsWith("/profile") && r.request().method() === "PUT",
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await profile).status()).toBe(200);
  await expect(dialog.getByText("ООО P20 тест", { exact: true })).toBeVisible();
  await dialog
    .getByRole("button", { name: "Добавить договор", exact: true })
    .click();
  for (const [label, value] of Object.entries({
    "Номер договора": "P20-UI-CONTRACT",
    "Название договора": "P20 тестовый договор",
    "Текст договора":
      "P20 синтетический текст договора для проверки интерфейса.",
    Оплата: "P20 тестовая оплата",
    Качество: "P20 тестовое качество",
    Ответственность: "P20 тестовая ответственность",
    Доставка: "P20 тестовая доставка",
  }))
    await dialog.getByLabel(label, { exact: true }).fill(value);
  const contract = page.waitForResponse(
    (r) =>
      r.url().endsWith("/procurement/contracts") &&
      r.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await contract).status()).toBe(201);
  await expect(dialog.getByText("P20-UI-CONTRACT")).toBeVisible();
  const audit = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    audit.violations.map((v) => ({
      id: v.id,
      nodes: v.nodes.map((n) => n.target),
    })),
  ).toEqual([]);
  await page.screenshot({
    path: `${evidence}/supplier-card-profile-contract-1440.png`,
  });
});

test("head: shipment create, status changes and download through platform forms", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/supply");
  await tab(page, "Планы поставок");
  await page
    .getByRole("button", { name: "Новый план поставки", exact: true })
    .click();
  let dialog = page.getByRole("dialog");
  for (const [label, value] of Object.entries({
    Кабинет: "P20 тест",
    "Склад отправления": "P20 внутренний склад",
    "Склад площадки": "P20 тестовый склад WB",
    "Количество, шт.": "10",
    "Номер документа / основание": "P20 план",
    "Комментарий к документу":
      "P20 синтетическая поставка; без отправки в кабинет",
  }))
    await dialog.getByLabel(label, { exact: true }).fill(value);
  const create = page.waitForResponse(
    (r) =>
      r.url().endsWith("/shipment-plans") && r.request().method() === "POST",
  );
  await dialog
    .getByRole("button", { name: "Создать план", exact: true })
    .click();
  expect((await create).status()).toBe(201);
  for (const [action, endpoint] of [
    ["Отправлено", "sent"],
    ["Принято складом", "accepted"],
  ]) {
    await expect(dialog).toHaveCount(0);
    await page
      .getByRole("button", { name: "Открыть план", exact: true })
      .click();
    dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: action, exact: true }).click();
    await dialog
      .getByLabel("Номер документа / основание", { exact: true })
      .fill(`P20 ${endpoint}`);
    await dialog
      .getByLabel("Комментарий к документу", { exact: true })
      .fill("P20 синтетический документ");
    if (endpoint === "accepted") {
      await dialog
        .getByLabel("Количество по этому документу, шт.", { exact: true })
        .fill("8");
      await dialog
        .getByRole("checkbox", { name: "Приёмка завершена", exact: true })
        .check();
    }
    const save = page.waitForResponse(
      (r) =>
        r.url().endsWith(`/${endpoint}`) && r.request().method() === "POST",
    );
    await dialog
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    expect((await save).status()).toBe(200);
  }
  await expect(dialog).toHaveCount(0);
  const download = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Выгрузить XLSX", exact: true })
    .click();
  await (await download).saveAs(`${work}/shipments.xlsx`);
  await expect(page.locator('[data-p20-tab="shipments"] tbody')).toContainText(
    "Приёмка завершена",
  );
  await page.screenshot({
    path: `${evidence}/shipment-final-discrepancy-1440.png`,
  });
});

const auditTabs = [
  "Что заказать",
  "Заказы поставщикам",
  "Поставщики",
  "Лоты",
  "Планы поставок",
  "Условия по SKU",
  "Параметры закупок",
  "Риски поставок",
  "Карантин и списание",
  "Выдача со склада",
];
for (const theme of ["light", "dark"]) {
  for (const density of ["compact", "comfort", "spacious"]) {
    test(`head: screens ${theme}/${density}, axe and responsive layout`, async ({
      page,
      context,
    }) => {
      await login(context, "head");
      const me = await (
        await context.request.get(`${origin}/api/v3/me`)
      ).json();
      const update = await context.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: { ...me.prefs, theme, density, open_tabs: [] },
      });
      expect(update.status()).toBe(200);
      await page.goto("/supply");
      await expect(page.locator(".p12-supply")).toBeVisible();
      const audits = [];
      for (const name of auditTabs) {
        await tab(page, name);
        if (name === "Заказы поставщикам") {
          await page
            .getByRole("combobox", { name: "Статус заказов", exact: true })
            .click();
          await page.getByRole("option", { name: "Все", exact: true }).click();
        }
        const report = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        expect(
          report.violations.map((v) => ({
            id: v.id,
            nodes: v.nodes.map((n) => n.target),
          })),
          `${name}/${theme}/${density}`,
        ).toEqual([]);
        audits.push({
          name,
          theme,
          density,
          violations: report.violations.length,
        });
        if (theme === "light" && density === "comfort")
          await page.screenshot({
            path: `${evidence}/screen-${auditTabs.indexOf(name)}-light-comfort-1440.png`,
          });
      }
      writeFileSync(
        `${evidence}/axe-${theme}-${density}.json`,
        JSON.stringify(audits, null, 2),
      );
      if (theme === "dark" && density === "spacious") {
        await page.setViewportSize({ width: 1920, height: 1080 });
        await tab(page, "Планы поставок");
        await page.screenshot({
          path: `${evidence}/shipments-dark-spacious-1920.png`,
          animations: "disabled",
        });
        await page.setViewportSize({ width: 390, height: 844 });
        await expect
          .poll(() =>
            page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth + 1,
            ),
          )
          .toBe(true);
        await page.screenshot({
          path: `${evidence}/shipments-dark-spacious-390.png`,
          animations: "disabled",
        });
      }
      if (theme === "light" && density === "comfort") {
        await page.setViewportSize({ width: 390, height: 844 });
        await tab(page, "Поставщики");
        await expect
          .poll(() =>
            page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth + 1,
            ),
          )
          .toBe(true);
        await page.screenshot({
          path: `${evidence}/suppliers-light-comfort-390.png`,
          animations: "disabled",
        });
      }
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      ).toBe(true);
    });
  }
}

test("head: cached navigation and facade response fit the acceptance budgets", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const start = Date.now();
  await page.goto("/supply");
  await expect(
    page.locator('.p12-supply [role="tabpanel"][data-state="active"]'),
  ).toBeVisible();
  await expect(page.locator(".p12-supply .skeleton")).toHaveCount(0);
  const firstScreen = Date.now() - start;
  await tab(page, "Заказы поставщикам");
  await tab(page, "Поставщики");
  const samples = await page.evaluate(async () => {
    const values: number[] = [];
    for (let index = 0; index < 10; index++) {
      const target = index % 2 ? "suppliers" : "orders";
      const label = index % 2 ? "Поставщики" : "Заказы поставщикам";
      const started = performance.now();
      const button = Array.from(
        document.querySelectorAll<HTMLElement>('[role="tab"]'),
      ).find((node) => node.textContent === label)!;
      button.dispatchEvent(
        new MouseEvent("mousedown", { bubbles: true, button: 0 }),
      );
      await new Promise<void>((resolve, reject) => {
        function ready() {
          if (document.querySelector(`[data-p20-tab="${target}"]`)) resolve();
          else if (performance.now() - started > 2000)
            reject(new Error(`Tab ${target} did not open`));
          else requestAnimationFrame(ready);
        }
        requestAnimationFrame(ready);
      });
      values.push(performance.now() - started);
    }
    return values;
  });
  const responses = [];
  for (let index = 0; index < 5; index++) {
    const started = Date.now();
    expect((await context.request.get(`${base}/workspace`)).status()).toBe(200);
    responses.push(Date.now() - started);
  }
  writeFileSync(
    `${evidence}/performance.json`,
    JSON.stringify(
      {
        first_screen_ms: firstScreen,
        cached_navigation_ms: samples,
        facade_response_ms: responses,
        fixture: "Созданные тестом записи стенда",
      },
      null,
      2,
    ),
  );
  expect(firstScreen).toBeLessThan(2000);
  expect(Math.max(...samples)).toBeLessThan(200);
  expect(Math.max(...responses)).toBeLessThan(500);
});

test("head: legacy screens use the same local fixture for visual comparison", async ({
  page,
  context,
}) => {
  test.setTimeout(180_000);
  await login(context, "head");
  await context.route("http://127.0.0.1:13096/api/**", async (route) => {
    if (route.request().method() !== "GET") return route.abort();
    const url = new URL(route.request().url());
    const response = await route.fetch({
      url: `${origin}${url.pathname}${url.search}`,
      headers: { ...route.request().headers(), Origin: origin },
    });
    await route.fulfill({ response });
  });
  const screens = [
    "/supply",
    "/supply/orders",
    "/supply/suppliers",
    "/supply/lots",
    "/supply/shipments",
    "/tools/supplier-sku-conditions",
    "/supply/parameters",
    "/tools/supply-risk",
    "/tools/quarantine",
    "/supply/issues",
  ];
  for (const [index, path] of screens.entries()) {
    const response = await page.goto(`http://127.0.0.1:13096${path}`);
    if (!response?.ok()) {
      writeFileSync(
        `${evidence}/legacy-status.json`,
        JSON.stringify(
          {
            path,
            status: response?.status(),
            reason:
              "Существующий аудит-стенд вернул ошибку до загрузки интерфейса; не перезапускался",
          },
          null,
          2,
        ),
      );
      test.skip(
        true,
        `Аудит-стенд 13096: HTTP ${response?.status()}; требуется владелец стенда`,
      );
    }
    await page.getByRole("main").waitFor();
    await expect(page.getByText(/P20/).first()).toBeVisible();
    await page.screenshot({
      path: `${evidence}/legacy-${index}-light-comfort-1440.png`,
    });
  }
});

test("P1 registry prototype for comparison with the supply registry", async ({
  page,
}) => {
  await page.goto(`${origin}/lab/screens/products`);
  await expect(
    page.getByRole("heading", { name: "Товары", exact: true }).first(),
  ).toBeVisible();
  await page.screenshot({
    path: `${evidence}/prototype-products-light-comfort-1440.png`,
  });
});

for (const role of ["manager", "designer"] as const) {
  test(`${role}: procurement writes denied and only permitted warehouse screens visible`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    for (const path of [
      "workspace",
      "suppliers",
      "shipment-plans",
      "parameters",
      "inventory/quarantine",
    ])
      expect((await context.request.get(`${base}/${path}`)).status()).toBe(403);
    expect(
      (
        await context.request.post(`${base}/orders`, {
          headers: { Origin: origin },
          data: {},
        })
      ).status(),
    ).toBe(403);
    await page.goto("/supply");
    await expect(page.locator(".p12-supply")).toBeVisible();
    await expect(
      page.getByRole("tab", { name: "Заказы поставщикам", exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("tab", { name: "Поставщики", exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("tab", { name: "Планы поставок", exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("tab", { name: "Остатки", exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: `${evidence}/${role}-stock-light-comfort-1440.png`,
    });
  });
}
