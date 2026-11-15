import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { writeFile, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { copy3 } from "../src/i18n/iteration3";
import accents from "../src/ui/accents.tokens.json" with { type: "json" };
// The repository's dataviz validator is JavaScript and has no TypeScript declarations.
// @ts-expect-error external JS validation utility
import { contrast } from "../../../docs/platform/design-skills/dataviz/scripts/validate_palette.js";
import { browserOrigin } from "./environment";
const output = resolve("../../docs/platform/reports/P1-images");
const tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
async function local(page: Page) {
  await page.route("**/*", (r) => {
    const u = new URL(r.request().url());
    if (u.origin !== browserOrigin || u.pathname.startsWith("/api/"))
      throw Error("External/API request");
    return r.continue();
  });
}
async function open(page: Page, screen: string, prefs: Record<string, string>) {
  await local(page);
  await page.addInitScript(
    (p) => {
      if (!localStorage.getItem("slimteam:lab:preferences"))
        localStorage.setItem("slimteam:lab:preferences", JSON.stringify(p));
    },
    {
      theme: "light",
      direction: "a",
      density: "comfort",
      accent: "green",
      role: "head",
      ...prefs,
    },
  );
  await page.goto(screen === "lab" ? "/lab" : `/lab/screens/${screen}`);
  await page
    .locator(screen === "lab" ? ".font-proof" : `[data-screen=${screen}]`)
    .waitFor();
  await page.evaluate(() => document.fonts.ready);
}
async function palette(page: Page): Promise<Record<string, string>> {
  return page.evaluate(() => {
    const css = getComputedStyle(document.documentElement),
      ctx = document.createElement("canvas").getContext("2d")!;
    const rgb = (v: string) => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = v;
      ctx.fillRect(0, 0, 1, 1);
      return (
        "#" +
        [...ctx.getImageData(0, 0, 1, 1).data]
          .slice(0, 3)
          .map((v) => v.toString(16).padStart(2, "0"))
          .join("")
      );
    };
    const colors = Object.fromEntries(
      [
        "accent",
        "accent-9",
        "accent-hover",
        "on-accent",
        "bg",
        "surface",
        "focus",
        "accent-selection",
        "success",
        "warning",
        "serious",
        "danger",
        "wb",
        "ozon",
        "ym",
      ].map((k) => [k, rgb(css.getPropertyValue(`--${k}`).trim())]),
    );
    const button = document.querySelector<HTMLElement>(
      ".button.primary:not([disabled])",
    )!;
    const style = getComputedStyle(button);
    return {
      ...colors,
      buttonText: rgb(style.color),
      buttonBackground: rgb(style.backgroundColor),
    };
  });
}
for (const direction of ["a", "b"])
  for (const theme of ["light", "dark"] as const)
    for (const [accent, label] of Object.entries(copy3.accents))
      test(`accent AA and axe ${direction} ${theme} ${accent}`, async ({
        page,
      }) => {
        await open(page, "lab", { direction, theme });
        const before = await palette(page);
        await page.evaluate(() => Reflect.set(window, "p1NoReload", true));
        await page
          .locator(".lab-personalization")
          .getByRole("button", { name: label, exact: true })
          .click();
        await expect(page.locator("html")).toHaveAttribute(
          "data-accent",
          accent,
        );
        await page.waitForTimeout(240);
        const after = await palette(page);
        expect(
          contrast(after.buttonText, after.buttonBackground),
        ).toBeGreaterThanOrEqual(4.5);
        for (const key of [
          "success",
          "warning",
          "serious",
          "danger",
          "wb",
          "ozon",
          "ym",
        ])
          expect(after[key]).toBe(before[key]);
        expect(
          contrast(after["on-accent"], after["accent-9"]),
        ).toBeGreaterThanOrEqual(4.5);
        expect(
          contrast(after["on-accent"], after["accent-hover"]),
        ).toBeGreaterThanOrEqual(4.5);
        for (const surface of ["bg", "surface"]) {
          expect(contrast(after.accent, after[surface])).toBeGreaterThanOrEqual(
            4.5,
          );
          expect(contrast(after.focus, after[surface])).toBeGreaterThanOrEqual(
            3,
          );
        }
        const entry = accents[theme][accent as keyof typeof accents.light];
        expect(after["accent-selection"]).toBe(entry.selection);
        expect(
          await page.evaluate(() => Reflect.get(window, "p1NoReload")),
        ).toBe(true);
        expect(
          await page.evaluate(
            () =>
              JSON.parse(localStorage.getItem("slimteam:lab:preferences")!)
                .accent,
          ),
        ).toBe(accent);
        // Include the deferred chart, table and canvas examples in every audit.
        for (const name of ["DataTable", "Grid", "Chart", "Kanban"])
          await page
            .locator(".component-grid > .card")
            .filter({
              has: page.getByRole("heading", { name: new RegExp(name + "$") }),
            })
            .scrollIntoViewIfNeeded();
        await page.locator(".chart svg").first().waitFor();
        const result = await new AxeBuilder({ page }).withTags(tags).analyze();
        expect(
          result.violations.map((v) => ({
            id: v.id,
            targets: v.nodes.map((n) => n.target),
          })),
        ).toEqual([]);
      });
