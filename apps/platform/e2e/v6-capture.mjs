import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { chromium } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
const origin = "http://127.0.0.1:13170";
const phase = process.env.V6_SHOT_PHASE === "before" ? "before" : "after";
const output = fileURLToPath(
  new URL("../../../docs/platform/reports/V6-shots/", import.meta.url),
);
mkdirSync(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CH,
  args: ["--no-sandbox"],
});
try {
  for (const width of [1440, 390])
    for (const theme of ["light", "dark"]) {
      const context = await browser.newContext({
        viewport: { width, height: 960 },
        serviceWorkers: "block",
        reducedMotion: "reduce",
      });
      await context.route("**/api/v3/me", async (route) => {
        if (route.request().method() !== "GET") return route.fallback();
        const response = await route.fetch();
        const me = await response.json();
        me.prefs = {
          ...me.prefs,
          theme,
          accent: phase === "before" ? "green" : "graphite",
          collapsed: false,
          nav_pins: [],
          nav_groups: [],
          panel_width: 440,
          open_tabs: [],
          tasks: {
            ...me.prefs.tasks,
            view: "list",
            scope: "team",
            status: "active",
            assignee_id: "",
            source: "",
            overdue: false,
          },
          help_progress: { "shell-v1": "skipped", "tasks-v1": "skipped" },
        };
        await route.fulfill({ response, json: me });
      });
      await context.route("**/*", (route) =>
        new URL(route.request().url()).origin === origin
          ? route.fallback()
          : route.abort(),
      );
      const login = await context.request.post(
        origin + "/api/auth/local/login",
        {
          headers: { Origin: origin },
          data: { login: "t1-admin", password: fixturePassword() },
        },
      );
      if (!login.ok()) throw Error("Synthetic fixture login failed");
      const page = await context.newPage();
      await page.goto(origin + "/tasks?view=all");
      await page
        .getByRole("button", { name: "Проверить карточку товара", exact: true })
        .waitFor();
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({
        path: `${output}${phase}-${width}-${theme}.png`,
      });
      if (phase === "after") {
        await page
          .getByRole("button", {
            name: "Проверить карточку товара",
            exact: true,
          })
          .click();
        await page.locator(".task-inspector").waitFor();
        await page.screenshot({ path: `${output}panel-${width}-${theme}.png` });
      }
      await context.close();
    }
} finally {
  await browser.close();
}
