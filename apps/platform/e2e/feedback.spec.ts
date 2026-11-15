import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { defaults } from "../src/sections/feedback/model";
import { f } from "../src/sections/feedback/copy";
import { shell as s } from "../src/i18n/shell";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = "http://127.0.0.1:13116";
const evidence = new URL(
  "../../../docs/platform/reports/P11-evidence/",
  import.meta.url,
).pathname;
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
  // Avoid putting the password in Playwright action logs and reports.
  await page.locator('input[name="password"]').evaluate((el, value) => {
    (el as HTMLInputElement).value = value;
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
async function enter(page: Page) {
  await page.getByRole("link", { name: f.title, exact: true }).click();
  await expect(page.locator(".p11-feedback")).toBeVisible();
  await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
}
async function tab(page: Page, name: string) {
  await page.getByRole("tab", { name, exact: true }).click();
  await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "manager", "designer"])
  test(`${role}: live feed, insights, templates and permissions`, async ({
    page,
    context,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const preferenceEvents: unknown[] = [];
    page.on("response", async (response) => {
      if (
        response.url().endsWith("/v3/me") ||
        response.url().endsWith("/v3/me/prefs")
      ) {
        const body = await response.json().catch(() => ({}));
        preferenceEvents.push({
          method: response.request().method(),
          status: response.status(),
          feedback: body.prefs?.feedback ?? body.feedback,
          at: Date.now(),
        });
      }
    });
    await login(page, role);
    const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
    const original = me.prefs as Prefs;
    try {
      await prefs(context, { ...original, feedback: defaults });
      await page.reload();
      if (role === "designer") {
        await expect(
          page.getByRole("link", { name: f.title, exact: true }),
        ).toHaveCount(0);
        expect(
          (await context.request.get(`${origin}/api/v3/feedback`)).status(),
        ).toBe(403);
        await page.goto("/feedback");
        await expect(
          page.getByText(s.forbidden, { exact: true }),
        ).toBeVisible();
      } else {
        await enter(page);
        await expect(page.locator(".p11-row").first()).toBeVisible();
        await page
          .getByRole("button", { name: f.open, exact: true })
          .first()
          .click();
        await expect(page.getByRole("dialog")).toBeVisible();
        await expect(
          page.getByRole("textbox", { name: f.reply, exact: true }),
        ).toBeVisible();
        await page.keyboard.press("Escape");
        await tab(page, f.insights);
        await expect(page.locator(".p11-insights .kpi")).toHaveCount(3);
        await tab(page, f.templates);
        await expect(
          page.getByRole("button", { name: f.create, exact: true }),
        ).toBeVisible();
        await tab(page, f.feed);
        await page
          .getByRole("button", { name: f.unanswered, exact: true })
          .click();
        await expect
          .poll(
            async () =>
              (await (await context.request.get(`${origin}/api/v3/me`)).json())
                .prefs.feedback.unanswered,
          )
          .toBe(true);
        await page.reload();
        await expect(
          page.getByRole("button", { name: f.unanswered, exact: true }),
        ).toHaveAttribute("aria-pressed", "true");
        if (role === "manager") {
          await page.getByLabel(f.since, { exact: true }).fill("2026-10-01");
          await page.getByLabel(f.until, { exact: true }).fill("2026-11-15");
          await expect
            .poll(
              async () =>
                (
                  await (
                    await context.request.get(`${origin}/api/v3/me`)
                  ).json()
                ).prefs.feedback.until,
            )
            .toBe("2026-11-15");
          await page.reload();
          await expect(page.getByLabel(f.since, { exact: true })).toHaveValue(
            "2026-10-01",
          );
          await expect(page.getByLabel(f.until, { exact: true })).toHaveValue(
            "2026-11-15",
          );
        }
      }
      expect(errors).toEqual([]);
    } finally {
      const persisted = (
        await (await context.request.get(`${origin}/api/v3/me`)).json()
      ).prefs.feedback;
      writeFileSync(
        `${evidence}${role}-prefs.json`,
        JSON.stringify({ events: preferenceEvents, persisted }, null, 2),
      );
      await prefs(context, original);
    }
  });

test("live: templates CRUD, reply preview and each marketplace dry run", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const code = `p11_${Date.now()}`;
  let templateVersion = 0;
  try {
    await enter(page);
    await tab(page, f.templates);
    await page.getByRole("button", { name: f.create, exact: true }).click();
    await page.getByLabel(f.code, { exact: true }).fill(code);
    await page
      .getByLabel(f.templateTitle, { exact: true })
      .fill("Проверка P11");
    await page
      .getByLabel(f.templateText, { exact: true })
      .fill("Спасибо за ваш отзыв, мы проверим информацию.");
    await page.getByRole("button", { name: f.save, exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const saved = (
      await (
        await context.request.get(`${origin}/api/v3/feedback/templates`)
      ).json()
    ).items.find((v: { code: string }) => v.code === code);
    templateVersion = saved.version;
    const card = page
      .locator(".card")
      .filter({ has: page.getByText("Проверка P11", { exact: true }) });
    await card.getByRole("button", { name: f.edit, exact: true }).click();
    await page
      .getByLabel(f.templateTitle, { exact: true })
      .fill("Проверка P11 исправлена");
    await page.getByRole("button", { name: f.save, exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    templateVersion++;
    await tab(page, f.feed);
    const dryRuns: unknown[] = [];
    for (const provider of ["wb", "ozon", "ym"] as const) {
      const response = await context.request.get(
        `${origin}/api/v3/feedback?provider=${provider}&unanswered=true&limit=1`,
      );
      expect(response.status()).toBe(200);
      const item = (await response.json()).items[0];
      if (!item) {
        dryRuns.push({ provider, reason: "Нет обращений без ответа" });
        continue;
      }
      let action: { id: string; version: number };
      if (provider === "wb") {
        await prefs(context, {
          ...original,
          feedback: { ...defaults, provider, unanswered: true },
        });
        await page.goto("/feedback");
        await page
          .getByRole("button", { name: f.open, exact: true })
          .first()
          .click();
        await page
          .getByRole("textbox", { name: f.reply, exact: true })
          .fill(`P11: проверка сухого прогона ${provider}`);
        await page
          .getByRole("checkbox", { name: f.reviewed, exact: true })
          .click();
        const sending = page.waitForResponse((r) =>
          r.url().endsWith("/feedback/send"),
        );
        await page
          .getByRole("button", { name: f.prepare, exact: true })
          .click();
        const sent = await sending;
        expect(sent.status()).toBe(201);
        action = (await sent.json()).items[0];
        await expect(
          page.getByRole("dialog", { name: f.preview, exact: true }),
        ).toBeVisible();
        const confirming = page.waitForResponse((r) =>
          r.url().endsWith(`/actions/${action.id}/confirm`),
        );
        await page
          .getByRole("button", { name: f.confirm, exact: true })
          .click();
        expect((await confirming).status()).toBe(200);
        await expect(page.getByRole("dialog").getByRole("status")).toHaveText(
          f.statuses.confirmed,
        );
        await page.keyboard.press("Escape");
        await expect(page.getByRole("dialog")).toHaveCount(0);
      } else {
        const sent = await context.request.post(
          `${origin}/api/v3/feedback/send`,
          {
            headers: { Origin: origin },
            data: {
              items: [
                {
                  id: item.id,
                  version: item.version,
                  text: `P11: проверка сухого прогона ${provider}`,
                  confirmed: true,
                },
              ],
            },
          },
        );
        expect(sent.status()).toBe(201);
        action = (await sent.json()).items[0];
        const confirmed = await context.request.post(
          `${origin}/api/v3/actions/${action.id}/confirm`,
          { headers: { Origin: origin }, data: { version: action.version } },
        );
        expect(confirmed.status()).toBe(200);
      }
      const dry = spawnSync(
        "../../.venv/bin/python",
        ["e2e/p11-stand.py", "--dry-run", action.id, provider],
        {
          encoding: "utf8",
          env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
        },
      );
      expect(dry.status, dry.stderr).toBe(0);
      expect(
        (
          await (
            await context.request.get(`${origin}/api/v3/actions/${action.id}`)
          ).json()
        ).status,
      ).toBe("dry_run_ok");
      dryRuns.push({
        provider,
        action_id: action.id,
        status: "dry_run_ok",
        external_requests: 0,
      });
    }
    writeFileSync(`${evidence}dry-runs.json`, JSON.stringify(dryRuns, null, 2));
    await page
      .getByRole("button", { name: f.refreshActions, exact: true })
      .click();
    await expect(
      page.getByText(f.dryRun, { exact: true }).first(),
    ).toBeVisible();
  } finally {
    if (templateVersion)
      await context.request.delete(
        `${origin}/api/v3/feedback/templates/${code}`,
        { headers: { Origin: origin }, data: { version: templateVersion } },
      );
    await prefs(context, original);
  }
});

test("live: light/dark × three densities, widths, prototype pair and cached navigation", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const audits: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context, {
          ...original,
          theme,
          density,
          feedback: {
            provider: "all",
            kind: "all",
            rating: "all",
            product: "",
            unanswered: false,
            deadline: "all",
            since: null,
            until: null,
          },
        });
        await page.goto("/feedback");
        await expect(page.locator(".p11-row").first()).toBeVisible();
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        const audit = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        audits.push({
          theme,
          density,
          violations: audit.violations.map((v) => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.map((n) => n.target),
          })),
        });
        expect(audit.violations).toEqual([]);
        await page.screenshot({
          path: `${evidence}feed-${theme}-${density}-1440.png`,
        });
        for (const view of [f.insights, f.templates]) {
          await tab(page, view);
          const additional = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          audits.push({
            theme,
            density,
            screen: view,
            violations: additional.violations.map((v) => ({
              id: v.id,
              impact: v.impact,
              nodes: v.nodes.map((n) => n.target),
            })),
          });
          expect(additional.violations).toEqual([]);
          if (density === "comfort") {
            await page.locator("main").evaluate((el) => (el.scrollTop = 0));
            await page.screenshot({
              path: `${evidence}${view === f.insights ? "insights" : "templates"}-${theme}-${density}-1440.png`,
            });
          }
        }
        await tab(page, f.feed);
        await page
          .getByRole("button", { name: f.open, exact: true })
          .first()
          .click();
        const inspector = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        audits.push({
          theme,
          density,
          screen: "inspector",
          violations: inspector.violations.map((v) => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.map((n) => n.target),
          })),
        });
        expect(inspector.violations).toEqual([]);
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}inspector-${theme}-${density}-1440.png`,
          });
        await page.keyboard.press("Escape");
      }
    await prefs(context, { ...original, theme: "light", density: "comfort" });
    await page.goto("/feedback");
    await expect(page.locator(".p11-row").first()).toBeVisible();
    for (const width of [1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.screenshot({
        path: `${evidence}feed-light-comfort-${width}.png`,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await tab(page, f.insights);
    await expect(page.locator(".p11-insights .chart").first()).toBeVisible();
    await page.locator("main").evaluate((el) => (el.scrollTop = 0));
    await page.screenshot({
      path: `${evidence}live-insights-light-comfort-1440.png`,
    });
    await tab(page, f.feed);
    await page
      .getByRole("link", { name: s.sections.settings, exact: true })
      .click();
    const elapsed = await page.evaluate(async (title) => {
      const link = [...document.querySelectorAll<HTMLAnchorElement>("a")].find(
        (a) => a.getAttribute("aria-label") === title,
      )!;
      const start = performance.now();
      link.click();
      await new Promise<void>((resolve) => {
        const check = () =>
          document.querySelector(".p11-row")
            ? resolve()
            : requestAnimationFrame(check);
        check();
      });
      return performance.now() - start;
    }, f.title);
    writeFileSync(
      `${evidence}performance.json`,
      JSON.stringify({ cached_navigation_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
    const prototype = await context.newPage();
    await prototype.goto("/lab/screens/sales?theme=light&density=comfort");
    await expect(prototype.locator(".chart").first()).toBeVisible();
    await prototype.screenshot({
      path: `${evidence}prototype-sales-light-comfort-1440.png`,
    });
    await prototype.close();
  } finally {
    writeFileSync(`${evidence}axe.json`, JSON.stringify(audits, null, 2));
    await prefs(context, original);
  }
});

test("mocked AI: sequential queue, SSE progress, edit and batch confirmation", async ({
  page,
  context,
}) => {
  await page.addInitScript(() => {
    const Native = window.EventSource;
    window.EventSource = class extends Native {
      constructor(url: string | URL, options?: EventSourceInit) {
        super(url, options);
        window.addEventListener("p11-test-ai-job", () =>
          this.dispatchEvent(
            new MessageEvent("ai_job", {
              data: JSON.stringify({
                id: "p11-mock",
                status: "running",
                at: Date.now(),
              }),
            }),
          ),
        );
      }
    };
  });
  await login(page, "manager");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const fixtures = ["wb", "ozon"].map((provider, i) => ({
    id: `fact:p11-mock-${i}`,
    source_id: `p11-mock-${i}`,
    account_id: provider,
    provider,
    kind: "review",
    sku_id: null,
    external_sku: null,
    name: `Мок ИИ ${i + 1}`,
    photo_url: null,
    text: "Проверьте упаковку",
    rating: 2,
    answer: null,
    answered: false,
    status: "new",
    created_at: "2026-11-15T10:00:00Z",
    deadline: null,
    overdue: false,
    version: 1,
  }));
  let active = 0,
    maximum = 0,
    sent = 0,
    confirmed = 0;
  const calls: string[] = [];
  await context.route("**/api/v3/feedback?*", (r) =>
    r.fulfill({ json: { items: fixtures, next_cursor: null, reason: null } }),
  );
  await context.route("**/api/v3/feedback/*/draft", (r) => {
    if (r.request().method() === "GET")
      return r.fulfill({ json: { job: null } });
    const subject = decodeURIComponent(
      new URL(r.request().url()).pathname.split("/").at(-2)!,
    );
    active++;
    maximum = Math.max(maximum, active);
    calls.push(subject);
    return r.fulfill({
      status: 202,
      json: {
        id: subject,
        subject_id: subject,
        task_code: "review_reply",
        status: "queued",
        result: null,
        error: null,
        decision: null,
        rating: null,
        created_at: "2026-11-15T10:00:00Z",
        finished_at: null,
      },
    });
  });
  const polls: Record<string, number> = {};
  await context.route("**/api/v3/feedback/drafts/*", (r) => {
    const id = decodeURIComponent(
      new URL(r.request().url()).pathname.split("/").at(-1)!,
    );
    const count = (polls[id] = (polls[id] ?? 0) + 1);
    const done = count >= 2;
    if (count === 2) active--;
    return r.fulfill({
      json: {
        id,
        subject_id: id,
        task_code: "review_reply",
        status: done ? "done" : "running",
        result: done
          ? {
              text: "Спасибо! Мы проверим упаковку.",
              missing: ["Партия товара"],
            }
          : null,
        error: null,
        decision: null,
        rating: null,
        created_at: "2026-11-15T10:00:00Z",
        finished_at: done ? "2026-11-15T10:01:00Z" : null,
      },
    });
  });
  await context.route("**/api/v3/feedback/send", (r) => {
    const body = r.request().postDataJSON();
    sent = body.items.length;
    return r.fulfill({
      status: 201,
      json: {
        batch_id: "p11-mock-batch",
        items: body.items.map((v: { id: string; text: string }) => ({
          id: v.id,
          provider: "wb",
          subject: v.id,
          version: 1,
          status: "draft",
          payload: { text: v.text, before: { text: "" } },
        })),
      },
    });
  });
  await context.route(
    "**/api/v3/actions/batches/p11-mock-batch/confirm",
    (r) => {
      confirmed = Object.keys(r.request().postDataJSON().versions).length;
      return r.fulfill({ json: { items: [], batch_id: "p11-mock-batch" } });
    },
  );
  try {
    await prefs(context, {
      ...original,
      feedback: { ...original.feedback!, unanswered: false },
    });
    await page.goto("/feedback");
    await expect(page.locator(".p11-row")).toHaveCount(2);
    await page
      .getByRole("checkbox", { name: f.selectAll, exact: true })
      .click();
    await page.getByRole("button", { name: f.aiBatch, exact: true }).click();
    await expect
      .poll(() => polls["fact:p11-mock-0"] ?? 0)
      .toBeGreaterThanOrEqual(1);
    const eventRefresh = page.waitForResponse((r) =>
      r.url().includes("/feedback/drafts/"),
    );
    await page.evaluate(() =>
      window.dispatchEvent(new Event("p11-test-ai-job")),
    );
    await eventRefresh;
    await expect(page.getByText(f.statuses.done, { exact: true })).toHaveCount(
      2,
      { timeout: 30_000 },
    );
    expect(maximum).toBe(1);
    expect(calls).toHaveLength(2);
    for (const name of ["Мок ИИ 1", "Мок ИИ 2"]) {
      await page.locator(".p11-product").filter({ hasText: name }).click();
      await expect(
        page.getByRole("textbox", { name: f.reply, exact: true }),
      ).toHaveValue("Спасибо! Мы проверим упаковку.");
      await page
        .getByRole("textbox", { name: f.reply, exact: true })
        .fill(`Ответ проверен: ${name}`);
      await page
        .getByRole("checkbox", { name: f.reviewed, exact: true })
        .click();
      await page.keyboard.press("Escape");
    }
    await page
      .getByRole("button", { name: f.prepareBatch, exact: true })
      .click();
    await expect(
      page.getByRole("dialog", { name: f.previewBatch }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: f.confirmBatch, exact: true })
      .click();
    await expect(
      page.getByRole("status").filter({ hasText: f.statuses.confirmed }).last(),
    ).toBeVisible();
    expect(sent).toBe(2);
    expect(confirmed).toBe(2);
    writeFileSync(
      `${evidence}ai-mock.json`,
      JSON.stringify(
        {
          mode: "mocked jobs; no Codex runner invoked",
          maximum_concurrent_jobs: maximum,
          started: calls.length,
          prepared: sent,
          confirmed,
        },
        null,
        2,
      ),
    );
  } finally {
    await prefs(context, original);
  }
});
