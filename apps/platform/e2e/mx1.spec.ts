import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const origin = "http://127.0.0.1:13280";
const ownerXlsx = fileURLToPath(
  new URL("../../../.mx1-data/matrix-sanitized.xlsx", import.meta.url),
);
const evidence = fileURLToPath(
  new URL("../../../docs/platform/reports/MX1-shots/", import.meta.url),
);
const fixture = join(process.env.TMPDIR ?? "", "acceptance.xlsx");
const matrix = "/products?tab=matrix";
const browserHeaders = { Origin: origin };

async function signIn(context: BrowserContext, role: string, theme = "light") {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  const login = await context.request.post(origin + "/api/auth/local/login", {
    headers: browserHeaders,
    data: { login: "mx-" + role, password: "mx-local-fixture-only" },
  });
  expect(login.status()).toBe(200);
  const preferences = await context.request.put(origin + "/api/v3/me/prefs", {
    headers: browserHeaders,
    data: {
      theme,
      reduced_motion: true,
      onboarding: { dismissed: true },
      help_progress: {
        "shell-v1": "skipped",
        "home-v1": "skipped",
        "products-v1": "skipped",
        "supply-v1": "skipped",
      },
    },
  });
  expect(preferences.status()).toBe(200);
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
  return dialog;
}

const formSearch = (page: Page) =>
  page.getByRole("searchbox", {
    name: "Поиск по коду, ID, артикулу, SKU или ШК",
  });
const capture = async (page: Page, name: string) => {
  mkdirSync(evidence, { recursive: true });
  await page.screenshot({ path: join(evidence, name + ".png") });
};

