import { expect, test } from "@playwright/test";
import { browserOrigin } from "./environment";

test.skip(!process.env.OPT_BROWSER, "The OPT fixture requires the private synthetic database");

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "slim_session", value: "opt-local-perf", url: browserOrigin }]);
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === browserOrigin ? route.fallback() : route.abort(),
  );
});

test("anomalies retry the pending response and render the published snapshot", async ({ page }) => {
  const anomalyPath = (url: string) => new URL(url).pathname === "/api/v3/insights/anomalies";
  const pending = page.waitForResponse(response => anomalyPath(response.url()) && response.status() === 202);
  const ready = page.waitForResponse(response => anomalyPath(response.url()) && response.status() === 200);
  await page.goto("/insights?tab=anomalies");
  expect((await pending).headers()["retry-after"]).toBe("2");
  const payload = await (await ready).json();
  const card = page.locator(".card").filter({ has: page.getByRole("heading", { name: "Аномалии", exact: true }) });
  await expect(card).toBeVisible();
  if (payload.items.length) {
    await expect(card.locator(".ai-anomaly-item")).toHaveCount(payload.items.length);
  } else {
    await expect(card.getByText(payload.reason, { exact: true })).toBeVisible();
  }
});

for (const [pagePath, apiPaths] of [
  ["/home", ["/v3/myday", "/v3/jobs"]],
  ["/products", ["/v3/products"]],
  ["/products?tab=audit", ["/v3/products/audit"]],
  ["/products/opt-sku-1?tab=audit", ["/v3/products/opt-sku-1", "/v3/products/opt-sku-1/audit"]],
  ["/supply?tab=replenishment", ["/v3/supply/replenishment", "/v3/supply/forecast"]],
  ["/feedback?tab=insights", ["/v3/feedback/insights"]],
] as const) {
  test(`opens ${pagePath} with the synthetic API`, async ({ page }) => {
    const responses = apiPaths.map(path => page.waitForResponse(response =>
      new URL(response.url()).pathname === "/api" + path && response.status() === 200,
    ));
    await page.goto(pagePath);
    for (const response of responses) expect(await (await response).json()).toBeTruthy();
    await expect(page.locator("main#content")).toBeVisible();
  });
}
