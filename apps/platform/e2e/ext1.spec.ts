import { spawnSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { externalAccess as t, webPush as p } from "../src/i18n/terms";

const origin = process.env.DOC_ORIGIN!;
const screen = ".p23-route:not([hidden])";
const externalPage = "/settings?tab=external-access";
const profilePage = "/settings?tab=notifications";

test.skip(
  process.env.DOC_PROFILE !== "ext1" || process.env.DOC_MODE !== "check",
  "Стенд EXT1",
);
test.use({ serviceWorkers: "allow" });

async function signIn(context: BrowserContext, role = "head") {
  const response = await context.request.post("/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: "doc-" + role, password: "doc-local-fixture-only" },
  });
  expect(response.ok()).toBe(true);
}

async function open(page: Page, address: string, title: string) {
  await page.goto(address);
  const tour = page.getByRole("button", { name: "Пропустить", exact: true });
  if (await tour.isVisible()) await tour.click();
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
}

function curl(token: string, method: string) {
  const output = spawnSync(
    "curl",
    [
      "--disable",
      "--noproxy",
      "*",
      "--silent",
      "--max-time",
      "10",
      "--output",
      "/dev/null",
      "--write-out",
      "%{http_code}",
      "--config",
      "-",
    ],
    {
      input: `url = "${origin}/api/v3/export/tasks.json"\nrequest = "${method}"\nheader = "Authorization: Bearer ${token}"\n`,
      encoding: "utf8",
    },
  );
  expect(output.status).toBe(0);
  return output.stdout;
}

test("EXT1 выдача токена, чтение через curl, отзыв и подписанный тест вебхука", async ({
  context,
  page,
}) => {
  await signIn(context);
  await open(page, externalPage, t.tokens);
  await page
    .getByLabel(t.name, { exact: true })
    .first()
    .fill("Таблица команды");
  await page
    .getByRole("checkbox", { name: t.scope.tasks, exact: true })
    .check();
  await page.getByRole("button", { name: t.issue }).click();
  const token = await page.getByLabel(t.tokenValue).inputValue();
  expect(await page.getByLabel(t.formula).inputValue()).toContain("IMPORTDATA");
  expect(curl(token, "GET")).toBe("200");
  expect(curl(token, "POST")).toBe("403");
  await page
    .getByRole("link", { name: "Уведомления и Telegram", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: p.title, exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: t.title, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.tokens, exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel(t.tokenValue)).toHaveCount(0);
  await page.getByRole("button", { name: t.revoke }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.revoke })
    .click();
  await expect(page.getByText(t.revoked, { exact: true })).toBeVisible();
  expect(curl(token, "GET")).toBe("401");

  await page
    .getByLabel(t.name, { exact: true })
    .last()
    .fill("Учебный приёмник");
  await page
    .getByLabel(t.webhookUrl, { exact: true })
    .fill("https://receiver.ext1.test/notify");
  await page
    .getByRole("checkbox", {
      name: t.webhookEvent["task.created"],
      exact: true,
    })
    .check();
  await page.getByRole("button", { name: t.webhookAdd }).click();
  await expect(page.getByLabel(t.webhookSecret)).toBeVisible();
  await page.getByRole("button", { name: t.closeSecret }).click();
  await page.getByRole("button", { name: t.webhookTest }).click();
  await expect(
    page.getByText(t.deliveryStatus.delivered, { exact: true }),
  ).toBeVisible({ timeout: 15_000 });
  await expect(
    page.getByText(t.httpStatus(204), { exact: true }),
  ).toBeVisible();
});

