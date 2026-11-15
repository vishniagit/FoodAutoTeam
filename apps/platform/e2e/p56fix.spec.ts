import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { f } from "../src/sections/finance/copy";
import { periodCopy as t } from "../src/ui/period-copy";
const origin = process.env.PLATFORM_BROWSER_ORIGIN ?? "http://127.0.0.1:13112";
const evidence = new URL(
  "../../../docs/platform/reports/P56fix-evidence/",
  import.meta.url,
).pathname;
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((s) => s.includes("="))
    .map((s) => [s.slice(0, s.indexOf("=")), s.slice(s.indexOf("=") + 1)]),
);
async function settle(page: Page) {
  await expect(page.locator("main .skeleton")).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
  await page
    .locator("[data-sonner-toast] [data-close-button]")
    .evaluateAll((buttons) =>
      buttons.forEach((button) => (button as HTMLButtonElement).click()),
    );
  await page.mouse.move(0, 0);
  await page.evaluate(() =>
    (document.activeElement as HTMLElement | null)?.blur(),
  );
  await page.waitForTimeout(250);
}
test("P56fix: Russian keyboard pickers, revenue basis, single finance tab and matched P1 pairs", async ({
  page,
  context,
}) => {
  mkdirSync(evidence, { recursive: true });
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  const auth = await context.request.post(`${origin}/api/auth/local/login`, {
    headers: { Origin: origin },
    data: { login: "stand-head", password: accounts.STAND_HEAD_PASSWORD },
  });
  expect(auth.status()).toBe(200);
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs;
  const checks: unknown[] = [];
  async function axe(name: string) {
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    checks.push({ name, violations: result.violations });
    expect(result.violations).toEqual([]);
  }
  try {
    for (const theme of ["light", "dark"] as const) {
      for (const density of ["compact", "comfort", "spacious"] as const) {
        expect(
          (
            await context.request.put(`${origin}/api/v3/me/prefs`, {
              headers: { Origin: origin },
              data: {
                ...original,
                theme,
                density,
                open_tabs: [],
                sales: {
                  period: "2026-10",
                  provider: "all",
                  compare: "previous_period",
                },
              },
            })
          ).status(),
        ).toBe(200);
        await page.goto("/sales");
        await expect(page.locator(".p5-overview .chart svg")).toBeVisible();
        await settle(page);
        await expect(page.locator("html")).toHaveAttribute("lang", "ru");
        await expect(page.locator("main")).not.toContainText(
          /Рабочее пространство|fact_sku_day|reports_v3|money_v2|October/,
        );
        await expect(page.locator(".p5-primary-kpis > .kpi")).toHaveCount(4);
        await expect(page.locator(".p5-secondary-kpis > .kpi")).toHaveCount(3);
        await expect(page.locator(".p5-share-bar > span")).toHaveCount(3);
        await page.getByRole("button", { name: /^Период:/ }).click();
        await axe(`month-${theme}-${density}`);
        await page.getByRole("button", { name: t.range, exact: true }).click();
        await page.getByLabel(t.since, { exact: true }).fill("01.10.2026");
        await page.getByLabel(t.until, { exact: true }).fill("07.10.2026");
        await axe(`range-${theme}-${density}`);
        await page.keyboard.press("Escape");
        const trigger = page.getByRole("button", { name: /^Период:/ });
        await trigger.click();
        await page.getByRole("button", { name: t.month, exact: true }).click();
        await page
          .getByRole("button", { name: "Сентябрь 2026", exact: true })
          .focus();
        await page.keyboard.press("ArrowRight");
        await expect(
          page.getByRole("button", { name: "Октябрь 2026", exact: true }),
        ).toBeFocused();
        await page.keyboard.press("Enter");
        await expect(trigger).toBeFocused();
        await expect(trigger).toContainText("Октябрь 2026");
        const basis = page
          .getByRole("button", {
            name: `${t.basis}: ${t.accrual}`,
            exact: true,
          })
          .first();
        await basis.focus();
        await expect(page.getByRole("tooltip")).toContainText(t.accrual);
        await page.keyboard.press("Escape");
        const matched =
          (theme === "light" && density === "comfort") ||
          (theme === "dark" && density === "spacious");
        if (matched) {
          const width = theme === "light" ? 1440 : 1920;
          await page.setViewportSize({ width, height: 1000 });
          await settle(page);
          await page.screenshot({
            path: `${evidence}/live-sales-${theme}-${density}-${width}.png`,
            fullPage: true,
          });
          const prototype = await context.newPage();
          await prototype.setViewportSize({ width, height: 1000 });
          await prototype.goto(
            `/lab/screens/sales?theme=${theme}&density=${density}`,
          );
          await expect(
            prototype.locator('[data-screen="sales"] .chart svg'),
          ).toBeVisible();
          await settle(prototype);
          await prototype.screenshot({
            path: `${evidence}/prototype-sales-${theme}-${density}-${width}.png`,
            fullPage: true,
          });
          await prototype.goto(
            `/lab/screens/pnl?theme=${theme}&density=${density}&direction=a`,
          );
          await expect(
            prototype.getByRole("heading", { name: f.report, exact: true }),
          ).toBeVisible();
          await settle(prototype);
          await prototype.screenshot({
            path: `${evidence}/prototype-pnl-${theme}-${density}-${width}.png`,
            fullPage: false,
          });
          await prototype.close();
        }
        await page
          .getByRole("link", { name: s.sections.finance, exact: true })
          .click();
        await expect(
          page.locator('[data-total="2026-10:before_tax"]'),
        ).toBeVisible();
        await expect(page.locator("main")).not.toContainText(f.headline);
        await page.getByRole("button", { name: /^Месяц:/ }).click();
        await expect(
          page.locator('.period-months [aria-pressed="true"]'),
        ).toHaveCount(2);
        await axe(`multiple-${theme}-${density}`);
        await page.keyboard.press("Escape");
        if (matched) {
          const width = theme === "light" ? 1440 : 1920;
          await settle(page);
          await page.screenshot({
            path: `${evidence}/live-pnl-${theme}-${density}-${width}.png`,
            fullPage: false,
          });
        }
        for (const [id, label] of Object.entries(f.tabs)) {
          await page.getByRole("tab", { name: label, exact: true }).click();
          await expect(
            page.locator('.p6-tabs[role="tablist"] [aria-selected="true"]'),
          ).toHaveCount(1);
          await expect(
            page.getByRole("tab", { name: label, exact: true }),
          ).toHaveAttribute("aria-selected", "true");
          await settle(page);
          if (theme === "light" && density === "comfort" && id !== "pnl")
            await page.screenshot({
              path: `${evidence}/finance-${id}-1440.png`,
              fullPage: false,
            });
        }
        await page.setViewportSize({ width: 1440, height: 1000 });
      }
    }
    await page.setViewportSize({ width: 390, height: 1000 });
    for (const section of ["sales", "finance"] as const) {
      await page.goto(`/${section}`);
      await settle(page);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      await page.screenshot({
        path: `${evidence}/${section}-390.png`,
        fullPage: false,
      });
    }
  } finally {
    writeFileSync(
      `${evidence}/axe-pickers.json`,
      JSON.stringify(checks, null, 2),
    );
    await context.request.put(`${origin}/api/v3/me/prefs`, {
      headers: { Origin: origin },
      data: original,
    });
  }
});
