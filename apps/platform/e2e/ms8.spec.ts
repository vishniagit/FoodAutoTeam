import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const origin = "http://127.0.0.1:13270";
const evidence = fileURLToPath(new URL("../../../docs/platform/reports/MS8-shots/", import.meta.url));
mkdirSync(evidence, { recursive: true });
const screenshot = (name: string) => `${evidence}fix1-${name}.png`;

for (const role of ["head", "manager"]) {
  for (const theme of ["light", "dark"]) {
    for (const width of [1440, 390]) {
      test(`${role} ${theme} ${width}`, async ({ page, context }) => {
        const errors: string[] = [];
        page.on("console", message => {
          if (message.type() === "error") errors.push(message.text());
        });
        page.on("pageerror", error => errors.push(error.message));
        page.on("response", response => {
          if (response.status() >= 400 && new URL(response.url()).pathname.startsWith("/api/")) {
            errors.push(`${response.request().method()} ${new URL(response.url()).pathname} ${response.status()}`);
          }
        });
        await context.route("**/*", route => new URL(route.request().url()).origin === origin
          ? route.continue() : route.abort());
        await page.setViewportSize({ width, height: width === 390 ? 900 : 1100 });
        const login = await context.request.post(origin + "/api/auth/local/login", {
          headers: { Origin: origin }, data: { login: "ms8-" + role, password: fixturePassword() },
        });
        expect(login.status()).toBe(200);
        const prefs = await context.request.put(origin + "/api/v3/me/prefs", {
          headers: { Origin: origin }, data: {
            theme,
            reduced_motion: true,
            onboarding: { dismissed: true },
            help_progress: { "shell-v1": "skipped", "products-v1": "skipped" },
          },
        });
        expect(prefs.status()).toBe(200);
        await page.goto("/products?tab=audit");
        const registry = page.getByRole("region", { name: "Аудит карточек" });
        await expect(registry.getByText(/Карточек 6/)).toBeVisible();
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        await expect(registry.getByText("Мало данных", { exact: true }).first()).toBeAttached();
        const sku = registry.getByRole("link", { name: "Арахис с замечаниями" });
        await expect(sku).toBeVisible();
        if (role === "head") await expect(registry.getByText("Деньги под риском", { exact: true }).first()).toBeVisible();
        else await expect(registry.getByText("Деньги под риском", { exact: true })).toHaveCount(0);
        if (width === 1440) {
          await expect(registry.getByText("Только с ошибками", { exact: true })).toBeVisible();
          await registry.getByRole("combobox", { name: "Площадка" }).click();
          await page.getByRole("option", { name: "Ozon", exact: true }).click();
          await expect(registry.getByText(/Карточек 1/)).toBeVisible();
          await expect(registry.getByRole("link", { name: "Карточка только Ozon" })).toBeVisible();
          await registry.getByRole("combobox", { name: "Площадка" }).click();
          await page.getByRole("option", { name: "Все площадки", exact: true }).click();
          await expect(sku).toBeVisible();
        } else {
          await registry.getByRole("button", { name: "Фильтры (0)" }).click();
          const filters = page.getByRole("dialog", { name: "Фильтры (0)" });
          await expect(filters.getByRole("checkbox", { name: "Только с ошибками" })).toBeVisible();
          await filters.getByRole("button", { name: "Показать результаты" }).click();
        }
        const registryAxe = await new AxeBuilder({ page }).include(".card-audit").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
        expect(registryAxe.violations.map(item => item.id)).toEqual([]);
        await page.screenshot({ path: screenshot(`registry-${role}-${theme}-${width}`) });
        await sku.click();
        await expect(page).toHaveURL(/\/products\/issues\?tab=audit/);
        const detail = page.getByRole("region", { name: "Аудит", exact: true });
        await expect(detail.getByText("Оценка аудита", { exact: true })).toBeVisible();
        await expect(detail.getByText(/Проверено \d+ из \d+/)).toBeVisible();
        await expect(detail.getByRole("heading", { name: "Воронка", exact: true })).toBeVisible();
        await expect(detail.getByText(/Неделя \d{2}\.\d{2}–\d{2}\.\d{2} против/).first()).toBeVisible();
        await expect(detail.getByText("Запас в кабинете закончится раньше срока поставки.")).toBeVisible();
        if (role === "head") {
          await expect(detail.getByText("Деньги под риском", { exact: true })).toBeVisible();
          await expect(detail.getByText("Оценка потерь в дни без остатка достигла порога внимания.")).toBeVisible();
          await expect(detail.getByRole("link", { name: "Настроить цель маржи" }))
            .toHaveAttribute("href", "/settings?tab=attention");
          await expect(detail.getByText("По медиане ваших кластеров, не по рынку.")).toBeVisible();
        } else {
          await expect(detail.getByText("Деньги под риском", { exact: true })).toHaveCount(0);
        }
        await expect(detail.getByRole("link", { name: "Исправить" }).first()).toBeVisible();
        const detailAxe = await new AxeBuilder({ page }).include(".card-audit").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
        expect(detailAxe.violations.map(item => item.id)).toEqual([]);
        if (width === 390) await detail.locator(".card-audit-filters").evaluate(element => element.scrollIntoView({ block: "start" }));
        await expect(page.locator("[data-sonner-toast]:visible")).toHaveCount(0);
        await page.screenshot({ path: screenshot(`card-${role}-${theme}-${width}`) });

        await detail.getByRole("button", { name: /Почему так.*Оценка аудита/ }).click();
        const explanation = page.getByRole("dialog", { name: /Почему так/ });
        await expect(explanation.getByText(/Начальная оценка/)).toBeVisible();
        if (role === "head" && theme === "light" && width === 1440) {
          await expect(explanation.getByText(/^Не настроено: \d+/)).toBeVisible();
          await page.screenshot({ path: screenshot("explain-score") });
          await explanation.getByRole("button", { name: "Закрыть" }).click();
          await detail.getByRole("button", { name: /Почему так.*Деньги под риском/ }).click();
          await expect(explanation.getByText(/Сумма оценок по проверкам/)).toBeVisible();
          await page.screenshot({ path: screenshot("explain-impact") });
        }
        await explanation.getByRole("button", { name: "Закрыть" }).click();
        if (role === "manager" && theme === "light" && width === 1440) {
          const photos = detail.locator(".card-audit-finding").filter({
            has: page.getByRole("heading", { name: "Фото", exact: true }),
          });
          await photos.getByRole("button", { name: "Создать задачу", exact: true }).click();
          await expect(photos.getByRole("status")).toHaveText(/Задача (создана|уже открыта)/);
        }
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        if (role === "head" && theme === "light" && width === 1440) {
          for (const id of ["clean", "no-ads", "ozon-only", "no-cost", "ym-only"]) {
            await page.goto(`/products/${id}?tab=audit`);
            await expect(detail.getByText("Оценка аудита", { exact: true })).toBeVisible();
            if (id === "clean") await expect(detail.getByText("100 / 100", { exact: true })).toBeVisible();
            if (id === "no-ads" || id === "ozon-only") {
              await expect(detail.getByRole("heading", { name: "Реклама и ставки", exact: true })).toHaveCount(0);
            }
            if (id === "ozon-only" || id === "ym-only") {
              if (id === "ozon-only") await expect(detail.getByRole("heading", { name: "Рейтинг контента Ozon" })).toBeVisible();
              const channel = id === "ozon-only" ? "Ozon" : "Яндекс Маркет";
              const settings = detail.locator("details").filter({
                has: page.getByText(`Загрузка отзывов ${channel} выключена в Настройки → Синхронизации.`, { exact: true }),
              });
              const folded = settings.locator("summary");
              await expect(folded).toHaveText("Не настроено: 5");
              await folded.click();
              await expect(settings.getByRole("link", { name: "Открыть настройку" }).first())
                .toHaveAttribute("href", "/settings?tab=synchronizations");
            }
            if (id === "no-cost") await expect(detail.getByText("Действующая себестоимость в рублях отсутствует.")).toBeVisible();
            await page.screenshot({ path: screenshot(`profile-${id}-1440`) });
          }
        }
        expect(errors).toEqual([]);
      });
    }
  }
}
