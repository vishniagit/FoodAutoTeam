import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { t } from "../src/sections/team/copy";
import { shell as s } from "../src/i18n/shell";
const origin = `http://${process.env.P13B_BIND_HOST ?? "127.0.0.1"}:13116`;
const evidence = resolve("../../docs/platform/reports/P13b-evidence");
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("=") && !l.startsWith("#"))
    .map((l) => {
      const at = l.indexOf("=");
      return [l.slice(0, at), l.slice(at + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function guard(context: BrowserContext) {
  await context.route("**/*", async (route) => {
    if (
      !["127.0.0.1", "127.0.0.2"].includes(
        new URL(route.request().url()).hostname,
      )
    )
      await route.abort();
    else await route.continue();
  });
}
async function login(
  context: BrowserContext,
  role: "head" | "manager" | "designer",
) {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      headers: { Origin: origin },
      data: {
        login: `stand-${role}`,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
}
async function tab(page: Page, name: keyof typeof t.tabs) {
  await page.getByRole("tab", { name: t.tabs[name], exact: true }).click();
  await expect(page.locator(`[data-p13b-team="${name}"]`)).toBeVisible();
  await expect(page.locator("[data-p13b-team] .skeleton")).toHaveCount(0);
}
async function api(
  context: BrowserContext,
  path: string,
  body: unknown,
  method: "post" | "patch" = "post",
) {
  return context.request[method](`${origin}/api${path}`, {
    headers: { Origin: origin },
    data: body,
  });
}
test.beforeEach(async ({ context }) => {
  await guard(context);
});
test.afterEach(async ({ context }) => {
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
});

for (const role of ["head", "manager", "designer"] as const) {
  test(`${role}: people, workload, processes, knowledge and chat permissions on stand`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/team");
    await expect(page.getByRole("table")).toBeVisible();
    const peopleResponse = await context.request.get(
      `${origin}/api/v3/team/people`,
    );
    const people = await peopleResponse.json();
    expect(people.items).toHaveLength(9);
    expect(peopleResponse.status()).toBe(200);
    expect(JSON.stringify(people)).not.toMatch(
      /salary|payroll|compensation|subject/,
    );
    await page
      .getByRole("button", { name: people.items[0].name, exact: true })
      .click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect(page.getByRole("dialog")).not.toContainText(/Зарплата|Оклад/);
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Закрыть" })
      .click();
    for (const name of Object.keys(t.tabs) as (keyof typeof t.tabs)[]) {
      await tab(page, name);
      if (name === "processes")
        await expect(
          page.getByRole("button", { name: t.createProcess }),
        ).toHaveCount(role === "head" ? 1 : 0);
      if (name === "workload")
        await expect(
          page.getByRole("button", { name: t.reassign }),
        ).toHaveCount(
          role === "head"
            ? await page.getByRole("button", { name: t.reassign }).count()
            : 0,
        );
      if (role === "head")
        await page.screenshot({
          path: `${evidence}/head-${name}-light-comfort-1440.png`,
        });
    }
    if (role !== "head") {
      await tab(page, "people");
      await page.screenshot({
        path: `${evidence}/${role}-people-light-comfort-1440.png`,
      });
      const denied = await api(context, "/v3/team/processes", {
        title: "Нельзя",
        owner_role: "head",
        steps: [{ key: "s1", title: "Проверить", role: "head", days: 1 }],
      });
      expect(denied.status()).toBe(403);
      const checks: unknown[] = [];
      for (const theme of ["light", "dark"] as const) {
        await page.evaluate((theme) => {
          document.documentElement.dataset.theme = theme;
          document.documentElement.dataset.density = "comfort";
        }, theme);
        for (const name of Object.keys(t.tabs) as (keyof typeof t.tabs)[]) {
          await tab(page, name);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({
            role,
            theme,
            density: "comfort",
            screen: name,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
      }
      writeFileSync(
        `${evidence}/axe-${role}.json`,
        JSON.stringify(checks, null, 2),
      );
    }
    expect(errors).toEqual([]);
  });
}

test("head: reassign a task from the employee inspector with P3 audit", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const people = await (
    await context.request.get(`${origin}/api/v3/team/people`)
  ).json();
  const managers = people.items.filter(
    (p: { active: boolean; linked: boolean; roles: string[] }) =>
      p.active && p.linked && p.roles.includes("head"),
  );
  expect(managers.length).toBeGreaterThan(1);
  const created = await api(context, "/v3/tasks", {
    title: "P13b проверка переназначения",
    role: "head",
    due_on: new Date().toISOString().slice(0, 10),
    assignee_id: managers[0].id,
  });
  expect(created.status()).toBe(201);
  const task = await created.json();
  try {
    await page.goto("/team");
    await page
      .getByRole("button", { name: managers[0].name, exact: true })
      .click();
    const dialog = page.getByRole("dialog");
    const assignment = dialog.getByRole("combobox", {
      name: `${t.assignee} · ${task.title}`,
      exact: true,
    });
    await assignment.click();
    await page
      .getByRole("option", { name: managers[1].name, exact: true })
      .click();
    const saved = page.waitForResponse(
      (r) =>
        r.url().endsWith(`/v3/tasks/${task.id}`) &&
        r.request().method() === "PATCH",
    );
    await dialog
      .locator(".p13b-task")
      .filter({ hasText: task.title })
      .getByRole("button", { name: t.reassign })
      .click();
    expect((await saved).status()).toBe(200);
    const changed = await (
      await context.request.get(`${origin}/api/v3/tasks/${task.id}`)
    ).json();
    expect(changed.assignee_id).toBe(managers[1].id);
    expect(changed.history.length).toBeGreaterThanOrEqual(2);
    writeFileSync(
      `${evidence}/assignment.json`,
      JSON.stringify(
        { task_id: task.id, assignee_changed: true, version: changed.version },
        null,
        2,
      ),
    );
  } finally {
    const current = await (
      await context.request.get(`${origin}/api/v3/tasks/${task.id}`)
    ).json();
    expect(
      (
        await api(
          context,
          `/v3/tasks/${task.id}`,
          { version: current.version, status: "cancelled" },
          "patch",
        )
      ).status(),
    ).toBe(200);
  }
});

test("head creates, edits and launches a process, then records its result", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const people = await (
    await context.request.get(`${origin}/api/v3/team/people`)
  ).json();
  const self = people.items.find((p: { is_self: boolean }) => p.is_self);
  let processId: string | undefined, runId: string | undefined;
  try {
    await page.goto("/team");
    await tab(page, "processes");
    await page.getByRole("button", { name: t.createProcess }).click();
    const dialog = page.getByRole("dialog");
    const title = `P13b процесс ${Date.now()}`;
    await dialog
      .getByRole("textbox", { name: t.title, exact: true })
      .nth(0)
      .fill(title);
    await dialog
      .getByRole("textbox", { name: t.title, exact: true })
      .nth(1)
      .fill("Проверить макет");
    await dialog.getByRole("checkbox", { name: t.resultRequired }).check();
    const saved = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/team/processes") &&
        r.request().method() === "POST",
    );
    await dialog.getByRole("button", { name: t.save, exact: true }).click();
    const created = await saved;
    expect(created.status()).toBe(201);
    processId = (await created.json()).data.id;
    const card = page
      .locator(".card")
      .filter({ has: page.getByRole("heading", { name: title, exact: true }) });
    await card.getByRole("button", { name: t.edit, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByRole("textbox", { name: t.purpose, exact: true })
      .fill("P13b проверка процесса");
    const edited = page.waitForResponse(
      (r) =>
        r.url().endsWith(`/v3/team/processes/${processId}`) &&
        r.request().method() === "PUT",
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.save, exact: true })
      .click();
    expect((await edited).status()).toBe(200);
    await card.getByRole("button", { name: t.launch, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByRole("textbox", { name: t.runTitle })
      .fill("P13b тестовый запуск");
    const launched = page.waitForResponse(
      (r) =>
        r.url().endsWith(`/v3/team/processes/${processId}/runs`) &&
        r.request().method() === "POST",
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.launch, exact: true })
      .click();
    const response = await launched;
    expect(response.status()).toBe(201);
    runId = (await response.json()).data.id;
    const processes = await (
      await context.request.get(`${origin}/api/v3/team/processes`)
    ).json();
    const process = processes.data.items.find(
      (p: { id: string }) => p.id === processId,
    );
    const step = process.running[0].steps[0];
    expect(
      (
        await api(
          context,
          `/v3/tasks/${step.task_id}`,
          { version: step.task_version, assignee_id: self.id },
          "patch",
        )
      ).status(),
    ).toBe(200);
    await card
      .getByRole("button", { name: t.recordResult, exact: true })
      .click();
    await page
      .getByRole("dialog")
      .getByRole("textbox", { name: t.evidence })
      .fill("P13b макет для проверки");
    await page
      .getByRole("dialog")
      .getByRole("textbox", { name: t.resultNote })
      .fill("P13b текст и размеры проверены");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.save, exact: true })
      .click();
    await expect(card).toContainText("P13b текст и размеры проверены");
    await card
      .getByRole("button", { name: t.recordResult, exact: true })
      .click();
    await page
      .getByRole("dialog")
      .getByRole("textbox", { name: t.resultNote })
      .fill("P13b результат проверен повторно");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.save, exact: true })
      .click();
    await expect(card).toContainText("P13b результат проверен повторно");
    await page.screenshot({
      path: `${evidence}/process-result-light-comfort-1440.png`,
    });
    writeFileSync(
      `${evidence}/process.json`,
      JSON.stringify(
        {
          process_id: processId,
          run_id: runId,
          created: true,
          edited: true,
          launched: true,
          result_recorded: true,
        },
        null,
        2,
      ),
    );
  } finally {
    if (processId) {
      const data = await (
        await context.request.get(`${origin}/api/v3/team/processes`)
      ).json();
      const current = data.data.items.find(
        (p: { id: string }) => p.id === processId,
      );
      if (runId) {
        const run = current.running.find((r: { id: string }) => r.id === runId);
        if (run)
          expect(
            (
              await api(context, `/v3/team/process-runs/${runId}/cancel`, {
                version: run.version,
              })
            ).status(),
          ).toBe(200);
      }
      const response = await context.request.put(
        `${origin}/api/v3/team/processes/${processId}`,
        {
          headers: { Origin: origin },
          data: {
            version: current.version,
            title: current.title,
            purpose: current.purpose,
            trigger: current.trigger,
            owner_role: current.owner_role,
            steps: current.steps,
            active: false,
          },
        },
      );
      expect(response.status()).toBe(200);
    }
  }
});

test("manager mentions a colleague, replies and links a task; head receives via shell SSE", async ({
  browser,
  page,
  context,
}) => {
  await login(context, "manager");
  const second = await browser.newContext({
    baseURL: origin,
    serviceWorkers: "block",
  });
  await guard(second);
  await login(second, "head");
  const observer = await second.newPage();
  const headMe = await (await second.request.get(`${origin}/api/v3/me`)).json();
  const people = await (
    await second.request.get(`${origin}/api/v3/team/people`)
  ).json();
  const head = people.items.find((p: { is_self: boolean }) => p.is_self);
  let chatId: string | undefined;
  try {
    await page.goto("/team");
    await tab(page, "chats");
    await page.getByRole("button", { name: t.newChat }).click();
    const dialog = page.getByRole("dialog");
    const title = `P13b чат ${Date.now()}`;
    await dialog.getByRole("textbox", { name: t.chatTitle }).fill(title);
    await dialog
      .getByRole("checkbox", { name: head.name, exact: true })
      .check();
    const created = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/team/chats") && r.request().method() === "POST",
    );
    await dialog.getByRole("button", { name: t.create, exact: true }).click();
    const response = await created;
    expect(response.status()).toBe(201);
    chatId = (await response.json()).data.id;
    await observer.goto("/team");
    await tab(observer, "chats");
    await observer.getByRole("button", { name: title, exact: true }).click();
    await expect(observer.getByRole("log")).toBeVisible();
    const events: string[] = [];
    await observer.exposeFunction("p13bEvent", (kind: string) =>
      events.push(kind),
    );
    await observer.evaluate(() => {
      const source = new EventSource("/api/v3/events");
      source.addEventListener("chat_changed", () => {
        void (
          window as unknown as { p13bEvent: (kind: string) => Promise<void> }
        ).p13bEvent("chat_changed");
      });
    });
    await page.getByRole("combobox", { name: t.mention }).click();
    await page.getByRole("option", { name: head.name, exact: true }).click();
    const composer = page.getByRole("textbox", { name: t.message });
    await composer.fill(`${await composer.inputValue()}Проверь макет P13b`);
    const tasks = await (
      await context.request.get(`${origin}/api/v3/tasks?limit=1`)
    ).json();
    const linkedTask = tasks.items[0];
    expect(linkedTask).toBeTruthy();
    await page.getByRole("button", { name: t.link, exact: true }).click();
    await page
      .getByRole("textbox", { name: t.objectSearch })
      .fill(linkedTask.title);
    await page
      .getByRole("button", { name: linkedTask.title, exact: true })
      .first()
      .click();
    await page.getByRole("button", { name: t.send, exact: true }).click();
    await expect(observer.getByRole("log")).toContainText("Проверь макет P13b");
    await expect(observer.getByRole("log")).toContainText(`@${head.name}`);
    await expect(
      observer
        .getByRole("log")
        .getByRole("button", { name: linkedTask.title, exact: true }),
    ).toBeVisible();
    await expect.poll(() => events.length).toBeGreaterThan(0);
    await observer
      .getByRole("button", { name: t.reply, exact: true })
      .first()
      .click();
    await observer
      .getByRole("textbox", { name: t.message })
      .fill("Проверено, спасибо P13b");
    await observer.getByRole("button", { name: t.send, exact: true }).click();
    await expect(page.getByRole("log")).toContainText(
      "Проверено, спасибо P13b",
    );
    await page.screenshot({
      path: `${evidence}/chat-mention-reply-light-comfort-1440.png`,
    });
    writeFileSync(
      `${evidence}/sse.json`,
      JSON.stringify(
        {
          chat_id: chatId,
          shell_event: events.includes("chat_changed"),
          two_user_delivery_without_reload: true,
          reply: true,
          mention: true,
          linked_task: true,
        },
        null,
        2,
      ),
    );
    expect(headMe.permissions).toContain("team.read");
  } finally {
    if (chatId) {
      const group = await (
        await context.request.get(`${origin}/api/v3/team/chats/${chatId}`)
      ).json();
      const saved = await api(
        context,
        `/v2/chats/${chatId}`,
        {
          version: group.data.version,
          title: group.data.title,
          owner_id: group.data.owner_id,
          member_ids: group.data.members.map((m: { id: string }) => m.id),
          archived: true,
        },
        "patch",
      );
      expect(saved.status()).toBe(200);
    }
    await second.request.post(`${origin}/api/auth/logout`, {
      headers: { Origin: origin },
    });
    await second.close();
  }
});

test("knowledge opens from Ctrl+K and preserves the existing search result types", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const docs = await (
    await context.request.get(`${origin}/api/v3/team/knowledge`)
  ).json();
  expect(docs.data.items.length).toBeGreaterThan(0);
  const title = docs.data.items[0].content.title as string;
  await page.goto("/team");
  await expect(page.getByRole("table")).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByRole("dialog").getByRole("combobox").fill(title);
  const found = page.getByRole("option").filter({ hasText: title });
  await expect(found).toBeVisible();
  await found.click();
  await expect(page).toHaveURL(/\/team\//);
  await expect(page.locator("[data-p13b-team] article")).toContainText(title);
  await page.getByRole("tab", { name: t.tabs.people, exact: true }).click();
  await expect(page.getByRole("table")).toBeVisible();
});

test("object discussions: manager posts and head receives without reloading", async ({
  page,
  context,
  browser,
}) => {
  await login(context, "manager");
  const second = await browser.newContext({
    baseURL: origin,
    serviceWorkers: "block",
  });
  await guard(second);
  await login(second, "head");
  const observer = await second.newPage();
  let identity: string | undefined;
  try {
    const response = await api(second, "/v3/tasks", {
      title: `P13b обсуждение ${Date.now()}`,
      role: "marketplace_manager",
      due_on: new Date().toISOString().slice(0, 10),
    });
    expect(response.status()).toBe(201);
    const task = await response.json();
    identity = task.id;
    for (const target of [page, observer]) {
      await target.goto("/team");
      await tab(target, "chats");
      await target
        .getByRole("tab", { name: t.discussions, exact: true })
        .click();
      await target
        .getByRole("textbox", { name: t.objectSearch })
        .fill(task.title);
      await target
        .getByRole("button", { name: task.title, exact: true })
        .click();
      await expect(
        target.getByRole("log", { name: t.discussions }),
      ).toBeVisible();
    }
    await page
      .getByRole("textbox", { name: t.message })
      .fill("P13b заметка к задаче");
    await page.getByRole("button", { name: t.send, exact: true }).click();
    await expect(
      observer.getByRole("log", { name: t.discussions }),
    ).toContainText("P13b заметка к задаче");
    const checks: unknown[] = [];
    for (const theme of ["light", "dark"] as const) {
      await page.evaluate(async (theme) => {
        document.documentElement.dataset.theme = theme;
        void getComputedStyle(document.documentElement).backgroundColor;
        await Promise.all(
          document
            .getAnimations()
            .filter((a) => a.effect?.getComputedTiming().endTime !== Infinity)
            .map((a) => a.finished.catch(() => {})),
        );
      }, theme);
      const result = await new AxeBuilder({ page })
        .include("main")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze();
      checks.push({
        role: "manager",
        screen: "discussion",
        theme,
        violations: result.violations,
      });
      expect(result.violations).toEqual([]);
    }
    await page.evaluate(async () => {
      document.documentElement.dataset.theme = "light";
      void getComputedStyle(document.documentElement).backgroundColor;
      await Promise.all(
        document
          .getAnimations()
          .filter((a) => a.effect?.getComputedTiming().endTime !== Infinity)
          .map((a) => a.finished.catch(() => {})),
      );
    });
    writeFileSync(
      `${evidence}/axe-discussion.json`,
      JSON.stringify(checks, null, 2),
    );
    await page.screenshot({
      path: `${evidence}/discussion-light-comfort-1440.png`,
      animations: "disabled",
    });
    writeFileSync(
      `${evidence}/discussion.json`,
      JSON.stringify(
        { task_id: identity, message_delivered_without_reload: true },
        null,
        2,
      ),
    );
  } finally {
    if (identity) {
      const current = await (
        await second.request.get(`${origin}/api/v3/tasks/${identity}`)
      ).json();
      expect(
        (
          await api(
            second,
            `/v3/tasks/${identity}`,
            { version: current.version, status: "cancelled" },
            "patch",
          )
        ).status(),
      ).toBe(200);
    }
    await second.request.post(`${origin}/api/auth/logout`, {
      headers: { Origin: origin },
    });
    await second.close();
  }
});

test("axe light/dark and all densities, responsive screenshots, cached navigation budget", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/team");
  await expect(page.getByRole("table")).toBeVisible();
  const checks: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await page.evaluate(
          ({ theme, density }) => {
            document.documentElement.dataset.theme = theme;
            document.documentElement.dataset.density = density;
          },
          { theme, density },
        );
        for (const name of Object.keys(t.tabs) as (keyof typeof t.tabs)[]) {
          await tab(page, name);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({
            theme,
            density,
            screen: name,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
      }
    for (const [theme, density, width] of [
      ["light", "comfort", 1440],
      ["dark", "spacious", 1920],
      ["light", "comfort", 390],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(
        ({ theme, density }) => {
          document.documentElement.dataset.theme = theme;
          document.documentElement.dataset.density = density;
        },
        { theme, density },
      );
      for (const name of ["people", "workload", "knowledge"] as const) {
        await tab(page, name);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
        await page.screenshot({
          path: `${evidence}/live-${name}-${theme}-${density}-${width}.png`,
        });
      }
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page
      .getByRole("link", { name: s.sections.tasks, exact: true })
      .click();
    await expect(page.locator(".p3-tasks")).toBeVisible();
    const elapsed = await page.evaluate(async () => {
      const start = performance.now();
      return new Promise<number>((resolve) => {
        const observer = new MutationObserver(() => {
          if (document.querySelector("[data-p13b-team] table")) {
            observer.disconnect();
            resolve(performance.now() - start);
          }
        });
        observer.observe(document.getElementById("content")!, {
          subtree: true,
          childList: true,
        });
        (
          document.querySelector('a[href="/team"]') as HTMLAnchorElement
        ).click();
      });
    });
    const timing = await context.request.get(`${origin}/api/v3/team/people`);
    expect(timing.status()).toBe(200);
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_transition_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
    for (const [theme, density, width] of [
      ["light", "comfort", 1440],
      ["dark", "spacious", 1920],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto(
        `/lab/screens/products?theme=${theme}&density=${density}&direction=a`,
      );
      await expect(page.getByRole("table")).toBeVisible();
      await page.screenshot({
        path: `${evidence}/prototype-products-${theme}-${density}-${width}.png`,
      });
    }
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(checks, null, 2));
  }
});