test("owner matrix, decisions, batch retry, code history and export", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 1440, height: 1050 });
  await signIn(context, "head");
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("response", (response) => {
    if (
      response.status() >= 500 &&
      new URL(response.url()).pathname.startsWith("/api/")
    ) {
      problems.push(`${response.status()} ${new URL(response.url()).pathname}`);
    }
  });
  await openMatrix(page);

  let dialog = await upload(page, ownerXlsx);
  await expect(dialog.getByText(/835248243 повторяется/).first()).toBeVisible();
  await expect(dialog.getByText(/Яндекс Маркет 1201010233/)).toBeVisible();
  await expect(dialog.getByRole("checkbox", { checked: true })).toHaveCount(0);
  const create = dialog
    .getByRole("checkbox", { name: /Создать компонент/ })
    .first();
  const firstCreated = (await create.getAttribute("aria-label"))?.split(
    " · ",
  )[0];
  expect(firstCreated).toBeTruthy();
  await create.check();
  await dialog
    .getByRole("button", { name: "Применить", exact: true })
    .dblclick();
  await expect(
    page.getByRole("status").filter({ hasText: "Изменения применены (1)" }),
  ).toBeVisible();

  dialog = await upload(page, ownerXlsx);
  await expect(
    dialog.getByRole("checkbox", {
      name: new RegExp(`^${firstCreated} · Создать`),
    }),
  ).toHaveCount(0);
  for (const [match, group] of [
    [/2939389442/, /Отсутствуют в матрице/],
    [/Яндекс Маркет 1201010233/, /Нужно решение/],
    [/835248243 повторяется/, /Ошибки матрицы/],
  ] as const) {
    const section = dialog
      .locator("details")
      .filter({ has: page.locator("summary").filter({ hasText: group }) });
    if ((await section.getAttribute("open")) === null)
      await section.locator("summary").click();
    const row = section.locator("li").filter({ hasText: match }).first();
    await row.getByRole("button", { name: "Принять решение" }).click();
    const review = page.getByRole("dialog", { name: "Принять решение" });
    await review
      .getByRole("textbox", { name: "Причина" })
      .fill("Проверка сценария на изолированном стенде");
    await review
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    await expect(review).toBeHidden();
    dialog = page.getByRole("dialog", { name: "Расхождения матрицы и статусов" });
    await expect(dialog.locator("li").filter({ hasText: match })).toHaveCount(
      match.source.includes("повторяется") ? 1 : 0,
    );
  }
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();

  await formSearch(page).fill("MX-OLD-SET");
  await expect(
    page.getByText("Проверочный набор", { exact: true }),
  ).toBeVisible();
  mkdirSync(evidence, { recursive: true });
  dialog = await upload(page, fixture);
  for (const name of [
    /^MX-PIECE · Создать компонент/,
    /^MX-SET · Задать состав/,
  ]) {
    await dialog.getByRole("checkbox", { name }).check();
  }
  await expect(
    dialog.getByRole("checkbox", { name: /^MX-SET · Сменить код/ }),
  ).toBeChecked();
  await expect(
    dialog.getByRole("checkbox", { name: /^MX-SET · Привязать OZON/ }),
  ).toBeChecked();
  await expect(
    dialog.locator("details").filter({ hasText: /Отсутствуют в матрице/ }),
  ).not.toHaveAttribute("open");
  await capture(page, "batch-preview");
  let interrupted:
    { status: number; payload: unknown; result: unknown } | undefined;
  await page.route(
    "**/v3/products/matrix/apply",
    async (route) => {
      const committed = await route.fetch();
      interrupted = {
        status: committed.status(),
        payload: route.request().postDataJSON(),
        result: await committed.json(),
      };
      await route.abort("failed");
    },
    { times: 1 },
  );
  const applyButton = dialog.getByRole("button", {
    name: "Применить",
    exact: true,
  });
  await applyButton.click();
  await expect(dialog.getByRole("alert")).toHaveText(
    "Связь прервалась. Повторите действие.",
  );
  expect(interrupted?.status).toBe(200);

  const applied = page.waitForResponse((response) =>
    response.url().endsWith("/v3/products/matrix/apply"),
  );
  await applyButton.click();
  const response = await applied;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON()).toEqual(interrupted?.payload);
  expect(await response.json()).toEqual(interrupted?.result);
  await expect(
    page.getByRole("link", { name: "Открыть журнал", exact: true }),
  ).toBeVisible();
  await capture(page, "batch-applied");

  dialog = await upload(page, fixture);
  await expect(dialog.getByRole("checkbox")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  dialog = await upload(
    page,
    join(process.env.TMPDIR ?? "", "extra-rows.xlsx"),
  );
  await expect(dialog.getByRole("checkbox")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  await formSearch(page).fill("MX-SET");
  await page.getByRole("checkbox", { name: "Только расхождения" }).uncheck();
  const row = page.getByRole("row").filter({ hasText: "Проверочный набор" });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("MX-PIECE × 2");
  await row.getByRole("button", { name: "Сменить код", exact: true }).click();
  let editor = page.getByRole("dialog", { name: "Сменить код" });
  await editor
    .getByRole("textbox", { name: "Код Slim Team" })
    .fill("MX-SET-2026");
  await editor
    .getByRole("textbox", { name: "Причина" })
    .fill("Проверка поиска старого кода");
  await capture(page, "code-editor");
  await editor.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(editor).toBeHidden();
  await formSearch(page).fill("MX-OLD-SET");
  await expect(row).toContainText("MX-SET-2026");
  await row.getByRole("button", { name: "История товара" }).click();
  editor = page.getByRole("dialog", { name: "История товара" });
  await expect(editor).toContainText("MX-SET → MX-SET-2026");
  await expect(editor).toContainText("Карточка привязана");
  await expect(editor).toContainText("Состав изменён");
  await capture(page, "code-history");
  await editor.getByRole("button", { name: "Закрыть", exact: true }).click();

  await page.keyboard.press("Control+k");
  const commands = page.getByRole("dialog");
  await commands.getByRole("combobox").fill("MX-OLD-SET");
  await expect(
    commands.getByRole("option", { name: "Проверочный набор MX-SET-2026" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  for (const path of [
    "/supply?tab=fulfillment",
    "/supply?tab=replenishment",
    "/products/mx-fixed-set?tab=data",
  ]) {
    await page.goto(path);
    await expect(page.locator("main")).toBeVisible();
    if (path.includes("tab=fulfillment"))
      await expect(
        page.getByText("Подтверждение сопоставления", { exact: true }).first(),
      ).toBeVisible();
    if (path.includes("tab=replenishment"))
      await expect(
        page.getByRole("tab", { name: "Что заказать" }),
      ).toHaveAttribute("aria-selected", "true");
    if (path.includes("tab=data"))
      await expect(
        page.getByText("Внутренний ID", { exact: true }),
      ).toBeVisible();
  }

  await openMatrix(page);
  const event = page.waitForEvent("download");
  await page.getByRole("button", { name: "Скачать матрицу" }).click();
  const destination = join(process.env.TMPDIR ?? "", "mx-export.xlsx");
  await (await event).saveAs(destination);
  dialog = await upload(page, destination);
  await expect(
    dialog.locator("summary").filter({ hasText: /^Соответствует каталогу \(/ }),
  ).toBeVisible();
  await expect(dialog.locator("details")).toHaveCount(1);
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  const input = page.locator('input[type="file"][accept=".xlsx"]');
  for (const [file, message] of [
    ["wrong-sheet.xlsx", /Не найден лист с заголовками матрицы/],
    ["missing-columns.xlsx", /отсутствуют колонки: SKU WB/],
    ["formula.xlsx", /В ячейке G2 формула/],
  ] as const) {
    await input.setInputFiles(join(process.env.TMPDIR ?? "", file));
    await expect(
      page.getByRole("alert").filter({ hasText: message }),
    ).toBeVisible();
  }
  for (const [buffer, message] of [
    [Buffer.from("не XLSX"), /Повреждённый XLSX/],
    [Buffer.alloc(0), /Файл XLSX пуст/],
  ] as const) {
    await input.setInputFiles({
      name: "wrong.xlsx",
      mimeType: "application/octet-stream",
      buffer,
    });
    await expect(
      page.getByRole("alert").filter({ hasText: message }),
    ).toBeVisible();
  }
  expect(problems).toEqual([]);
});

for (const role of ["head", "manager"]) {
  for (const theme of ["light", "dark"]) {
    for (const width of [1440, 390]) {
      test(`${role} ${theme} ${width}`, async ({ page, context }) => {
        await page.setViewportSize({
          width,
          height: width === 390 ? 900 : 1050,
        });
        await signIn(context, role, theme);
        await openMatrix(page);
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        const matrixView = page.locator(".mx-matrix");
        await formSearch(page).fill("MX-SET-2026");
        await matrixView
          .getByRole("checkbox", { name: "Только расхождения" })
          .uncheck();
        await expect(
          matrixView.getByText("Проверочный набор", { exact: true }),
        ).toBeVisible();
        await expect(
          matrixView.getByRole("button", { name: "Сменить код" }),
        ).toHaveCount(role === "head" ? 1 : 0);
        if (width === 390) {
          const width = await matrixView
            .locator(".mx-table-scroll")
            .evaluate((node) => ({
              visible: node.clientWidth,
              content: node.scrollWidth,
            }));
          expect(width.content).toBeLessThanOrEqual(width.visible + 1);
        }
        const axe = await new AxeBuilder({ page })
          .include(".mx-matrix")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        expect(axe.violations.map((v) => v.id)).toEqual([]);
        await capture(page, `${role}-${theme}-${width}`);

        if (role === "manager" && width === 390 && theme === "light") {
          const dialog = await upload(page, fixture);
          await expect(
            dialog.getByRole("button", { name: "Применить", exact: true }),
          ).toHaveCount(0);
          const write = await context.request.post(
            origin + "/api/v3/products/matrix/apply",
            { headers: browserHeaders, data: {} },
          );
          expect(write.status()).toBe(403);
        }
      });
    }
  }
}