test("EXT1 Chromium PWA получает пустой push, читает уведомление и открывает маршрут входящих", async ({
  context,
  page,
}) => {
  await signIn(context);
  await page.setViewportSize({ width: 390, height: 844 });
  const manifest = await context.request.get("/manifest.webmanifest");
  expect((await manifest.json()).display).toBe("standalone");
  await context.grantPermissions(["notifications"], { origin });
  await page.addInitScript(() => {
    let current: PushSubscription | null = null;
    Object.defineProperties(PushManager.prototype, {
      getSubscription: { value: async () => current, configurable: true },
      subscribe: {
        value: async (options: PushSubscriptionOptionsInit) => {
          const applicationKey = options.applicationServerKey as Uint8Array;
          const auth = new Uint8Array(16).fill(5);
          current = {
            endpoint: "https://fcm.googleapis.com/ext1-browser",
            getKey: (name: PushEncryptionKeyName) =>
              name === "p256dh" ? applicationKey.buffer : auth.buffer,
            unsubscribe: async () => {
              current = null;
              return true;
            },
          } as PushSubscription;
          return current;
        },
        configurable: true,
      },
    });
  });
  const session = await context.newCDPSession(page);
  let registrationId: string | undefined;
  session.on("ServiceWorker.workerRegistrationUpdated", (event) => {
    registrationId ||= event.registrations.find(
      (value) => value.scopeURL === origin + "/",
    )?.registrationId;
  });
  await session.send("ServiceWorker.enable");
  await open(page, profilePage, p.title);
  await expect
    .poll(() =>
      page.evaluate(async () =>
        Boolean((await navigator.serviceWorker.getRegistration())?.active),
      ),
    )
    .toBe(true);
  await page.getByRole("button", { name: p.subscribe }).click();
  await expect(page.getByText(p.subscribed, { exact: true })).toBeVisible();
  const quiet = page.getByRole("switch", { name: p.quiet });
  if ((await quiet.getAttribute("aria-checked")) === "true")
    await quiet.click();
  await expect(quiet).toHaveAttribute("aria-checked", "false");
  const response = await context.request.post("/api/__ext1/notice", {
    headers: { Origin: origin },
  });
  expect(response.ok()).toBe(true);
  const { id } = await response.json();

  await expect
    .poll(async () => {
      const status = await context.request.get("/api/v3/settings/push");
      return (await status.json()).devices.find(
        (item: { last_delivered_at: string | null }) => item.last_delivered_at,
      );
    })
    .toBeTruthy();
  await expect.poll(() => registrationId).toBeTruthy();
  const work = context
    .waitForEvent("serviceworker", {
      predicate: (worker) => worker.url().endsWith("/sw.js"),
      timeout: 5_000,
    })
    .catch(() => undefined);
  // A blank document leaves the SPA closed while preserving the CDP target.
  await page.goto("about:blank");
  await session.send("ServiceWorker.deliverPushMessage", {
    origin,
    registrationId: registrationId!,
    data: "",
  });
  const worker =
    context.serviceWorkers().find((item) => item.url().endsWith("/sw.js")) ??
    (await work);
  expect(worker).toBeDefined();
  await expect
    .poll(() =>
      worker!.evaluate(async (id) => {
        const registration = (
          globalThis as unknown as { registration: ServiceWorkerRegistration }
        ).registration;
        return (await registration.getNotifications({ tag: id })).map(
          (notice) => notice.title,
        );
      }, id),
    )
    .toEqual(["Учебное уведомление EXT1"]);
  await open(page, profilePage, p.title);
  await worker!.evaluate(async (id) => {
    const scope = globalThis as unknown as EventTarget & {
      registration: ServiceWorkerRegistration;
    };
    const [notification] = await scope.registration.getNotifications({ tag: id });
    const click = new Event("notificationclick");
    let handling: Promise<unknown> | undefined;
    Object.defineProperties(click, {
      notification: { value: notification },
      waitUntil: { value: (work: Promise<unknown>) => { handling = work; } },
    });
    scope.dispatchEvent(click);
    try {
      await handling;
    } catch (error) {
      // Chromium reserves focusing a client for a trusted system notification click.
      if (!(error instanceof DOMException) || error.name !== "InvalidAccessError") throw error;
    }
  }, id);
  await expect(page).toHaveURL(origin + "/home");
  await open(page, profilePage, p.title);
  await page
    .getByRole("button", { name: p.unsubscribe, exact: true })
    .first()
    .click();
  await expect(page.getByText(p.noDevices, { exact: true })).toBeVisible();
});

test("EXT1 телефоны, темы, axe и права менеджера", async ({ browser }) => {
  for (const width of [1440, 390]) {
    for (const mode of ["light", "dark"] as const) {
      const context = await browser.newContext({
        baseURL: origin,
        viewport: { width, height: 900 },
        colorScheme: mode,
      });
      try {
        await signIn(context);
        const me = await context.request.get("/api/v3/me");
        const { prefs } = await me.json();
        await context.request.put("/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: { ...prefs, theme: mode },
        });
        const page = await context.newPage();
        for (const [path, title, name] of [
          [externalPage, t.tokens, "external-access"],
          [profilePage, p.title, "push"],
        ]) {
          await open(page, path, title);
          await expect(page.locator("html")).toHaveAttribute(
            "data-theme",
            mode,
          );
          await expect
            .poll(() =>
              page.evaluate(() => document.documentElement.scrollWidth),
            )
            .toBeLessThanOrEqual(width);
          const audit = await new AxeBuilder({ page })
            .include(screen)
            .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
            .analyze();
          expect(
            audit.violations.map(({ id, nodes }) => ({
              id,
              targets: nodes.map((node) => node.target),
            })),
          ).toEqual([]);
          const output = process.env.DOC_EXT1_EVIDENCE;
          if (
            output &&
            ((width === 1440 && mode === "light") ||
              (width === 390 && mode === "dark"))
          ) {
            mkdirSync(output, { recursive: true });
            await page.screenshot({
              path: join(output, `${name}-${width}-${mode}.png`),
              fullPage: true,
            });
          }
        }
      } finally {
        await context.close();
      }
    }
  }
  const manager = await browser.newContext({ baseURL: origin });
  try {
    await signIn(manager, "manager");
    const page = await manager.newPage();
    await open(page, profilePage, p.title);
    await expect(page.getByText(t.title, { exact: true })).toHaveCount(0);
    await page.goto(externalPage);
    await expect(page.locator(`${screen} [data-p12-settings="profile"]`)).toBeVisible();
    await expect(
      page.getByRole("heading", { name: t.tokens, exact: true }),
    ).toHaveCount(0);
    expect(
      (await manager.request.get("/api/v3/settings/api-tokens")).status(),
    ).toBe(403);
  } finally {
    await manager.close();
  }
});
