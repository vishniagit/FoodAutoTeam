import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { buttonTextOverflow } =
  require("../../../tools/ui-check/button-text.cjs") as {
    buttonTextOverflow: () => {
      text: string;
      width: number;
      content: number;
    }[];
  };
const work = process.env.F6A_WORK_DIR || "/tmp/codex-F6a-work";
const evidence = process.env.F6A_EVIDENCE_DIR || `${work}/after`;
mkdirSync(evidence, { recursive: true });
const paths = [
  "home",
  "tasks",
  "products",
  "sales",
  "feedback",
  "finance",
  "supply",
  "tables",
  "reports",
  "factory",
  "editor",
  "new-products",
  "team",
  "autopilot",
  "settings",
];
async function login(
  context: BrowserContext,
  role: string,
  display: { theme: string; density: string },
) {
  await context.addInitScript(() => {
    Object.defineProperty(window, "EventSource", {value: class extends EventTarget {
      onerror = null; readyState = 1;
      constructor() {super();setTimeout(()=>this.dispatchEvent(new Event("ready")),0);}
      close() {this.readyState=2;}
    }, configurable:true});
  });
  if (process.env.F6A_AUTH_STATE) {
    const sessions=JSON.parse(readFileSync(process.env.F6A_AUTH_STATE,"utf8")) as Record<string, Awaited<ReturnType<BrowserContext["cookies"]>>>;
    await context.addCookies(sessions[role]);
  } else {
  const line = readFileSync(
    "/home/vishnia/Foodautoteam-stand/accounts.env",
    "utf8",
  )
    .split("\n")
    .find((line) => line.startsWith(`STAND_${role.toUpperCase()}_PASSWORD=`));
  if (!line) throw new Error("Stand credential missing");
  const password = line
    .slice(line.indexOf("=") + 1)
    .replace(/^["']|["']$/g, "");
  const response = await context.request.post(
    "http://127.0.0.1:13110/api/auth/local/login",
    {
      headers: { Origin: "http://127.0.0.1:13110" },
      data: { login: `stand-${role}`, password },
    },
  );
  expect(response.status()).toBe(200);
  }
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (
      !["127.0.0.1", "localhost"].includes(url.hostname) &&
      !["data:", "blob:"].includes(url.protocol)
    )
      return route.abort();
    if (url.pathname === "/api/v3/events") return route.abort();
    if (url.pathname === "/api/v3/me") {
      const response = await route.fetch();
      const me = await response.json();
      me.prefs = {
        ...me.prefs,
        ...display,
        open_tabs: [],
        screen_layouts: {},
        reduced_motion: true,
        help_progress: { ...me.prefs.help_progress, "shell-v1": "skipped", ...Object.fromEntries(paths.map(path => [`${path}-v1`, "skipped"])) },
      };
      return route.fulfill({ response, json: me });
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(route.request().method())) {
      if (url.pathname === "/api/v3/me/prefs")
        return route.fulfill({ json: {} });
      return route.abort();
    }
    return route.continue();
  });
}
async function open(page: Page, path: string) {
  await page.goto(`/${path}`, { waitUntil: "domcontentloaded" });
  await expect(page.locator(".live-shell")).toBeVisible();
  await page.waitForTimeout(700);
  await page.evaluate(async () => {await Promise.race([document.fonts.ready, new Promise(resolve => setTimeout(resolve, 1000))]);});
}
test("all sections: real stand, forced themes, three densities, phone and landscape", async ({
  browser,
}) => {
  const results: unknown[] = [];
  for (const density of (process.env.F6A_FAST ? ["comfort"] : ["comfort", "compact", "spacious"]))
    for (const theme of (process.env.F6A_FAST ? ["light"] : ["light", "dark"])) {
      const context = await browser.newContext({
        viewport: { width: 1440, height: 900 },
        locale: "ru-RU",
        timezoneId: "Europe/Moscow",
      });
      await login(context, "head", { theme, density });
      const page = await context.newPage();
      for (const path of paths) {
        console.log(`UI ${density} ${theme} ${path}`);
        await open(page, path);
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        expect(await page.getByRole("heading",{level:1}).count(),path).toBe(1);
        if(path==="home")expect(await page.locator(".day-hero").count()).toBe(0);
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
          path,
        ).toBe(true);
        const sidebar = await page.locator(".sidebar nav").evaluate(nav => ({height:nav.clientHeight,content:nav.scrollHeight}));
        const buttons = await page.evaluate(buttonTextOverflow);
        const readable = (await page.locator("main").innerText()).match(/[a-z]+_[a-z_]+|\b[\da-f]{8}-[\da-f]{4}-[\da-f-]{20,}\b/gi) || [];
        const axe = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
          .analyze();
        results.push({
          path,
          theme,
          density,
          width: 1440,
          sidebar,
          buttons,
          readable,
          violations: axe.violations.map((v) => ({
            id: v.id,
            nodes: v.nodes.map((n) => n.target),
          })),
        });
        writeFileSync(`${evidence}/ui-check.json`, JSON.stringify(results, null, 2));
        if (density === "comfort") {
          await page.screenshot({
            path: `${evidence}/head-${path}-1440-${theme}.png`,
          });
          await page.setViewportSize({ width: 390, height: 900 });
          await page.waitForTimeout(100);
          await page.screenshot({
            path: `${evidence}/head-${path}-390-${theme}.png`,
          });
          const mobile = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
            .analyze();
          results.push({
            path,
            theme,
            density,
            width: 390,
            buttons: await page.evaluate(buttonTextOverflow),
            violations: mobile.violations.map((v) => ({
              id: v.id,
              nodes: v.nodes.map((n) => n.target),
            })),
            overflow: await page.evaluate(
              () => document.documentElement.scrollWidth > innerWidth + 1,
            ),
          });
          await page.setViewportSize({ width: 1440, height: 900 });
        }
      }
      console.log(`Closing ${density} ${theme}`);
      await context.close();
    }
  const context = await browser.newContext({
    viewport: { width: 844, height: 390 },
    hasTouch: true,
    locale: "ru-RU",
  });
  await login(context, "head", { theme: "dark", density: "comfort" });
  const page = await context.newPage();
  for (const path of paths) {
    console.log(`Landscape ${path}`);
    await open(page, path);
    expect(await page.locator(".mobile-menu").isVisible(), path).toBe(true);
    results.push({
      path,
      width: 844,
      height: 390,
      buttons: await page.evaluate(buttonTextOverflow),
      overflow: await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      ),
    });
  }
  await context.close();
  writeFileSync(`${evidence}/ui-check.json`, JSON.stringify(results, null, 2));
  expect(
    results.flatMap(
      (row) => (row as { violations?: unknown[] }).violations || [],
    ),
  ).toEqual([]);
  expect(results.some(row => {const sidebar=(row as {sidebar?:{height:number;content:number}}).sidebar;return sidebar && sidebar.content > sidebar.height+1;})).toBe(false);
  expect(results.flatMap(row => (row as {readable?: string[]}).readable || [])).toEqual([]);
  expect(
    results.flatMap((row) => (row as { buttons?: unknown[] }).buttons || []),
  ).toEqual([]);
  expect(results.some((row) => (row as { overflow?: boolean }).overflow)).toBe(
    false,
  );
});
test("role launchers, queues, exact attention, filter sheet and focus return", async ({
  browser,
}) => {
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      locale: role === "manager" ? "en-US" : "ru-RU",
    });
    await login(context, role, { theme: "light", density: "comfort" });
    const page = await context.newPage();
    await open(page, "home");
    expect(await page.locator(".p3-content-card").count()).toBeLessThanOrEqual(
      5,
    );
    expect(await page.locator(".kpi-link[href]").count()).toBeGreaterThan(0);
    const sources = await page.locator(".p3-task-row").allInnerTexts();
    expect(sources.join(" ")).not.toMatch(
      /[a-z]+_[a-z_]+|[\da-f]{8}-[\da-f]{4}-[\da-f-]{20,}/i,
    );
    if (role === "head") {
      await open(page, "products?attention=no_cost");
      await expect(page.locator(".p4-grid")).toBeVisible();
    }
    if (role !== "head") {
      await open(page, "factory?tab=queue");
      await expect(
        page.getByRole("heading", { name: "Фабрика карточек", exact: true }),
      ).toBeVisible();
      await expect(
        page.getByRole("columnheader", { name: "Исполнитель" }),
      ).toBeVisible();
    }
    if(role === "designer") {
      await open(page,"factory?tab=queue&source=attention&design=true");
      const row=page.getByRole("row").filter({has:page.getByRole("cell",{name:"Ждёт фото",exact:true})}).filter({has:page.getByRole("button",{name:"Открыть в фабрике",exact:true})}).first();
      await row.getByRole("button",{name:"Открыть в фабрике",exact:true}).click();
      await expect(page.locator('.factory-steps [aria-current="step"]')).toContainText(/Фото/);
    }
    await open(page, "editor");
    await expect(
      page.getByRole("heading", { name: "Последние проекты" }),
    ).toBeVisible();
    expect(await page.locator(".p24-drop").count()).toBe(0);
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, "products");
    const filters = page.getByRole("button", { name: /^Фильтры \(/ }).first();
    await filters.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(filters).toBeFocused();
    const product = page.locator(".product-cell").first();
    await product.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    expect((await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21aa","wcag22aa"]).analyze()).violations).toEqual([]);
    await page.keyboard.press("Escape");
    await expect(product).toBeFocused();
    const search = page
      .getByRole("button", { name: "Поиск и команды", exact: true })
      .first();
    await search.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(search).toBeFocused();
    await page.locator(".notification-trigger").click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect(page.locator(".notification-panel .panel-scroll")).toHaveAttribute("tabindex","0");
    expect((await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21aa","wcag22aa"]).analyze()).violations).toEqual([]);
    await page.keyboard.press("Escape");
    if (role === "manager") {
      await open(page, "feedback");
      await page.getByRole("button",{name:/^Фильтры \(/}).click();
      const since=page.getByRole("textbox",{name:"С даты",exact:true});
      await expect(since).toHaveAttribute("type","text");
      await since.fill("01.10.2026");
      await expect(since).toHaveValue("01.10.2026");
      expect((await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21aa","wcag22aa"]).analyze()).violations).toEqual([]);
    }
    await context.close();
  }
});

// Measure inside the browser so protocol latency is excluded. Both destinations
// have been visited; this checks the existing ScreenCache contract.
test("cached section navigation stays below 200 ms", async ({browser}) => {
  const context=await browser.newContext({viewport:{width:1440,height:900},locale:"ru-RU"});
  await login(context,"head",{theme:"light",density:"comfort"});
  const page=await context.newPage();
  await open(page,"home");
  const samples: {path:string;ms:number}[]=[];
  for (const [index,path] of ["products","home","products","home","products","home"].entries()) {
    const ms=await page.evaluate(path=>new Promise<number>((resolve,reject)=>{
      const link=document.querySelector<HTMLAnchorElement>(`.sidebar nav a[href="/${path}"]`);
      if(!link){reject(new Error(`Missing navigation: ${path}`));return;}
      const started=performance.now();
      const check=()=>{if(location.pathname===`/${path}` && document.querySelector(".p23-route:not([hidden]) h1")?.textContent===(path==="products"?"Товары":"Мой день")) resolve(performance.now()-started);else requestAnimationFrame(check);};
      link.click();requestAnimationFrame(check);
    }),path);
    if(index>1)samples.push({path,ms});
    await page.waitForTimeout(250);
  }
  writeFileSync(`${evidence}/navigation.json`,JSON.stringify(samples,null,2));
  expect(Math.max(...samples.map(sample=>sample.ms))).toBeLessThan(200);
  await open(page,"finance?tab=unit&month=2026-10");
  await page.locator('.sidebar nav a[href="/products"]').click();
  await expect(page.locator('.sidebar nav a[href="/products"]')).toHaveAttribute("aria-current","page");
  await page.locator('.sidebar nav a[href="/finance"]').click();
  await expect(page.getByRole("tab",{name:/Юнит/,selected:true})).toBeVisible();
  await context.close();
});

test("queue columns and reply journal stay usable in both themes",async({browser})=>{
 const results: unknown[]=[];
 for(const role of ["head","manager","designer"])for(const theme of ["light","dark"]){
  const context=await browser.newContext({viewport:{width:1440,height:900},locale:"ru-RU"});
  await login(context,role,{theme,density:"comfort"});
  const page=await context.newPage();
  for(const path of role==="head"?["factory-queue","feedback-actions"]:["factory-queue"]){
   await open(page,path==="factory-queue"?"factory?tab=queue":"feedback");
   for(const width of role==="head"?[1440,390,1920]:[1440,390]){
    await page.setViewportSize({width,height:900});await page.waitForTimeout(150);
    const panel=path==="factory-queue"?page.locator(".table-scroll:has(.factory-queue-product)"):page.locator(".p11-actions");
    if(path==="feedback-actions"){
      await panel.scrollIntoViewIfNeeded();
      if(width===390){expect(await panel.getByRole("table").count()).toBe(0);await expect(panel.getByRole("listitem").first()).toBeVisible();}
    }
    if(path==="factory-queue"&&width>=1440){
      const box=await panel.boundingBox();
      for(const name of ["Исполнитель","Действия"]){
        const cell=await panel.getByRole("columnheader",{name,exact:true}).boundingBox();
        expect(cell!.x+cell!.width).toBeLessThanOrEqual(box!.x+box!.width+1);
      }
      const action=await panel.getByRole("button",{name:"Открыть в фабрике",exact:true}).first().boundingBox();
      expect(action!.x+action!.width).toBeLessThanOrEqual(box!.x+box!.width+1);
    }
    const axe=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21aa","wcag22aa"]).analyze();
    const buttons=await page.evaluate(buttonTextOverflow);
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
    const readable=path==="feedback-actions"?(await panel.innerText()).match(/[a-z]+_[a-z_]+|\b[\da-f]{8}-[\da-f]{4}-[\da-f-]{20,}\b/gi)||[]:[];
    results.push({role,theme,path,width,violations:axe.violations.map(v=>v.id),buttons,overflow,readable});
    writeFileSync(`${evidence}/extra-ui-check.json`,JSON.stringify(results,null,2));
    expect(axe.violations).toEqual([]);expect(buttons).toEqual([]);expect(overflow).toBe(false);expect(readable).toEqual([]);
    await page.screenshot({path:`${evidence}/${role}-${path}-${width}-${theme}.png`});
   }
  }
  await context.close();
 }
});