for (const density of ["compact", "comfort", "spacious"])
  test(`density visible rows ${density}`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await open(page, "products", { density });
    await page.waitForTimeout(240);
    const metrics = await page.evaluate(() => {
      const rows = [
        ...document.querySelectorAll(".products-page > .table-scroll tbody tr"),
      ].map((el) => el.getBoundingClientRect());
      const visible = rows.filter(
        (r) => r.top >= 0 && r.bottom <= innerHeight,
      ).length;
      const table = document.querySelector(".products-page > .table-scroll")!;
      const box = table.getBoundingClientRect();
      const status = document
        .querySelector(".products-page > .table-scroll th:last-child")!
        .getBoundingClientRect();
      const small = [
        ...document.querySelectorAll(
          ".products-page > .table-scroll td,.products-page > .table-scroll td small,.products-page .badge",
        ),
      ].filter((el) => getComputedStyle(el).display !== "none");
      return {
        visible,
        rowHeight: rows[0].height,
        statusFits: status.right <= box.right + 1,
        minText: Math.min(
          ...small.map((el) => parseFloat(getComputedStyle(el).fontSize)),
        ),
        width: table.scrollWidth,
        client: table.clientWidth,
      };
    });
    expect(metrics.rowHeight).toBeCloseTo(
      { compact: 28, comfort: 40, spacious: 56 }[density]!,
      0,
    );
    expect(metrics.visible).toBeGreaterThanOrEqual(
      { compact: 26, comfort: 14, spacious: 8 }[density]!,
    );
    if (density !== "compact")
      expect(metrics.visible).toBeLessThanOrEqual(
        density === "comfort" ? 18 : 11,
      );
    expect(metrics.statusFits).toBe(true);
    expect(metrics.width).toBeLessThanOrEqual(metrics.client + 1);
    expect(metrics.minText).toBeGreaterThanOrEqual(12.5);
    expect(
      (await new AxeBuilder({ page }).withTags(tags).analyze()).violations,
    ).toEqual([]);
    await mkdir(output, { recursive: true });
    await writeFile(
      resolve(`../../artifacts/platform/P1-iteration3-density-${density}.json`),
      JSON.stringify(metrics, null, 2) + "\n",
    );
  });
