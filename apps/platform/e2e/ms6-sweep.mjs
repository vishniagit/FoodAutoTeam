/** MS6 visual matrix and Playwright scenario on a disposable local stand. */
import assert from "node:assert/strict";

const origin = process.env.BASE ?? "http://127.0.0.1:13256";
if (origin !== "http://127.0.0.1:13256") {
  throw new Error("MS6 changes only the disposable local stand on port 13256");
}
process.env.BASE = origin;
const { default: sweep } = await import("../../../tools/ui-check/sweep.cjs");
const url = origin + "/settings?tab=calculations";
const endpoint = origin + "/api/v3/settings/calculations";
const key = "unit.usn6_pct";
const label = "Ставка УСН «Доходы»";
const route = "/settings?tab=calculations";

async function signIn(page, role) {
  const response = await page.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin },
    data: {
      login: process.env[role.toUpperCase() + "_LOGIN"],
      password: process.env[role.toUpperCase() + "_PASSWORD"],
    },
  });
  assert.equal(response.status(), 200);
}

async function workflow(browser) {
  for (const role of ["head", "manager"]) {
    const page = await browser.newPage({ viewport: { width: 390, height: 900 }, serviceWorkers: "block" });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/*", request => new URL(request.request().url()).origin === origin
      ? request.continue() : request.abort());
    try {
      await signIn(page, role);
      await page.goto(url);
      const search = page.getByRole("searchbox", { name: "Поиск по названию" });
      await search.fill("ставка усн");
      const field = page.getByLabel(label, { exact: true });
      await field.waitFor();
      if (role === "manager") {
        assert.equal(await field.getAttribute("readonly"), "");
        assert.equal(await page.getByRole("button", { name: /Сохранить изменения/ }).count(), 0);
        const response = await page.request.put(endpoint, {
          headers: { Origin: origin }, data: { version: 0, changes: { [key]: "12" } },
        });
        assert.equal(response.status(), 403);
        continue;
      }
      await field.fill("8,25");
      await page.getByRole("button", { name: "Отменить", exact: true }).click();
      assert.equal(await field.inputValue(), "6");

      await field.fill("8,25");
      await page.getByRole("button", { name: "Сохранить изменения (1)" }).click();
      await page.getByRole("status").filter({ hasText: "Изменения сохранены" }).waitFor();
      await page.locator("summary").filter({ hasText: "Журнал изменений" }).click();
      await page.getByText("6 % → 8,25 %", { exact: true }).waitFor();

      await field.fill("10");
      const current = await (await page.request.get(endpoint)).json();
      const external = await page.request.put(endpoint, {
        headers: { Origin: origin }, data: { version: current.version, changes: { [key]: "9" } },
      });
      assert.equal(external.status(), 200);
      await page.getByRole("button", { name: "Сохранить изменения (1)" }).click();
      await page.getByRole("alert").filter({ hasText: "Параметры уже изменились" }).waitFor();
      await page.getByRole("button", { name: "Перезагрузить значения" }).click();
      await page.waitForFunction(value => [...document.querySelectorAll("input")].some(input => input.value === value), "9");
      await page.getByRole("button", { name: `Сбросить «${label}»` }).click();
      await page.getByRole("button", { name: "Сохранить изменения (1)" }).click();
      await page.getByRole("status").filter({ hasText: "Изменения сохранены" }).waitFor();
      assert.equal(await field.inputValue(), "6");

      const latest = await (await page.request.get(endpoint)).json();
      const defaults = await page.request.put(endpoint, {
        headers: { Origin: origin },
        data: { version: latest.version, changes: {
          "prices.promo_margin_pct": "23.5", "ads.step_pct": "18", "ads.window_days": 10,
        } },
      });
      assert.equal(defaults.status(), 200);
      await page.goto(origin + "/autopilot?tab=rules");
      await page.getByRole("button", { name: "Создать правило" }).click();
      await page.getByRole("combobox", { name: "Направление" }).click();
      await page.getByRole("option", { name: "Маржа акций" }).click();
      assert.equal(await page.getByLabel("Целевая маржа, %").inputValue(), "23.5");
      await page.getByRole("combobox", { name: "Направление" }).click();
      await page.getByRole("option", { name: "Ставки кластеров WB" }).click();
      assert.equal(await page.getByLabel("Максимальное изменение ставки, %").inputValue(), "18");
      assert.equal(await page.getByLabel("Окно, дней").inputValue(), "10");
    } finally {
      await page.close();
      assert.deepEqual(errors, []);
    }
  }
  console.log("MS6 Playwright: сохранение, отмена, журнал, конфликт, перезагрузка, сброс, права менеджера и умолчания правил");
}

sweep.main({
  async onState({ page }) {
    const settings = page.locator("[data-p12-settings=calculations]");
    await settings.getByRole("searchbox").waitFor();
    await settings.getByText("На что влияет", { exact: true }).first().click();
    await settings.locator("summary").filter({ hasText: "Журнал изменений" }).click();
  },
  routesForRole: () => [route],
  afterSweep: workflow,
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
