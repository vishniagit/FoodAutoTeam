import { chromium, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import fs from "node:fs";
const accounts = Object.fromEntries(
  fs
    .readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [
        l.slice(0, i),
        l
          .slice(i + 1)
          .trim()
          .replace(/^['"]|['"]$/g, ""),
      ];
    }),
);
const sweep = fs.readFileSync(
  process.cwd() + "/tools/ui-check/sweep.cjs",
  "utf8",
);
const begin = sweep.indexOf("function detect() {");
const detector = sweep.slice(begin, sweep.indexOf("\n}", begin) + 2);
const capture = process.env.CAPTURE === "before" ? "before" : "after";
const origin = "http://127.0.0.1:13172";
const evidence = process.cwd() + "/docs/platform/reports/E4-evidence/";
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CH,
    args: [
      "--no-sandbox",
      "--disable-gpu",
      "--disable-dev-shm-usage",
      "--renderer-process-limit=2",
    ],
  });
  const results = [];
  try {
    for (const role of capture === "before"
      ? ["head"]
      : ["head", "manager", "designer"]) {
      const context = await browser.newContext({
        viewport: { width: 1440, height: 1000 },
        locale: "ru-RU",
        timezoneId: "Europe/Moscow",
        serviceWorkers: "block",
      });
      await context.route("**/*", (r) => {
        const u = new URL(r.request().url());
        return !["127.0.0.1", "localhost"].includes(u.hostname) &&
          !["data:", "blob:"].includes(u.protocol)
          ? r.abort()
          : r.continue();
      });
      const login = await context.request.post(
        origin + "/api/auth/local/login",
        {
          data: {
            login: "stand-" + role,
            password: accounts["STAND_" + role.toUpperCase() + "_PASSWORD"],
          },
        },
      );
      expect(login.status()).toBe(200);
      const me = await (
        await context.request.get(origin + "/api/v3/me")
      ).json();
      expect(me.roles).toContain(
        role === "manager" ? "marketplace_manager" : role,
      );
      const page = await context.newPage();
      page.on("dialog", (d) => d.accept());
      for (const theme of capture === "before"
        ? ["light"]
        : role === "head"
          ? ["light", "dark"]
          : ["light"]) {
        await context.request.put(origin + "/api/v3/me/prefs", {
          data: {
            ...me.prefs,
            theme,
            density: "comfort",
            reduced_motion: true,
            open_tabs: [],
            help_progress: {
              "shell-v1": "skipped",
              "editor-v1": "skipped",
              "factory-v1": "skipped",
            },
          },
        });
        for (const route of ["editor", "factory"]) {
          for (const width of capture === "before" || role !== "head"
            ? [1440]
            : [1440, 1920, 390]) {
            await page.setViewportSize({ width, height: 1000 });
            await page.goto(
              origin + "/" + route + (route === "factory" ? "?tab=queue" : ""),
            );
            await expect(page.locator("main#content")).toBeVisible();
            await expect(page.locator("main .skeleton")).toHaveCount(0);
            await page.waitForTimeout(400);
            expect(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth + 1,
              ),
            ).toBe(true);
            if (role === "head")
              await page.screenshot({
                path:
                  evidence +
                  capture +
                  "-" +
                  route +
                  "-" +
                  width +
                  "-" +
                  theme +
                  ".png",
                fullPage: width !== 390,
              });
            if (capture !== "before") {
              const defects = await page.evaluate("(" + detector + ")()");
              results.push({
                role,
                route,
                width,
                theme,
                visual_defects: defects,
              });
              expect(defects).toEqual([]);
              const axe = await new AxeBuilder({ page })
                .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
                .analyze();
              results.push({
                role,
                route,
                width,
                theme,
                violations: axe.violations,
              });
              expect(
                axe.violations.map((v) => ({
                  id: v.id,
                  nodes: v.nodes.map((n) => n.target),
                })),
              ).toEqual([]);
            }
          }
        }
      }
      if (capture !== "before") {
        await page.goto(origin + "/editor");
        await expect(
          page.locator(".editor-start-grid button").first(),
        ).toBeVisible();
        await page.locator(".editor-start-grid button").first().click();
        await expect(
          page.locator(".p23-route:not([hidden]) .p10b-canvas canvas").first(),
        ).toBeVisible();
        if (role === "manager")
          await expect(
            page.getByRole("button", {
              name: "Сохранить как новую версию",
              exact: true,
            }),
          ).toHaveCount(0);
        await page.goto(origin + "/factory?tab=queue&has_issues=true");
        await expect(
          page.getByRole("checkbox", { name: "Только с проблемами" }),
        ).toBeChecked();
        results.push({ role, continue_project: true, queue_filter: true });
      }
      await context.close();
    }
    if (capture !== "before")
      fs.writeFileSync(
        evidence + "live-browser.json",
        JSON.stringify(results, null, 2),
      );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
