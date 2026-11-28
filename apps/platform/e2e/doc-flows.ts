import { join } from "node:path";
import { expect, type Locator, type Page } from "@playwright/test";
import type { Shot } from "../src/help/article";

const work = process.env.TMPDIR!;
const product = "Арахис с замечаниями";
const chooseProduct = (page: Page) =>
  main(page).locator('[data-focus-key="product-preview:issues"]').first();
const matrixSearch = "Поиск по коду, ID, артикулу, SKU или ШК";

const button = (scope: Page | Locator, name: string | RegExp) =>
  scope.getByRole("button", { name, exact: typeof name === "string" }).first();
const field = (scope: Page | Locator, name: string) =>
  scope.getByLabel(name, { exact: true }).first();
const text = (scope: Page | Locator, value: string | RegExp) =>
  scope.getByText(value, { exact: typeof value === "string" }).first();
const dialog = (page: Page) => page.getByRole("dialog").last();
const row = (page: Page, value: string) =>
  page.getByRole("row").filter({ hasText: value }).first();
const main = (page: Page) => page.locator(".p23-route:not([hidden])");
const click = async (locator: Locator) => {
  await locator.click();
  return locator;
};
const check = async (locator: Locator) => {
  await expect(locator).toBeVisible();
  return locator;
};
const filter = async (page: Page, label: string, value: string) => {
  const trigger = page
    .getByRole("combobox", { name: label, exact: true })
    .first();
  await trigger.click();
  await page.getByRole("option", { name: value, exact: true }).click();
  return trigger;
};
type Flow = (page: Page) => Promise<Locator>;

