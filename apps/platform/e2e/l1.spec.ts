import { test, expect } from "@playwright/test";
import { readFileSync, appendFileSync } from "node:fs";
const accounts = Object.fromEntries(
  readFileSync(
    process.env.L1_ACCOUNTS || "/home/vishnia/Foodautoteam-stand/accounts.env",
    "utf8",
  )
    .split("\n")
    .filter((l) => l.includes("="))
    .map((line) => {
      const at = line.indexOf("=");
      return [
        line.slice(0, at),
        line.slice(at + 1).replace(/^['"]|['"]$/g, ""),
      ];
    }),
);
for (const role of ["head", "manager", "designer"])
  for (const width of [1440, 1920, 390])
    for (const theme of ["light", "dark"]) {
      test(`${role} ${width} ${theme}: product page, cached return, file controls and compact tabs`, async ({
        page,
        context,
        baseURL,
      }) => {
        await page.setViewportSize({ width, height: 1000 });
        await page.route("**/*", async (route) => {
          const request = route.request(),
            url = new URL(request.url());
          if (
            !["127.0.0.1", "localhost"].includes(url.hostname) &&
            !["data:", "blob:"].includes(url.protocol)
          )
            return route.fulfill({
              contentType: "image/svg+xml",
              body: '<svg xmlns="http://www.w3.org/2000/svg"/>',
            });
          if (url.pathname === "/api/v3/events")
            return route.fulfill({
              contentType: "text/event-stream",
              body: ": L1 browser\n\n",
            });
          if (!["GET", "HEAD"].includes(request.method()))
            return route.fulfill({ json: {} });
          return route.continue();
        });
        await page.route("**/api/v3/me", async (route) => {
          const response = await route.fetch(),
            me = await response.json();
          await route.fulfill({
            response,
            json: {
              ...me,
              prefs: {
                ...me.prefs,
                theme,
                density: "comfort",
                reduced_motion: true,
                open_tabs: Array.from({ length: 20 }, (_, i) => ({
                  kind: "product",
                  id: `l1-tab-${i}`,
                  title: `Проверка открытого товара ${i + 1}`,
                })),
                help_progress: Object.fromEntries(
                  [
                    "shell",
                    "home",
                    "products",
                    "tables",
                    "settings",
                    "supply",
                    "finance",
                  ].map((s) => [s + "-v1", "skipped"]),
                ),
                onboarding: { dismissed: true },
              },
            },
          });
        });
        const login = await context.request.post(
          baseURL + "/api/auth/local/login",
          {
            headers: {
              origin: process.env.AUTH_ORIGIN || "http://127.0.0.1:13110",
            },
            data: {
              login: `stand-${role}`,
              password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
            },
          },
        );
        expect(login.status()).toBe(200);
        const response = await context.request.get(
          baseURL + "/api/v3/products?limit=1",
        );
        expect(response.ok()).toBe(true);
        const product = (await response.json()).items[0];
        expect(product).toBeTruthy();
        await page.goto("/products?provider=wb");
        const list = page.locator(".p23-route:not([hidden]) .p4-products");
        await expect(list.locator(".product-cell").first()).toBeVisible({
          timeout: 20_000,
        });
        const search = list.locator(".filter-bar-search input");
        if (await search.count()) {
          await search.fill(product.code);
          await page.waitForTimeout(500);
        }
        const before = await page.evaluate(() => {
          scrollTo(0, 200);
          return scrollY;
        });
        if (width >= 768) {
          const cells = list
            .locator("tbody tr[data-interaction-row] td")
            .filter({
              hasNot: page.locator(
                'button,a,input,select,textarea,[role="button"],[role="checkbox"]',
              ),
            });
          await expect(cells.first()).toBeVisible();
          await cells.first().click();
        } else await list.locator(".product-cell").first().click();
        await expect(
          page.locator(".p23-route:not([hidden]) .product-page h1"),
        ).toBeVisible({ timeout: 20_000 });
        await expect(page).toHaveURL(/\/products\/[^?]+/);
        await expect(page.getByRole("dialog")).toHaveCount(0);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
        ).toBe(true);
        const primary = page
          .locator(".p23-route:not([hidden]) .p4-detail > div > .tabs")
          .first();
        await expect(primary.getByRole("tab")).toHaveCount(6);
        const cachedReturnMs = await page.evaluate(
          () =>
            new Promise<number>((resolve, reject) => {
              const start = performance.now();
              const back = Array.from(
                document.querySelectorAll<HTMLButtonElement>(
                  ".p23-route:not([hidden]) button",
                ),
              ).find(
                (button) => button.textContent?.trim() === "Назад к товарам",
              );
              if (!back) {
                reject(new Error("Back button missing"));
                return;
              }
              const timeout = setTimeout(
                () => reject(new Error("Cached list did not render")),
                2000,
              );
              const check = () => {
                const list = document.querySelector<HTMLElement>(
                  ".p23-route:not([hidden]) .p4-products",
                );
                if (list?.checkVisibility()) {
                  clearTimeout(timeout);
                  resolve(performance.now() - start);
                } else requestAnimationFrame(check);
              };
              back.click();
              requestAnimationFrame(check);
            }),
        );
        if (width >= 768) expect(cachedReturnMs).toBeLessThan(200);
        appendFileSync(
          `${process.env.TMPDIR || "/tmp/codex-L1-browser"}/navigation-samples.jsonl`,
          JSON.stringify({ role, width, theme, cachedReturnMs }) + "\n",
        );

        await expect(page).toHaveURL(/\/products\?provider=wb/);
        if (await search.count())
          await expect(search).toHaveValue(product.code);
        await expect.poll(() => page.evaluate(() => scrollY)).toBe(before);
        const objects = page.locator(".topbar .object-tabs");
        await expect(objects).toBeVisible();
        await expect(
          objects.getByRole("button", { name: /Ещё \d+/ }),
        ).toBeVisible();
        const tabs = objects.locator(".object-tab");
        for (let i = 0; i < (await tabs.count()); i++)
          expect(Math.round((await tabs.nth(i).boundingBox())!.height)).toBe(
            28,
          );
        await page.goto("/products?tab=import");
        if (role === "head") {
          const native = page
            .locator('.p23-route:not([hidden]) input[type="file"]')
            .first();
          await expect(native).toBeAttached();
          await native.setInputFiles({
            name: "проверка.xlsx",
            mimeType:
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            buffer: Buffer.from("fixture, do not submit"),
          });
          await expect(page.getByText(/проверка.xlsx ·/)).toBeVisible();
          await page
            .getByRole("button", { name: "Убрать", exact: true })
            .click();
          expect(
            await native.evaluate(
              (el) => (el as HTMLInputElement).files?.length,
            ),
          ).toBe(0);
        }
      });
    }
