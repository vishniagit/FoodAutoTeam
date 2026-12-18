import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const origin = "http://127.0.0.1:13192";
async function login(context: BrowserContext, role = "head") {
  expect(
    (
      await context.request.post(origin + "/api/auth/local/login", {
        headers: { Origin: origin },
        data: { login: "i12-" + role, password: fixturePassword() },
      })
    ).status(),
  ).toBe(200);
  await context.route("**/api/v3/me", async (route) => {
    const response = await route.fetch();
    const me = await response.json();
    me.prefs = {
      ...me.prefs,
      theme: "light",
      reduced_motion: true,
      open_tabs: [],
      help_progress: Object.fromEntries(
        [
          "shell",
          "home",
          "feedback",
          "products",
          "sales",
          "finance",
          "settings",
          "insights",
        ].map((k) => [k + "-v1", "skipped"]),
      ),
    };
    await route.fulfill({ response, json: me });
  });
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v3/events")
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": I12\n\n",
      });
    return ["127.0.0.1", "localhost"].includes(url.hostname)
      ? route.fallback()
      : route.abort();
  });
}

test("home: personal summary, anomalies, block explanation and follow-up", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/home");
  const summary = page.locator(".card").filter({
    has: page.getByRole("heading", { name: "Сводка дня", exact: true }),
  });
  await summary.getByRole("button", { name: "Обновить" }).click();
  await expect(summary.getByText("Откройте очередь задач")).toBeVisible();
  const anomalies = page.locator(".card").filter({
    has: page.getByRole("heading", { name: "Аномалии", exact: true }),
  });
  await expect(
    anomalies.getByRole("button", { name: "Почему?" }).first(),
  ).toBeVisible();
  const block = page.locator("main .kpi[data-block-menu]:visible").first();
  await block.click({ button: "right", position: { x: 12, y: 12 } });
  await page
    .getByRole("menuitem", { name: "Спросить ИИ об этом блоке" })
    .click();
  const panel = page.getByRole("dialog", { name: "Спросить ИИ", exact: true });
  await expect(
    panel.getByText(
      "Показатели изменились; причина по этим данным неизвестна.",
    ),
  ).toBeVisible();
  await panel.getByLabel("Уточнение по этому блоку").fill("Что проверить?");
  const request = page.waitForRequest(
    (r) =>
      r.url().endsWith("/api/v3/ai/block-context") && r.method() === "POST",
  );
  await panel.getByRole("button", { name: "Задать уточнение" }).click();
  expect((await request).postDataJSON().question).toBe("Что проверить?");
  await expect(
    panel.getByText(
      "Показатели изменились; причина по этим данным неизвестна.",
    ),
  ).toBeVisible();
  expect(
    (
      await new AxeBuilder({ page })
        .include('[role="dialog"]')
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.screenshot({ path: "/tmp/codex-I12-browser/block-panel.png" });
});

test("feedback: AI draft stays editable and batch queue is bounded", async ({
  page,
  context,
}) => {
  await login(context, "manager");
  await page.goto("/feedback");
  await page
    .getByRole("button", { name: "Открыть ответ", exact: true })
    .first()
    .click();
  const panel = page.getByRole("dialog");
  await panel.getByRole("button", { name: "Черновик ИИ", exact: true }).click();
  const input = panel.getByRole("textbox", {
    name: "Ответ покупателю",
    exact: true,
  });
  await expect(input).toHaveValue(/Спасибо за обратную связь/);
  await input.fill("Спасибо! Проверили ваш комментарий вручную.");
  await expect(input).toHaveValue(
    "Спасибо! Проверили ваш комментарий вручную.",
  );
  // No send/confirmation click: drafting alone must not create a marketplace action.
  await page.keyboard.press("Escape");
  const request = page.waitForRequest((r) =>
    r.url().endsWith("/api/v3/feedback/drafts/batch"),
  );
  await page
    .getByRole("button", { name: /Черновики для отзывов без ответа/ })
    .click();
  expect((await request).postDataJSON().ids.length).toBeLessThanOrEqual(50);
});

test("insights: manager sees units and can explain without the admin assistant", async ({
  page,
  context,
}) => {
  await login(context, "manager");
  await page.goto("/insights?tab=anomalies");
  await expect(
    page.getByRole("tab", { name: "Аномалии", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  const data = await (
    await context.request.get(origin + "/api/v3/insights/anomalies")
  ).json();
  expect(
    data.items.every(
      (r: { metric: string }) => !["revenue", "expense"].includes(r.metric),
    ),
  ).toBe(true);
  await page.getByRole("button", { name: "Почему?" }).first().click();
  await expect(
    page.getByText("Показатели изменились; причина по этим данным неизвестна."),
  ).toBeVisible();
  await expect(page.locator(".assistant-panel")).toHaveCount(0);
});

test("finance: AI label suggestion enters the existing rule preview", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/finance?tab=expenses&new_articles=1");
  await page
    .getByRole("button", { name: "Подсказать статьи ИИ", exact: true })
    .click();
  await expect(
    page.getByText(
      "Подсказки ИИ готовы. Проверьте статью через предпросмотр правила.",
    ),
  ).toBeVisible();
  const row = page
    .locator(".n8-unknown:visible")
    .filter({ hasText: "зюзюбрик" })
    .first();
  await expect(row.getByText("ИИ ·", { exact: true })).toBeVisible();
  await row
    .getByRole("button", { name: "Принять подсказку", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: /Предпросмотр/ }),
  ).toBeVisible();
});

test("products: price advice creates a human task after Apply", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/products/sku?tab=economics");
  const card = page.locator(".card").filter({
    has: page.getByRole("heading", {
      name: "Рекомендация цены",
      exact: true,
    }),
  });
  await card
    .getByRole("button", { name: "Рекомендация цены", exact: true })
    .click();
  await expect(
    card.getByText("Проверить цену с учётом расходов"),
  ).toBeVisible();
  const request = page.waitForResponse(
    (r) => r.url().endsWith("/apply-price") && r.request().method() === "POST",
  );
  await card.getByRole("button", { name: "Применить", exact: true }).click();
  expect((await request).status()).toBe(201);
  await expect(
    card.getByText("Задача на изменение цены создана"),
  ).toBeVisible();
  await card.screenshot({ path: "/tmp/codex-I12-browser/price-advice.png" });
  await page.goto("/sales?tab=elasticity");
  await expect(
    page.getByRole("button", { name: "Рекомендация цены", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Рекомендация цены", exact: true })
    .click();
  await expect(
    page.getByText("Проверить цену с учётом расходов"),
  ).toBeVisible();
});

test("settings: functions show switches, limits and spend; user hashes stay hidden", async ({
  page,
  context,
}) => {
  await login(context, "admin");
  await page.goto("/settings?tab=ai");
  await expect(
    page.getByRole("switch", { name: /Включено.*Спросить ИИ об этом блоке/ }),
  ).toBeVisible();
  await expect(
    page
      .locator(".ai-function")
      .first()
      .getByText("Месячный лимит", { exact: true }),
  ).toBeVisible();
  const hashes = await page.locator("main").innerText();
  expect(hashes).not.toMatch(/\b[a-f0-9]{64}\b/);
  await page
    .locator(".ai-function")
    .first()
    .screenshot({ path: "/tmp/codex-I12-browser/ai-function.png" });
});