export const legacyFlows: Record<string, Flow> = {
  "day-layout": async (page) => {
    const control = main(page)
      .getByText("Настроить экран", { exact: true })
      .first();
    await click(control);
    await check(button(page, "Сбросить к стандартному"));
    await click(button(page, "Готово"));
    return control;
  },
  "product-find": async (page) => {
    const search = field(main(page), "Поиск товара");
    await search.fill("Арахис");
    await check(chooseProduct(page));
    return search;
  },
  "product-pause": async (page) => {
    await click(chooseProduct(page));
    await expect(page).toHaveURL(/\/products\/issues(?:[?#]|$)/);
    await page.reload({ waitUntil: "domcontentloaded" });
    await click(main(page).getByText("Отключить…", { exact: true }).first());
    await click(button(dialog(page), "Через месяц"));
    await check(button(dialog(page), /^Отключить 1/));
    return dialog(page);
  },
  "product-audit": async (page) => {
    const filter = await click(
      page.getByText("Только с ошибками", { exact: true }).first(),
    );
    await check(
      main(page).getByRole("tab", { name: "Аудит карточек", exact: true }),
    );
    return filter;
  },
  "product-link": async (page) => {
    await field(main(page), "Поиск предложения").fill("TO-NUT-NEW");
    await click(button(row(page, "TO-NUT-NEW"), "Привязать"));
    await check(field(dialog(page), "Единиц товара в предложении"));
    await check(button(dialog(page), "Сохранить"));
    return dialog(page);
  },
  "matrix-upload": async (page) => {
    await page
      .locator('input[type="file"][accept=".xlsx"]')
      .setInputFiles(join(work, "matrix.xlsx"));
    const preview = page.getByRole("dialog", { name: "Предпросмотр матрицы" });
    const statuses = preview
      .locator("details")
      .filter({
        has: page.locator("summary").filter({ hasText: /^Статусы/ }),
      })
      .first();
    if (
      !(await statuses.evaluate(
        (element) => (element as HTMLDetailsElement).open,
      ))
    )
      await statuses.locator("summary").click();
    await statuses.getByRole("checkbox").first().check();
    await expect(button(preview, "Применить")).toBeEnabled();
    return statuses;
  },
  "matrix-code": async (page) => {
    await field(main(page), matrixSearch).fill("TO-START");
    await click(button(row(page, "TO-START"), "Сменить код"));
    await field(dialog(page), "Код Slim Team").fill("TO-START-NEW");
    await field(dialog(page), "Причина").fill("Учебная проверка");
    await check(button(dialog(page), "Сохранить"));
    return dialog(page);
  },
  "matrix-bundle": async (page) => {
    await field(main(page), matrixSearch).fill("TO-START");
    await click(button(row(page, "TO-START"), "Изменить состав"));
    await check(button(dialog(page), "Добавить компонент"));
    return dialog(page);
  },
  "task-create": async (page) => {
    await click(button(main(page), "Создать задачу"));
    await check(dialog(page));
    await dialog(page)
      .getByRole("textbox")
      .first()
      .fill("Подготовить учётный отчёт");
    return dialog(page);
  },
  "task-board": async (page) => {
    const board = await check(main(page).locator(".p3-tasks"));
    return check(text(board, "Сверить поставку арахиса"));
  },
  "sales-overview": async (page) => {
    await click(button(main(page), /^Период:/));
    return check(page.locator(".period-picker").filter({ visible: true }));
  },
  "sales-abc": async (page) => {
    return check(
      main(page)
        .getByRole("heading", { name: /ABC.*выруч/ })
        .first(),
    );
  },
  "sales-funnel": async (page) => {
    return check(
      main(page)
        .getByRole("heading", { name: "Воронка продаж · WB", exact: true })
        .first(),
    );
  },
  "report-build": async (page) => {
    const control = main(page)
      .getByRole("combobox", { name: "Источник", exact: true })
      .first();
    await click(control);
    await check(page.getByRole("option").first());
    await page.keyboard.press("Escape");
    return control;
  },
  "pnl-compare": async (page) => {
    await click(button(main(page), /^Месяц:/));
    return check(page.locator(".period-picker").filter({ visible: true }));
  },
  "finance-close": async (page) => {
    const current = new Date()
      .toLocaleString("sv-SE", {
        year: "numeric",
        month: "2-digit",
        timeZone: "Europe/Moscow",
      })
      .replaceAll(" ", "-");
    await page.goto("/finance?tab=close&month=" + current, {
      waitUntil: "domcontentloaded",
    });
    return check(main(page).locator(".p6-checklist li").first());
  },
  "finance-costs": async (page) => {
    await check(button(row(page, "ISSUES"), "История правок"));
    await click(button(row(page, "ISSUES"), "Новая версия"));
    await check(text(dialog(page), "Новая версия"));
    return check(dialog(page));
  },
  "supply-stock": async (page) => {
    await field(main(page), "Поиск по названию или артикулу").fill("Арахис");
    return check(main(page).getByText(product, { exact: true }).first());
  },
  "supply-order": async (page) => {
    await page.goto("/supply?tab=orders", { waitUntil: "domcontentloaded" });
    await click(button(main(page), "Новый заказ"));
    await filter(page, "Поставщик", "Северные зёрна");
    await field(dialog(page), "Количество, шт.").fill("24");
    await field(dialog(page), "Цена за единицу, ₽").fill("100");
    return check(button(dialog(page), "Создать заказ"));
  },
  "feedback-review": async (page) => {
    const reviews = main(page).locator(".p11-row").filter({
      hasText: "После перевозки шов пачки разошёлся.",
    });
    await click(button(reviews, "Открыть ответ"));
    await field(dialog(page), "Ответ покупателю").fill("Спасибо за ваш отзыв!");
    await dialog(page)
      .getByRole("checkbox", { name: "Ответ проверен", exact: true })
      .check();
    await click(button(dialog(page), "Отправить"));
    return check(page.locator(".p11-preview"));
  },
  "feedback-template": async (page) => {
    await click(button(main(page), "Создать шаблон"));
    await field(dialog(page), "Название шаблона").fill("Учебный ответ");
    return check(dialog(page));
  },
  "auto-rule": async (page) => {
    await click(button(main(page), "Создать правило"));
    const enabled = dialog(page).getByRole("switch", { name: "Включено" });
    if ((await enabled.getAttribute("aria-checked")) === "true")
      await enabled.click();
    await enabled.click();
    await expect(enabled).toHaveAttribute("aria-checked", "true");
    return check(dialog(page));
  },
  "table-create": async (page) => {
    await click(button(main(page), "Создать таблицу"));
    return check(dialog(page));
  },
  "factory-start": async (page) => {
    await click(button(main(page), /Арахис с замечаниями/));
    return check(text(main(page), "Товар и площадки"));
  },
  "team-person": async (page) => {
    const search = field(main(page), "Поиск по имени или роли");
    await search.fill("Марина");
    await check(text(main(page), "Марина Соколова"));
    return search;
  },
  "settings-synchronizations": async (page) => {
    await check(
      main(page)
        .getByRole("heading", { name: /Синхронизац/ })
        .first(),
    );
    return check(main(page).locator("[data-p12-settings=synchronizations]"));
  },
  "settings-attention": async (page) => {
    await click(button(main(page), "Справка: Пороги внимания"));
    await check(page.getByRole("dialog", { name: "Справка: Пороги внимания" }));
    return check(
      page.getByRole("dialog", { name: "Справка: Пороги внимания" }),
    );
  },
  "settings-guide": async (page) => {
    await page.evaluate(() => {
      window.print = () => {
        document.body.dataset.printRequested = "true";
      };
    });
    const control = await click(button(main(page), "Печать"));
    await expect(page.locator("body")).toHaveAttribute(
      "data-print-requested",
      "true",
    );
    await page.emulateMedia({ media: "print" });
    await expect(page.locator(".p12-tabs [role=tablist]").last()).toBeHidden();
    await expect(
      main(page).getByText("Глоссарий", { exact: true }).last(),
    ).toBeVisible();
    await page.emulateMedia({ media: "screen" });
    return control;
  },
};

const roles = {
  кнопка: "button",
  вкладка: "tab",
  ссылка: "link",
  поле: "textbox",
  список: "combobox",
  диалог: "dialog",
  заголовок: "heading",
  строка: "row",
} as const;

function hintedElement(page: Page, instruction: string): Locator {
  const testId = /^(?:testid|data-testid)\s*[:=]\s*(.+)$/i.exec(instruction);
  if (testId)
    return page
      .getByTestId(testId[1].replace(/^["«]|["»]$/g, ""))
      .filter({ visible: true });
  const selector = /^selector:\s*(.+)$/i.exec(instruction);
  if (selector) return page.locator(selector[1]).filter({ visible: true });
  const explicitRole = /^role[=:]\s*(\w+)(?:\s+name[=:]\s*(.+))?$/.exec(
    instruction,
  );
  if (explicitRole) {
    const [, role, name] = explicitRole;
    return page
      .getByRole(role as Parameters<Page["getByRole"]>[0], {
        ...(name && { name: name.replace(/^["«]|["»]$/g, ""), exact: true }),
      })
      .filter({ visible: true });
  }
  const named =
    /^(кнопк[ау]|вкладк[ау]|ссылк[ау]|поле|список|диалог|заголовок|строка)\s*«([^»]+)»$/i.exec(
      instruction,
    );
  if (named) {
    const role = named[1]
      .toLowerCase()
      .replace(/([к])у$/, "$1а") as keyof typeof roles;
    return page
      .getByRole(roles[role], { name: named[2], exact: true })
      .filter({ visible: true });
  }
  if (/^диалог$/i.test(instruction)) return dialog(page);
  const label = /^«?([^«»]+)»?$/.exec(instruction)?.[1] ?? instruction;
  return page.getByText(label, { exact: true }).filter({ visible: true });
}

/** A hint can describe a target or a chain of clicks followed by the target. */
export async function prepareStep(page: Page, shot: Shot) {
  if (!shot.hint && legacyFlows[shot.id]) return legacyFlows[shot.id](page);
  const hints = (shot.hint ?? shot.target).split(/\s*→\s*/);
  for (const action of hints.slice(0, -1))
    await hintedElement(
      page,
      action.replace(/^(?:click:|нажмите)\s*/i, ""),
    ).click();
  return hintedElement(page, hints.at(-1)!);
}