test("profile preferences persist, patterns live only in accessibility, and reduced motion skips changes", async ({
  page,
}) => {
  await open(page, "lab", {});
  await page.getByRole("button", { name: new RegExp(copy3.profile) }).click();
  const profile = page.getByRole("dialog", { name: copy3.profile });
  await profile
    .getByRole("button", { name: copy3.accents.orange, exact: true })
    .click();
  await profile
    .getByRole("button", { name: copy3.densities.spacious, exact: true })
    .click();
  await profile.getByRole("switch", { name: copy3.patterns }).click();
  expect(
    (await new AxeBuilder({ page }).withTags(tags).analyze()).violations,
  ).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: new RegExp(copy3.profile) }),
  ).toBeFocused();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-accent", "orange");
  await expect(page.locator("html")).toHaveAttribute(
    "data-density",
    "spacious",
  );
  await expect(page.locator("html")).toHaveAttribute("data-patterns", "true");
  await expect(page.locator(".chart-controls [role=switch]")).toHaveCount(0);
  await page.getByRole("link", { name: "Продажи", exact: true }).click();
  await page.locator(".chart svg").first().waitFor();
  await expect(
    page.locator(".chart svg path[stroke-dasharray]"),
  ).not.toHaveCount(0);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page
    .getByRole("button", { name: copy3.densities.compact, exact: true })
    .click();
  expect(
    await page
      .locator("main")
      .evaluate((el) => getComputedStyle(el).transitionDuration),
  ).toMatch(/^0/);
});
test("P&L drafts and blockers, absolute movers, collapsed no-sales products", async ({
  page,
}) => {
  await open(page, "pnl", {});
  await expect(page.locator(".pnl-totals")).toContainText("9 505 855,01");
  await expect(page.locator(".pnl-totals")).toContainText("6 714 457,06");
  await expect(page.locator(".pnl-totals")).toContainText("1 143 283,67");
  await expect(page.locator(".pnl-totals")).toContainText(
    "заполнено 10 из 13 строк",
  );
  await expect(page.locator(".pnl-totals")).not.toContainText("Нет данных");
  await expect(page.locator(".chart svg").first()).toContainText("млн ₽");
  const missing = page
    .getByRole("table")
    .locator("tbody tr")
    .filter({ hasText: "Прочие доходы" });
  await expect(missing).toContainText("Нужны документы");
  await expect(missing).not.toContainText("Нет данных");
  await page.getByRole("link", { name: "Товары", exact: true }).click();
  await expect(page.locator(".no-sales-group")).not.toHaveAttribute("open");
  await expect(page.locator(".no-sales-group summary")).toContainText(
    copy3.noSales,
  );
  await expect(page.locator(".products-page")).not.toContainText(
    "Общие расходы",
  );
  await page.locator(".no-sales-group summary").click();
  await expect(page.locator(".no-sales-group")).toHaveAttribute("open", "");
  await page.getByRole("link", { name: "Мой день", exact: true }).click();
  await expect(page.locator(".movers")).not.toContainText("%");
  await expect(page.locator(".movers")).toContainText("₽");
  const magnitudes = (
    await page.locator(".mover-change .delta").allTextContents()
  ).map((text) =>
    Math.abs(Number(text.replace(/[^\d,-]/g, "").replace(",", "."))),
  );
  expect(magnitudes).toHaveLength(5);
  for (let i = 1; i < magnitudes.length; i++)
    expect(magnitudes[i]).toBeLessThanOrEqual(magnitudes[i - 1]);
  await expect(page.locator(".kpi-task-link")).toContainText("из 40 задач");
  await expect(page.locator(".chart-source-note")).toHaveCount(0);
  const axisResults = [];
  for (const density of ["compact", "comfort", "spacious"] as const) {
    await page
      .getByRole("button", { name: copy3.densities[density], exact: true })
      .click();
    await page.waitForTimeout(240);
    await page.locator(".mini-waterfall").scrollIntoViewIfNeeded();
    await page.locator(".mini-waterfall .chart svg").waitFor();
    const result = await page
      .locator(".mini-waterfall .chart")
      .evaluate((el) => {
        const bottom = el.getBoundingClientRect().bottom;
        const labels = [...el.querySelectorAll("svg text")]
          .map((text) => ({
            text: text.textContent,
            box: text.getBoundingClientRect(),
          }))
          .filter((x) => x.box.top >= bottom - 44 && x.box.width > 0);
        const collisions = [];
        for (let i = 0; i < labels.length; i++)
          for (let j = i + 1; j < labels.length; j++) {
            const a = labels[i].box,
              b = labels[j].box;
            if (
              a.left < b.right + 2 &&
              a.right + 2 > b.left &&
              a.top < b.bottom &&
              a.bottom > b.top
            )
              collisions.push([labels[i].text, labels[j].text]);
          }
        return { labels: labels.map((x) => x.text), collisions };
      });
    expect(result.labels.length).toBeGreaterThanOrEqual(5);
    expect(result.collisions).toEqual([]);
    axisResults.push({ density, ...result });
  }
  await writeFile(
    resolve("../../docs/platform/reports/P1-iteration3-axis.json"),
    JSON.stringify(axisResults, null, 2) + "\n",
  );
});
