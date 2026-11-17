import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function open(page: Page, route: string) {
  await page.goto(route);
  await expect(page.locator("main")).toBeVisible();
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
}

for (const role of ["head", "admin", "marketplace_manager"]) {
  test(`${role}: readable phone content at 360/390 in both themes`, async ({
    page,
  }) => {
    let theme = "light";
    await page.route("**/*", async (route) => {
      const req = route.request(),
        url = new URL(req.url());
      if (url.hostname !== "127.0.0.1")
        return route.fulfill({
          contentType: "image/svg+xml",
          body: '<svg xmlns="http://www.w3.org/2000/svg"/>',
        });
      if (url.pathname === "/api/v3/events")
        return route.fulfill({
          contentType: "text/event-stream",
          body: ": M6\n\n",
        });
      if (
        req.method() === "POST" &&
        ["/api/v3/reports/query", "/api/v3/reports/chart-guidance"].includes(
          url.pathname,
        )
      )
        return route.fulfill({
          response: await route.fetch({
            headers: { ...req.headers(), origin: "http://127.0.0.1:13172" },
          }),
        });
      if (!["GET", "HEAD"].includes(req.method()))
        return route.fulfill({ json: {} });
      return route.continue();
    });
    await page.route("**/api/v3/me", async (route) => {
      const response = await route.fetch(),
        body = await response.json();
      body.prefs = {
        ...body.prefs,
        theme,
        open_tabs: [],
        reduced_motion: true,
        onboarding: { dismissed: true },
        help_progress: Object.fromEntries(
          [
            "shell",
            "home",
            "products",
            "tasks",
            "sales",
            "reports",
            "tables",
            "supply",
            "finance",
            "team",
            "factory",
            "editor",
            "settings",
            "feedback",
            "autopilot",
            "new-products",
            "insights",
          ].map((name) => [name + "-v1", "skipped"]),
        ),
      };
      await route.fulfill({ response, json: body });
    });
    const response = await page.request.post("/api/auth/local/login", {
      headers: { origin: "http://127.0.0.1:13172" },
      data: {
        login: process.env[role.toUpperCase() + "_LOGIN"],
        password: process.env[role.toUpperCase() + "_PASSWORD"],
      },
    });
    expect(response.ok()).toBeTruthy();
    const me = await (await page.request.get("/api/v3/me")).json();
    const finance = me.permissions.includes("finance.read");
    for (theme of ["light", "dark"])
      for (const width of [390, 360]) {
        await page.setViewportSize({ width, height: 844 });
        await open(page, "/home");
        const ask = page.locator(".a9-ask input");
        if (await ask.count()) {
          await expect(ask).toHaveAttribute("placeholder", "Выручка за месяц");
          expect(
            await ask.evaluate((el: HTMLInputElement) => {
              const style = getComputedStyle(el);
              const context = document
                .createElement("canvas")
                .getContext("2d")!;
              context.font = style.font;
              return (
                context.measureText(el.placeholder).width <=
                el.clientWidth -
                  parseFloat(style.paddingLeft) -
                  parseFloat(style.paddingRight)
              );
            }),
          ).toBeTruthy();
        }
        await expect
          .poll(() =>
            page
              .locator(".kpi-grid:visible")
              .first()
              .evaluate(
                (el) =>
                  getComputedStyle(el).gridTemplateColumns.split(" ").length,
              ),
          )
          .toBe(1);
        const rows = page.locator(".insight-home-row:visible");
        for (const row of await rows.all()) {
          const title = await row.locator("span").boundingBox(),
            amount = await row.locator("strong").boundingBox();
          expect(title).not.toBeNull();
          expect(amount).not.toBeNull();
          expect(amount!.y).toBeGreaterThanOrEqual(
            title!.y + title!.height - 1,
          );
        }
        for (const mover of await page.locator(".mover:visible").all()) {
          const name = await mover.locator(".product-cell").boundingBox(),
            value = await mover.locator(".mover-change").boundingBox();
          expect(value!.y).toBeGreaterThanOrEqual(name!.y + name!.height - 1);
        }
        const heading = page
          .locator(".card-heading:has(> .button):visible")
          .first();
        if (await heading.count()) {
          const title = await heading.locator("h2").boundingBox();
          const action = await heading
            .locator(":scope > .button")
            .first()
            .boundingBox();
          expect(action!.y).toBeGreaterThanOrEqual(
            title!.y + title!.height - 1,
          );
        }
        await open(page, finance ? "/finance?tab=pnl" : "/sales?tab=overview");
        await expect(page.locator(".kpi-label:visible").first()).toBeVisible();
        expect(
          (
            await new AxeBuilder({ page })
              .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
              .analyze()
          ).violations,
        ).toEqual([]);
        expect(
          await page
            .locator(".kpi-label:visible")
            .first()
            .evaluate((el) => getComputedStyle(el).overflowWrap),
        ).toBe("normal");
        await open(
          page,
          finance ? "/finance?tab=source" : "/sales?tab=signals",
        );
        const list = page.locator("main .content-tab-list:visible").first();
        const active = list.locator('[aria-selected="true"]');
        await expect(active).toBeVisible();
        await expect
          .poll(async () => {
            const outer = await list.boundingBox(),
              selected = await active.boundingBox();
            return (
              !!outer &&
              !!selected &&
              selected.x >= outer.x - 1 &&
              selected.x + selected.width <= outer.x + outer.width + 1
            );
          })
          .toBeTruthy();
        expect(await list.getAttribute("data-scroll-start")).toBe("true");
        expect(await list.getAttribute("data-scroll-end")).toBe("false");
        await open(page, "/reports?tab=builder");
        const kinds = page
          .locator(".r3-step .content-tab-list:visible")
          .first();
        await expect(kinds).toBeVisible();
        for (const kind of await kinds.getByRole("tab").all()) {
          await kind.click();
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
          ).toBeTruthy();
        }
        await open(page, "/team?tab=chats");
        await page
          .getByRole("tab", { name: "Обсуждения объектов", exact: true })
          .click();
        await expect(
          page.getByRole("heading", { name: "Объект обсуждения", exact: true }),
        ).toBeVisible();
        await open(page, "/supply?tab=stock");
        const card = page.locator(".data-card:visible").first();
        await expect(card).toBeVisible();
        expect(
          await card
            .locator("dl > div")
            .first()
            .evaluate(
              (el) =>
                getComputedStyle(el).gridTemplateColumns.split(" ").length,
            ),
        ).toBe(1);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBeTruthy();
        await page.evaluate(async () => {
          // The callback is local and never runs: this toast tests geometry only.
          const modulePath = "/src/ui/UndoToast.tsx";
          const module = await import(/* @vite-ignore */ modulePath);
          module.undoToast(
            async () => {},
            Date.now() + 60_000,
            "Изменения сохранены. Проверьте данные за выбранный месяц.",
          );
        });
        const toast = page.locator("[data-sonner-toast]").last();
        await expect(toast).toBeVisible();
        const close = toast.locator("[data-close-button]");
        await expect(close).toBeVisible();
        await expect
          .poll(async () => {
            const t = await toast.boundingBox(),
              c = await close.boundingBox();
            return (
              !!t &&
              !!c &&
              t.x >= 0 &&
              t.x + t.width <= width &&
              t.y + t.height <= 844 - 64 &&
              c.x >= t.x &&
              c.y >= t.y &&
              c.x + c.width <= t.x + t.width &&
              c.y + c.height <= t.y + t.height
            );
          })
          .toBeTruthy();
        await close.click();
      }
  });
}
