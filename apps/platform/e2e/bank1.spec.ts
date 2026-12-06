import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { waitForScreen } from "./doc-shots";

const origin = process.env.DOC_ORIGIN!;
const imports = "/finance?tab=expenses&expenseTab=imports#bank-statements";
const statement = join(import.meta.dirname, "fixtures", "bank1-statement.txt");
const exportedStatement = readFileSync(statement, "utf8");
const number = exportedStatement.match(/РасчСчет=(\d{20})/g)![1].split("=")[1];
const allowed = [
  /^\/api\/v3\/me\/prefs$/,
  /^\/api\/v3\/finance\/bank-accounts$/,
  /^\/api\/v3\/finance\/bank-statements\/(?:preview|[\w-]+\/apply)$/,
  /^\/api\/v3\/imports\/(?:inspect|preview)$/,
  /^\/api\/v3\/finance\/advanced\/payouts\/ozon\/[\w%@-]+\/match$/,
];

async function login(context: BrowserContext, role: "head" | "manager") {
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    return url.origin === origin && (["GET", "HEAD"].includes(method) ||
      allowed.some((rule) => rule.test(url.pathname)))
      ? route.continue()
      : route.abort("blockedbyclient");
  });
  const result = await context.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: "doc-" + role, password: "doc-local-fixture-only" },
  });
  expect(result.ok(), await result.text()).toBe(true);
}

async function open(page: Page, address: string) {
  await page.goto(address, { waitUntil: "domcontentloaded" });
  await waitForScreen(page);
  const tour = page.locator(".p23-tour-progress").filter({ visible: true });
  if (await tour.count()) await tour.getByRole("button", { name: "Пропустить" }).click();
}

test.describe("BANK1 · банковская выписка и сверка", () => {
  test.skip(process.env.DOC_WORK_PREFIX !== "codex-BANK1-browser" || process.env.DOC_MODE !== "check");

  test("загрузить выписку, проверить проводки и подтвердить расхождение", async ({ page, context }) => {
    await login(context, "head");
    await open(page, "/finance?tab=payouts");
    await expect(page.getByText("Банковская выписка ещё не загружена")).toBeVisible();
    await page.getByText("Добавить счёт и загрузить выписку", { exact: false }).click();
    await expect(page.getByRole("heading", { name: "Банковские счета" })).toBeVisible();
    await page.getByRole("button", { name: "Добавить счёт", exact: true }).click();
    const account = page.getByRole("dialog", { name: "Добавить счёт" });
    await account.getByLabel("Название счёта").fill("Второй учебный счёт");
    await account.getByLabel("Банк", { exact: true }).fill("Учебный банк");
    await account.getByLabel("Номер счёта").fill(number);
    await account.getByLabel("БИК").fill("000000002");
    await account.getByRole("button", { name: "Сохранить счёт" }).click();
    await expect(account).toBeHidden();
    await expect(page.getByText(/•••• 2002/)).toBeVisible();
    await expect(page.getByText(number)).toHaveCount(0);

    const file = page.getByLabel("Выписка в формате 1С", { exact: true });
    await file.setInputFiles(statement);
    await page.getByRole("button", { name: "Проверить выписку" }).click();
    const preview = page.getByRole("dialog", { name: "Предпросмотр банковской выписки" });
    await expect(preview.getByText("Новые операции: 7 · Уже есть: 1 · Требуют проверки: 0")).toBeVisible();
    await expect(preview.getByText("•••• 3104")).toBeVisible();
    await preview.getByRole("button", { name: "Провести операции" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Выплат сверено: 5" })).toBeVisible();
    await page.getByRole("button", { name: "Проверить выписку" }).click();
    await expect(preview.getByText("Выписка уже проведена. Повторных операций нет.")).toBeVisible();

    await open(page, "/finance?tab=payouts");
    await expect(page.getByText("Банковская выписка ещё не загружена")).toHaveCount(0);
    await expect(page.getByText("Сошлось", { exact: true }).first()).toBeVisible();
    await open(page, "/finance?tab=reconciliation&provider=ozon");
    await expect(page.getByText("Автоматически по выписке", { exact: true }).first()).toBeVisible();
    const difference = page.locator("article").filter({ hasText: "Проверьте сопоставление" })
      .filter({ hasText: "OZON · Учебная сверка" });
    await expect(difference.getByRole("button", { name: "Подтвердить поступление из журнала" })).toBeVisible();
    const confirmed = page.waitForResponse((response) =>
      response.request().method() === "POST" && response.url().endsWith("/match"));
    await difference.getByRole("button", { name: "Подтвердить поступление из журнала" }).click();
    expect(await (await confirmed).json()).toMatchObject({ state: "mismatch" });
    await expect(page.getByText(/Расхождение:\s*10,50/)).toBeVisible();

    await open(page, "/finance?tab=calendar&months=2026-11,2026-12");
    await expect(page.getByText("Второй учебный счёт", { exact: true }).first()).toBeVisible();
    await open(page, "/home");
    await expect(page.getByText(/Выписка не загружалась .* · Расчётный счёт/)).toBeVisible();
  });

  test("сопоставить колонки CSV в мастере", async ({ page, context }) => {
    await login(context, "head");
    await open(page, imports);
    await page.getByRole("link", { name: "Загрузить CSV или XLSX", exact: true }).click();
    const primary = exportedStatement.match(/РасчСчет=(\d{20})/)![1];
    await page.getByLabel("Файл XLSX или CSV", { exact: true }).setInputFiles({
      name: "bank1-test.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(`Дата;Сумма;Номер счёта;Номер платежа;Контрагент\n02.12.2026;-35,05;${primary};0082;Учебный поставщик\n`),
    });
    await page.getByRole("button", { name: "Прочитать файл" }).click();
    await page.getByRole("button", { name: "Далее" }).click();
    await expect(page.getByRole("button", { name: "Подобрать ИИ" })).toHaveCount(0);
    await page.getByRole("button", { name: "Предпросмотр", exact: true }).click();
    await expect(page.getByText("Новые операции: 1")).toBeVisible();
    await expect(page.getByText("Учебный поставщик", { exact: true })).toBeVisible();
  });

  test("менеджер не получает банковские данные и действия", async ({ page, context }) => {
    await login(context, "manager");
    const result = await context.request.get(origin + "/api/v3/finance/bank-accounts");
    expect(result.status()).toBe(403);
    await open(page, imports);
    await expect(page.getByRole("button", { name: "Добавить счёт" })).toHaveCount(0);
    await expect(page.getByLabel("Выписка в формате 1С", { exact: true })).toHaveCount(0);
  });
});
