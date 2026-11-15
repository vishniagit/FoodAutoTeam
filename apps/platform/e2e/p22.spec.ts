import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { p22 as t } from "../src/i18n/p22";
const base = "http://127.0.0.1:13130",
  evidence = resolve("../../docs/platform/reports/P22-evidence");
const fixture = process.env.P22_FIXTURE === "true";
const secrets = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const n = l.indexOf("=");
      return [l.slice(0, n), l.slice(n + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(context: BrowserContext, role: string) {
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(
      new URL(route.request().url()).hostname,
    ) ||
    ["blob:", "data:", "chrome-extension:", "chrome:"].includes(
      new URL(route.request().url()).protocol,
    )
      ? route.continue()
      : route.abort(),
  );
  const r = await context.request.post(base + "/api/auth/local/login", {
    headers: { Origin: base },
    data: {
      login: "stand-" + role,
      password: fixture
        ? "fixture-only"
        : secrets["STAND_" + role.toUpperCase() + "_PASSWORD"],
    },
  });
  expect(r.status()).toBe(200);
}
async function research(page: Page) {
  await page.goto("/new-products");
  await page.getByRole("tab", { name: t.research, exact: true }).click();
  await expect(page.locator("[data-p22-research]")).toBeVisible();
}
async function audit(page: Page, selector: string, label: string) {
  const violations: Record<string, unknown> = {};
  await page.setViewportSize({ width: 1440, height: 1000 });
  for (const theme of ["light", "dark"])
    for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) =>
          Object.assign(document.documentElement.dataset, { theme, density }),
        { theme, density },
      );
      await page.waitForTimeout(250);
      violations[theme + "-" + density] = (
        await new AxeBuilder({ page }).include(selector).analyze()
      ).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      }));
    }
  writeFileSync(
    evidence + "/axe-" + label + ".json",
    JSON.stringify(violations, null, 2),
  );
  expect(Object.values(violations).flat()).toEqual([]);
  for (const [width, theme, density] of [
    [1440, "light", "comfort"],
    [1920, "dark", "spacious"],
    [390, "light", "comfort"],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(
      ({ theme, density }) =>
        Object.assign(document.documentElement.dataset, { theme, density }),
      { theme, density },
    );
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      )
      .toBe(true);
    await page.screenshot({
      path: `${evidence}/${label}-${width}-${theme}.png`,
      fullPage: true,
      animations: "disabled",
    });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
}
test("stand: permissions for all three roles and read-only research and packaging", async ({
  browser,
}) => {
  test.skip(fixture);
  const timings: Record<string, unknown> = {};
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext({ reducedMotion: "reduce" });
    await login(context, role);
    const page = await context.newPage();
    const at = performance.now(),
      discovery = await context.request.get(
        base + "/api/v3/new-products/discovery",
      );
    timings[role] = {
      discovery_status: discovery.status(),
      ms: performance.now() - at,
    };
    expect(discovery.status()).toBe(role === "head" ? 200 : 403);
    if (role === "head") {
      await research(page);
      await expect(
        page.getByRole("heading", { name: t.history, exact: true }),
      ).toBeVisible();
      await audit(page, "[data-p22-research]", "stand-research");
      await page.getByRole("tab", { name: t.packaging, exact: true }).click();
      await expect(page.locator("[data-p22-packaging]")).toBeVisible();
    } else if (role === "designer") {
      await page.goto("/editor?tab=packaging");
      await expect(page.locator("[data-p22-packaging]")).toBeVisible();
      const status = await context.request.get(
        base + "/api/v3/packaging/ai/status",
      );
      expect(status.status()).toBe(200);
      expect((await status.json()).codex_available).toBe(false);
    }
    await context.close();
  }
  writeFileSync(
    evidence + "/stand-timings.json",
    JSON.stringify(timings, null, 2),
  );
});
test("fixture: task attachment visible to a colleague and denied to another role", async ({
  browser,
}) => {
  test.skip(!fixture);
  const context = await browser.newContext();
  await login(context, "head");
  const page = await context.newPage();
  await page.goto("/tasks/p22-task");
  const attachment = page.locator("section.attachments").first();
  await attachment.getByLabel(t.add).setInputFiles([
    {
      name: "Задание.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("P22 task attachment"),
    },
    {
      name: "Эскиз.png",
      mimeType: "image/png",
      buffer: readFileSync("public/icon-192.png"),
    },
  ]);
  await expect(
    attachment.getByText("Задание.txt", { exact: false }),
  ).toBeVisible();
  await attachment
    .getByRole("button", { name: t.preview, exact: true })
    .click();
  await expect(page.getByRole("dialog").getByRole("img")).toBeVisible();
  await page.screenshot({
    path: evidence + "/fixture-image-preview-1440.png",
    animations: "disabled",
  });
  await page.keyboard.press("Escape");
  await audit(page, "section.attachments", "fixture-task-files");
  const list = await context.request.get(base + "/api/v3/files/task/p22-task");
  const file = (await list.json()).attachments.find(
    (f: { file_name: string }) => f.file_name === "Задание.txt",
  );
  const colleague = await browser.newContext();
  await login(colleague, "manager");
  const otherPage = await colleague.newPage();
  await otherPage.goto("/tasks/p22-task");
  await expect(
    otherPage.getByText("Задание.txt", { exact: false }),
  ).toBeVisible();
  expect(
    (
      await colleague.request.get(
        base + "/api/v3/files/" + file.id + "/download",
      )
    ).status(),
  ).toBe(200);
  const denied = await browser.newContext();
  await login(denied, "designer");
  expect(
    (
      await denied.request.get(base + "/api/v3/files/" + file.id + "/download")
    ).status(),
  ).toBe(404);
  await expect(
    otherPage.getByRole("button", { name: t.remove, exact: true }),
  ).toHaveCount(0);
  await attachment
    .locator(".attachments-file")
    .filter({ hasText: "Задание.txt" })
    .getByRole("button", { name: t.remove, exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.remove, exact: true })
    .click();
  await expect(
    attachment.getByText("Задание.txt", { exact: false }),
  ).toHaveCount(0);
  expect(
    (
      await colleague.request.get(
        base + "/api/v3/files/" + file.id + "/download",
      )
    ).status(),
  ).toBe(404);
  await context.close();
  await colleague.close();
  await denied.close();
});
test("fixture: chat uploads and sends a file, private to members", async ({
  browser,
}) => {
  test.skip(!fixture);
  const context = await browser.newContext();
  await login(context, "head");
  const r = await context.request.post(base + "/api/v3/team/chats", {
    headers: { Origin: base },
    data: {
      title: "Упаковка P22",
      member_ids: ["p22-manager"],
      request_key: crypto.randomUUID(),
    },
  });
  expect(r.status()).toBe(201);
  const chat = (await r.json()).data;
  const page = await context.newPage();
  await page.goto("/team");
  await page.getByRole("tab", { name: "Чаты", exact: true }).click();
  await page.getByRole("button", { name: "Упаковка P22", exact: true }).click();
  await page.getByLabel(t.add).setInputFiles([
    {
      name: "Эскиз.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("P22 chat attachment"),
    },
  ]);
  await expect(page.getByText("Эскиз.txt", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Отправить", exact: true }).click();
  await expect(
    page.locator('[role="log"]').getByText("Эскиз.txt", { exact: false }),
  ).toBeVisible();
  const messages = await context.request.get(
      base + "/api/v3/team/chats/" + chat.id + "/messages",
    ),
    file = (await messages.json()).data.items[0].files[0];
  await audit(page, "[data-p13b-team]", "fixture-chat-files");
  const colleague = await browser.newContext();
  await login(colleague, "manager");
  const second = await colleague.newPage();
  await second.goto("/team");
  await second.getByRole("tab", { name: "Чаты", exact: true }).click();
  await second.getByRole("button", { name: /Упаковка P22/ }).click();
  await expect(
    second.locator('[role="log"]').getByText("Эскиз.txt", { exact: false }),
  ).toBeVisible();
  expect(
    (
      await colleague.request.get(
        base + `/api/v3/team/chats/${chat.id}/files/${file.id}`,
      )
    ).status(),
  ).toBe(200);
  const outsider = await browser.newContext();
  await login(outsider, "designer");
  expect(
    (
      await outsider.request.get(
        base + `/api/v3/team/chats/${chat.id}/files/${file.id}`,
      )
    ).status(),
  ).toBe(404);
  await context.close();
  await colleague.close();
  await outsider.close();
});
test("fixture: discovery mock -> economics -> idea and tracked query", async ({
  browser,
}) => {
  test.skip(!fixture);
  const context = await browser.newContext();
  await login(context, "head");
  const page = await context.newPage();
  await research(page);
  await page
    .getByLabel(t.query, { exact: true })
    .fill("Порционные завтраки с ягодами");
  await page.getByRole("button", { name: t.start, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Гранола в стакане", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.saveQuery, exact: true }).click();
  await page.getByRole("button", { name: t.assessment, exact: true }).click();
  for (const [label, value] of [
    [t.price, "200"],
    [t.cost, "50"],
    [t.fees, "20"],
    [t.unit, "пачка 100 г"],
    [t.basis, "КП и оценка команды"],
  ])
    await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByRole("button", { name: t.calculate, exact: true }).click();
  await page
    .getByRole("button", { name: t.saveAssessment, exact: true })
    .click();
  await page.getByRole("button", { name: t.toIdea, exact: true }).click();
  await expect(
    page.getByRole("button", { name: t.openIdea, exact: true }),
  ).toBeVisible();
  await audit(page, "[data-p22-research]", "fixture-research");
  await context.close();
});
test("fixture: packaging brief -> Codex mock variant -> approval -> print package", async ({
  browser,
}) => {
  test.skip(!fixture);
  const context = await browser.newContext();
  await login(context, "admin");
  const page = await context.newPage();
  await page.goto("/editor?tab=packaging");
  await expect(page.locator("[data-p22-packaging]")).toBeVisible();
  // Product selection uses Radix, with the same generated-client catalog as the editor.
  const combobox = page.getByRole("combobox").first();
  await combobox.click();
  await page.getByRole("option", { name: /Гранола с ягодами/ }).click();
  await page
    .getByLabel(t.instructions, { exact: true })
    .fill("Лицевая сторона упаковки с ягодами");
  await page.getByRole("button", { name: t.buildBrief, exact: true }).click();
  await page.getByRole("button", { name: t.generate, exact: true }).click();
  await page.getByRole("button", { name: t.submit, exact: true }).click();
  await page.getByRole("button", { name: t.approve, exact: true }).click();
  await expect(
    page
      .locator("[data-p22-packaging]")
      .getByText("Согласован", { exact: true }),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: t.package, exact: true }).click();
  const file = await download;
  await file.saveAs("/tmp/codex-P22-work/packaging.zip");
  await audit(page, "[data-p22-packaging]", "fixture-packaging");
  await context.close();
});

test("fixture: approval comment attachment and PDF preview", async ({
  browser,
}) => {
  test.skip(!fixture);
  const context = await browser.newContext();
  await login(context, "head");
  const page = await context.newPage();
  await page.goto("/home");
  await page.getByRole("button", { name: t.comments, exact: true }).click();
  const comment = "Файл согласования P22 " + Date.now();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(t.notes, { exact: true }).fill(comment);
  await dialog.getByRole("button", { name: t.send, exact: true }).click();
  await expect(dialog.getByText(comment, { exact: true })).toBeVisible();
  const stream = "BT /F1 12 Tf 20 100 Td (P22 approval) Tj ET";
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((object, i) => {
    offsets.push(Buffer.byteLength(pdf));
    pdf += `${i + 1} 0 obj\n${object}\nendobj\n`;
  });
  const xref = Buffer.byteLength(pdf);
  pdf += `xref\n0 6\n0000000000 65535 f \n${offsets.map((offset) => String(offset).padStart(10, "0") + " 00000 n ").join("\n")}\ntrailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  await dialog
    .locator("article")
    .filter({ hasText: comment })
    .getByLabel(t.add)
    .setInputFiles([
      {
        name: "Согласование.pdf",
        mimeType: "application/pdf",
        buffer: Buffer.from(pdf),
      },
    ]);
  await dialog
    .locator("article")
    .filter({ hasText: comment })
    .getByRole("button", { name: t.preview, exact: true })
    .click();
  const preview = page.locator("iframe.attachments-preview");
  await expect(preview).toBeVisible();
  await page.waitForTimeout(1500);
  await page.screenshot({
    path: evidence + "/fixture-pdf-preview-1440.png",
    animations: "disabled",
  });
  await page.keyboard.press("Escape");
  await expect(
    dialog
      .locator("article")
      .filter({ hasText: comment })
      .getByText("Согласование.pdf", { exact: false }),
  ).toBeVisible();
  expect(
    (
      await new AxeBuilder({ page }).include('[role="dialog"]').analyze()
    ).violations.map((v) => v.id),
  ).toEqual([]);
  await context.close();
});

test("stand: legacy references use the same stand API and cached navigation budget", async ({
  browser,
}) => {
  test.skip(fixture);
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await login(context, "head");
  const page = await context.newPage();
  await research(page);
  await page.getByRole("link", { name: "Задачи", exact: true }).first().click();
  const cached = await page.evaluate(async () => {
    const link = [...document.querySelectorAll<HTMLAnchorElement>("a")].find(
      (a) => a.pathname === "/new-products",
    )!;
    const before = performance.now();
    link.click();
    await new Promise<void>((resolve) => {
      const check = () =>
        document.querySelector("[data-p13a]")
          ? resolve()
          : requestAnimationFrame(check);
      check();
    });
    return performance.now() - before;
  });
  expect(cached).toBeLessThan(200);
  const results: Record<string, unknown> = { cached_navigation_ms: cached };
  // Static legacy UI is read from the existing audit server; every browser API
  // request is fulfilled by our own stand API. The audit server's API is unused.
  await context.route("**/api/**", async (route) => {
    const request = route.request(),
      url = new URL(request.url());
    if (request.method() !== "GET" || request.resourceType() === "eventsource")
      return route.abort();
    const response = await context.request.get(
      "http://127.0.0.1:13131" +
        url.pathname.replace(/^\/api/, "") +
        url.search,
    );
    await route.fulfill({ response });
  });
  for (const [label, path] of [
    ["discovery", "/products/discovery"],
    ["packaging", "/products/design"],
    ["tasks", "/tasks"],
    ["chats", "/chats"],
    ["competition", "/sales/prices/competition"],
  ]) {
    const response = await page.goto("http://127.0.0.1:13096" + path);
    await page.waitForTimeout(2000);
    const text = await page.locator("body").innerText();
    results[label] = {
      path: page.url(),
      status: response?.status(),
      loaded:
        Boolean(response?.ok()) && text.trim().length > 100 &&
        !page.url().includes("/login") &&
        !text.includes("404") &&
        !text.includes("Internal Server Error"),
    };
    if (
      response?.ok() && text.trim().length > 100 &&
      !text.includes("Internal Server Error") &&
      !page.url().includes("/login") &&
      (await page.locator('input[type="password"]').count()) === 0
    )
      await page.screenshot({
        path: `${evidence}/legacy-${label}-1440-light.png`,
        animations: "disabled",
        fullPage: true,
      });
  }
  writeFileSync(
    evidence + "/legacy-and-cache.json",
    JSON.stringify(results, null, 2),
  );
  await context.close();
});
