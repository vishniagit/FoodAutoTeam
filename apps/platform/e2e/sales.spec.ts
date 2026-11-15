import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { shell as s } from "../src/i18n/shell";
import { sales as t } from "../src/sections/sales/copy";
import { periodCopy as period } from "../src/ui/period-copy";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = process.env.PLATFORM_BROWSER_ORIGIN ?? "http://127.0.0.1:13112";
const evidence =
  process.env.PLATFORM_EVIDENCE_DIR ??
  new URL("../../../docs/platform/reports/P5-evidence/", import.meta.url)
    .pathname;
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [l.slice(0, i), l.slice(i + 1)];
    }),
);
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  await page.locator('input[name="password"]').evaluate((el, password) => {
    (el as HTMLInputElement).value = password;
  }, accounts[`STAND_${role.toUpperCase()}_PASSWORD`]);
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/auth/local/login") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: s.login, exact: true }).click();
  const status = (await response).status();
  await page
    .locator('input[name="password"]')
    .evaluate((el) => {
      (el as HTMLInputElement).value = "";
    })
    .catch(() => {});
  expect(status).toBe(200);
  await expect(
    page.getByRole("navigation", { name: s.navigation }),
  ).toBeVisible();
}
async function prefs(context: BrowserContext, value: Prefs) {
  expect(
    (
      await context.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: value,
      })
    ).status(),
  ).toBe(200);
}
async function sales(page: Page) {
  await page.getByRole("link", { name: s.sections.sales, exact: true }).click();
  await expect(page.locator(".p5-overview .kpi").first()).toBeVisible();
  await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
}
async function tab(page: Page, label: string) {
  await page.getByRole("tab", { name: label, exact: true }).click();
  await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1", "127.0.0.2"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "manager", "designer"])
  test(`${role}: live sales permission and all seven tabs`, async ({
    page,
    context,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await login(page, role);
    const original = (
      await (await context.request.get(`${origin}/api/v3/me`)).json()
    ).prefs as Prefs;
    try {
      if (role === "designer") {
        await expect(
          page.getByRole("link", { name: s.sections.sales, exact: true }),
        ).toHaveCount(0);
        expect(
          (
            await context.request.get(`${origin}/api/v3/sales/overview`)
          ).status(),
        ).toBe(403);
        await page.goto("/sales");
        await expect(
          page.getByText(s.forbidden, { exact: true }),
        ).toBeVisible();
        return;
      }
      await prefs(context, {
        ...original,
        sales: {
          period: "2026-10",
          provider: "all",
          compare: "previous_period",
        },
      });
      await page.reload();
      await sales(page);
      await expect(page.locator(".p5-overview > .kpi-grid > .kpi")).toHaveCount(
        7,
      );
      await page.screenshot({
        path: `${evidence}/${role}-overview-1440.png`,
        fullPage: true,
      });
      if (role === "head") {
        await page
          .locator(".p5-overview .chart-controls")
          .first()
          .getByRole("button", { name: /Таблица/ })
          .click();
        await expect(
          page.locator(".p5-overview .chart-table").first(),
        ).toBeVisible();
      } else
        await expect(
          page.getByRole("button", { name: t.financeDenied }).first(),
        ).toBeVisible();
      for (const item of t.tabs.slice(1)) {
        await tab(page, item.label);
        if (role === "head")
          await page.screenshot({
            path: `${evidence}/${item.value}-1440.png`,
            fullPage: true,
          });
      }
      await tab(page, t.tabs[2].label);
      if (role === "head") {
        await page.locator(".p5-link").first().click();
        await expect(page).toHaveURL(/\/products\/.+/);
      }
      expect(errors).toEqual([]);
    } finally {
      await prefs(context, original);
    }
  });
test("saved month, custom dates, provider, comparison and October reconciliation", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  try {
    await prefs(context, {
      ...original,
      sales: { period: "30d", provider: "all", compare: "previous_period" },
    });
    await page.reload();
    await sales(page);
    await page.getByRole("button", { name: /^Период:/ }).click();
    await page
      .getByRole("button", { name: "Октябрь 2026", exact: true })
      .click();
    await expect
      .poll(
        async () =>
          (await (await context.request.get(`${origin}/api/v3/me`)).json())
            .prefs.sales.period,
      )
      .toBe("2026-10");
    const overview = await (
      await context.request.get(
        `${origin}/api/v3/sales/overview?period=2026-10`,
      )
    ).json();
    const report = await (
      await context.request.post(`${origin}/api/v3/reports/query`, {
        headers: { Origin: origin },
        data: {
          metrics: ["revenue", "units"],
          dimensions: ["provider"],
          period: { since: "2026-10-01", until: "2026-10-31" },
        },
      })
    ).json();
    const expected: Record<string, string> = {
      wb: "4585541.29",
      ozon: "4562870.71",
      ym: "357443.01",
    };
    for (const p of overview.providers) {
      expect(Number(p.current.revenue.value)).toBe(
        Number(expected[p.provider]),
      );
      const r = report.rows.find(
        (r: { dimensions: { provider: string } }) =>
          r.dimensions.provider === p.provider,
      );
      expect(Number(r.metrics.revenue.value)).toBe(
        Number(p.current.revenue.value),
      );
      expect(Number(r.metrics.units.value)).toBe(Number(p.current.units.value));
    }
    writeFileSync(
      `${evidence}/http-reconciliation.json`,
      JSON.stringify({ overview, report }, null, 2),
    );
    await page.getByRole("combobox", { name: t.provider, exact: true }).click();
    await page.getByRole("option", { name: "Ozon", exact: true }).click();
    await page.getByRole("combobox", { name: t.compare, exact: true }).click();
    await page
      .getByRole("option", { name: "Прошлый год", exact: true })
      .click();
    await expect
      .poll(
        async () =>
          (await (await context.request.get(`${origin}/api/v3/me`)).json())
            .prefs.sales.compare,
      )
      .toBe("previous_year");
    await page.reload();
    await expect(
      page.getByRole("combobox", { name: t.provider, exact: true }),
    ).toContainText("Ozon");
    await page.getByRole("button", { name: /^Период:/ }).click();
    await page.getByRole("button", { name: period.range, exact: true }).click();
    await page.getByLabel(period.since, { exact: true }).fill("01.10.2026");
    await page.getByLabel(period.until, { exact: true }).fill("07.10.2026");
    await expect
      .poll(
        async () =>
          (await (await context.request.get(`${origin}/api/v3/me`)).json())
            .prefs.sales.period,
      )
      .toBe("2026-10-01:2026-10-07");
    await page.getByLabel(period.since, { exact: true }).fill("01.11.2026");
    await expect(page.getByRole("alert")).toHaveText(period.invalidRange);
    await page.keyboard.press("Escape");
  } finally {
    await prefs(context, original);
  }
});
test("price draft → preview → confirmation → actual dry_run_ok; unknown promo stays blocked", async ({
  page,
  context,
}) => {
  page.setDefaultTimeout(15_000);
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const created: { id: string; version: number; status: string }[] = [];
  page.on("response", async (r) => {
    if (
      r.request().method() === "POST" &&
      r.url().endsWith("/api/v3/actions") &&
      r.status() === 201
    )
      created.push(...(await r.json()).items);
  });
  try {
    await prefs(context, {
      ...original,
      sales: { period: "2026-10", provider: "wb", compare: "previous_period" },
    });
    await page.reload();
    await sales(page);
    await tab(page, t.tabs[5].label);
    const wbRow = page
      .locator(".p5-sales table tbody tr")
      .filter({ has: page.getByRole("cell", { name: "WB", exact: true }) })
      .first();
    await wbRow
      .getByRole("button", { name: t.priceChange, exact: true })
      .click();
    await page.getByLabel(t.wbPrice, { exact: true }).fill("1500");
    const response = page.waitForResponse(
      (r) =>
        r.url().endsWith("/api/v3/actions") && r.request().method() === "POST",
    );
    await page.getByRole("button", { name: t.draft, exact: true }).click();
    const action = (await (await response).json()).items[0];
    expect(action.preview.validation_errors).toEqual([]);
    // Clearly label the acceptance action; business values remain local on the stand.
    const labelled = await context.request.post(`${origin}/api/v3/actions`, {
      headers: { Origin: origin },
      data: {
        provider: action.provider,
        kind: action.kind,
        subject: "P5: тест сухого прогона",
        payload: action.payload,
      },
    });
    expect(labelled.status()).toBe(201);
    const sample = (await labelled.json()).items[0];
    created.push(sample);
    const confirmed = await context.request.post(
      `${origin}/api/v3/actions/${sample.id}/confirm`,
      { headers: { Origin: origin }, data: { version: sample.version } },
    );
    expect(confirmed.status()).toBe(200);
    const run = spawnSync(
      new URL("../../../.venv/bin/python", import.meta.url).pathname,
      ["apps/platform/e2e/p5-stand.py", "--dry-run", sample.id],
      {
        cwd: new URL("../../../", import.meta.url).pathname,
        encoding: "utf8",
        env: {
          ...process.env,
          PYTHONDONTWRITEBYTECODE: "1",
          TMPDIR: process.env.TMPDIR ?? "/tmp/codex-P5-work",
        },
      },
    );
    expect(run.status, run.stderr).toBe(0);
    await expect(page.locator(`[data-action-id="${sample.id}"]`)).toContainText(
      t.statuses.dry_run_ok,
    );
    await page.screenshot({
      path: `${evidence}/price-dry-run-1440.png`,
      fullPage: true,
    });
    await wbRow.getByRole("button", { name: t.promoJoin, exact: true }).click();
    await page.getByLabel(t.promoId, { exact: true }).fill("50");
    await page.getByLabel(t.actionPrice, { exact: true }).fill("1300");
    await page.getByRole("button", { name: t.draft, exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const promo = created.at(-1)!;
    await expect(
      page
        .locator(`[data-action-id="${promo.id}"]`)
        .getByRole("button", { name: t.confirm, exact: true }),
    ).toBeDisabled();
    writeFileSync(
      `${evidence}/dry-run.json`,
      JSON.stringify(
        {
          id: sample.id,
          status: "dry_run_ok",
          external_requests: 0,
          price_preview: action.preview,
          promo_confirmation_blocked: true,
        },
        null,
        2,
      ),
    );
  } finally {
    for (const item of created) {
      const current = await (
        await context.request.get(`${origin}/api/v3/actions/${item.id}`)
      ).json();
      if (["draft", "confirmed"].includes(current.status))
        expect(
          (
            await context.request.post(
              `${origin}/api/v3/actions/${item.id}/cancel`,
              {
                headers: { Origin: origin },
                data: { version: current.version },
              },
            )
          ).status(),
        ).toBe(200);
    }
    await prefs(context, original);
  }
});
test("axe light/dark × three densities, P1 pairs, responsive and cached transition", async ({
  page,
  context,
}) => {
  test.setTimeout(600_000);
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const results: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context, {
          ...original,
          theme,
          density,
          sales: {
            period: "2026-10",
            provider: "all",
            compare: "previous_period",
          },
        });
        await page.reload();
        await sales(page);
        for (const item of t.tabs) {
          await tab(page, item.label);
          const axe = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          results.push({
            theme,
            density,
            tab: item.value,
            violations: axe.violations,
          });
          expect(axe.violations).toEqual([]);
        }
        if (
          (theme === "light" && density === "comfort") ||
          (theme === "dark" && density === "spacious")
        )
          for (const width of [theme === "light" ? 1440 : 1920]) {
            await page.setViewportSize({ width, height: 1000 });
            await tab(page, t.tabs[0].label);
            await page.screenshot({
              path: `${evidence}/live-${theme}-${density}-${width}.png`,
              fullPage: true,
            });
            const prototype = await context.newPage();
            await prototype.goto(
              `/lab/screens/sales?theme=${theme}&density=${density}`,
            );
            await expect(
              prototype.locator('[data-screen="sales"] .chart'),
            ).toBeVisible();
            await prototype.setViewportSize({ width, height: 1000 });
            await prototype.screenshot({
              path: `${evidence}/prototype-${theme}-${density}-${width}.png`,
              fullPage: true,
            });
            await prototype.close();
          }
        await page.setViewportSize({ width: 1440, height: 1000 });
      }
    await page.setViewportSize({ width: 390, height: 1000 });
    for (const item of t.tabs) {
      await tab(page, item.label);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    }
    await tab(page, t.tabs[0].label);
    await page.screenshot({
      path: `${evidence}/overview-390.png`,
      fullPage: true,
    });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page
      .getByRole("link", { name: s.sections.settings, exact: true })
      .click();
    const elapsed = await page.evaluate(async () => {
      const start = performance.now();
      return new Promise<number>((resolve) => {
        const observer = new MutationObserver(() => {
          if (document.querySelector(".p5-overview .kpi")) {
            observer.disconnect();
            resolve(performance.now() - start);
          }
        });
        observer.observe(document.getElementById("content")!, {
          childList: true,
          subtree: true,
        });
        (
          document.querySelector('a[href="/sales"]') as HTMLAnchorElement
        ).click();
      });
    });
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_transition_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(results, null, 2));
    await prefs(context, original);
  }
});
