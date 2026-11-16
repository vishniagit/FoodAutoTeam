import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
const base = "http://127.0.0.1:13192";
const accounts = Object.fromEntries(readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env","utf8").split("\n").filter(line=>line.includes("=")).map(line=>{const at=line.indexOf("=");return [line.slice(0,at),line.slice(at+1).replace(/^["']|["']$/g,"")];}));
const coverage: {role:string;path:string;tables:string[]}[]=[];
for (const role of ["head","manager","designer"]) test(`${role}: personal table views, live screens, overflow and accessibility`,async({context,page})=>{
  page.setDefaultTimeout(15_000);
  await context.route("**/*",async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.hostname!=="127.0.0.1")return route.abort();
    if(["POST","DELETE","PATCH"].includes(req.method()) && !["/api/auth/local/login","/api/auth/logout","/api/v3/reports/query","/api/v3/finance/export"].includes(url.pathname))return route.fulfill({status:409,json:{detail:"Read-only D1 browser verification"}});
    if(req.method()==="PUT" && url.pathname!=="/api/v3/me/prefs")return route.fulfill({status:409,json:{}});
    if(url.pathname==="/api/v3/me" && req.method()==="GET"){
      const response=await route.fetch(),body=await response.json();
      body.prefs={...body.prefs,open_tabs:[],help_progress:Object.fromEntries(["shell","home","products","tasks","sales","reports","tables","supply","finance","feedback","insights","autopilot"].map(s=>[s+"-v1","skipped"]))};
      return route.fulfill({response,json:body});
    }
    return route.continue();
  });
  const login=await context.request.post(base+"/api/auth/local/login",{headers:{Origin:base},data:{login:`stand-${role}`,password:accounts[`STAND_${role.toUpperCase()}_PASSWORD`]}});
  expect(login.status()).toBe(200);
  const me=await (await context.request.get(base+"/api/v3/me")).json();
  const original=me.prefs;
  writeFileSync(`/tmp/codex-D1-work/${role}-original-prefs.json`,JSON.stringify(original),{mode:0o600});
  const restore=()=>context.request.put(base+"/api/v3/me/prefs",{headers:{Origin:base},data:original});
  try {
    // All writes below concern only the caller's personal preferences on the stand.
    const reset=await context.request.put(base+"/api/v3/me/prefs",{headers:{Origin:base},data:{...original,tables:{}}});expect(reset.status()).toBe(200);
    const listing=await (await context.request.get(base+"/api/v3/products?limit=1")).json();
    const sku=listing.items?.[0]?.id;
    const routes=["/products","/products?tab=matching","/products?tab=documents","/supply?tab=replenishment","/supply?tab=suppliers","/supply?tab=orders","/supply?tab=conditions","/feedback?tab=insights","/feedback","/insights","/finance","/tables","/autopilot"];
    if(sku)routes.push(...["sales","stock","documents","overview"].map(tab=>`/products/${sku}?tab=${tab}`));
    for(const path of routes){
      await page.goto(base+path);await page.locator("main").waitFor();
      await expect(page.locator("main .skeleton")).toHaveCount(0,{timeout:30000});
      const tables=page.locator('[data-table-id]:visible');
      const ids=await tables.evaluateAll(nodes=>nodes.map(node=>node.getAttribute("data-table-id")!));
      coverage.push({role,path,tables:ids});
      for(const table of await tables.all()){
        const button=table.getByRole("button",{name:"Вид таблицы",exact:true});await button.click();
        await expect(page.getByRole("dialog",{name:"Вид таблицы"})).toBeVisible();
        await page.keyboard.press("Escape");await expect(button).toBeFocused();
      }
      if(path==="/insights" && await page.locator(".insight-product-open:visible").count()) {
        await page.locator(".insight-product-open:visible").first().click();
        const factors=page.locator('[data-table-id="insights.factors"]:visible');await expect(factors).toBeVisible({timeout:30000});
        const button=factors.getByRole("button",{name:"Вид таблицы",exact:true});await button.click();
        await expect(page.getByRole("dialog",{name:"Вид таблицы",exact:true})).toBeVisible();
        await page.keyboard.press("Escape");await expect(button).toBeFocused();
        coverage.push({role,path:"/insights#details",tables:["insights.factors"]});
        await page.keyboard.press("Escape");
      }
    }
    await page.goto(base+"/products");const registry=page.locator('[data-table-id="products.registry"]');await expect(registry).toBeVisible();
    const productName=await registry.locator(".product-cell > span > strong").first().textContent();
    await registry.getByRole("textbox").fill(productName!.slice(0,12));await expect(registry.locator("tbody tr:not([aria-hidden])").first()).toContainText(productName!);await registry.getByRole("textbox").fill("");
    await registry.getByRole("button",{name:"Вид таблицы"}).click();const dialog=page.getByRole("dialog",{name:"Вид таблицы"});
    const checkbox=dialog.getByRole("checkbox",{checked:true}).nth(1);const label=await checkbox.getAttribute("aria-label");expect(label).toBeTruthy();await checkbox.click();
    await page.keyboard.press("Escape");
    await page.waitForResponse(r=>r.url().endsWith("/v3/me/prefs") && r.request().method()==="PUT" && r.status()===200);
    await page.reload();await expect(registry).toBeVisible();await registry.getByRole("button",{name:"Вид таблицы"}).click();
    await expect(page.getByRole("dialog").getByRole("checkbox",{name:label!,exact:true})).not.toBeChecked();
    await page.getByRole("button",{name:"Сбросить к стандарту"}).click();await page.keyboard.press("Escape");await page.waitForTimeout(1000);
    for(const theme of ["light","dark"])for(const density of ["compact","comfort","spacious"]){
      await page.evaluate(({theme,density})=>Object.assign(document.documentElement.dataset,{theme,density}),{theme,density});
      await registry.getByRole("button",{name:"Вид таблицы"}).click();
      await expect(page.getByRole("dialog")).toHaveCSS("opacity","1");
      const results=await new AxeBuilder({page}).include('[role="dialog"]').withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze();expect(results.violations).toEqual([]);
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
    }
    await page.setViewportSize({width:390,height:1000});
    await registry.getByRole("button",{name:"Вид таблицы"}).click();
    const bounds=await page.getByRole("dialog").boundingBox();expect(bounds!.x).toBeGreaterThanOrEqual(0);expect(bounds!.x+bounds!.width).toBeLessThanOrEqual(391);
    await page.keyboard.press("Escape");
    if(role === "head") {
      await page.setViewportSize({width:1440,height:1000});await page.goto(base+"/finance");
      const pnl=page.locator('[data-table-id="finance.pnl.1"]:visible');await expect(pnl).toBeVisible();
      await pnl.getByRole("button",{name:"Вид таблицы"}).click();
      const view=page.getByRole("dialog"),checks=view.locator("fieldset").getByRole("checkbox");
      const second=await checks.nth(1).getAttribute("aria-label");
      for(let i=2;i<await checks.count();i++)if(await checks.nth(i).isChecked())await checks.nth(i).click();
      await view.getByRole("button",{name:second!,exact:true}).press("Alt+ArrowUp");
      await page.keyboard.press("Escape");
      const headers=await pnl.locator("thead th").evaluateAll(nodes=>nodes.map(n=>n.textContent!.trim()));
      await page.locator('.p6-finance:visible').getByRole("button",{name:"Другие действия",exact:true}).click();
      const download=page.waitForEvent("download");await page.getByRole("button",{name:"Скачать XLSX",exact:true}).click();
      await (await download).saveAs("/tmp/codex-D1-work/live-pnl.xlsx");
      writeFileSync("/tmp/codex-D1-work/live-pnl-headers.json",JSON.stringify(headers));
    }
    if(me.permissions.includes("procurement.read"))for(const width of [1440,1920,390])for(const theme of ["light","dark"]){
      await page.setViewportSize({width,height:1000});await page.goto(base+"/supply?tab=replenishment");
      const table=page.locator('[data-table-id="supply.replenishment"]');await expect(table).toBeVisible();await table.scrollIntoViewIfNeeded();
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
      if(width>=1440)expect(await table.locator(".table-scroll").evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
      if(role==="head") {
        await page.screenshot({path:`../../docs/platform/reports/D1-evidence/after-replenishment-${width}-${theme}.png`});
        if(width===1440) {
          await table.getByRole("button",{name:"Вид таблицы",exact:true}).click();
          await expect(page.getByRole("dialog")).toHaveCSS("opacity","1");
          await page.screenshot({path:`../../docs/platform/reports/D1-evidence/table-view-1440-${theme}.png`});
          await page.keyboard.press("Escape");
        }
      }
    }
  } finally {expect((await restore()).status()).toBe(200);await context.request.post(base+"/api/auth/logout",{headers:{Origin:base}});writeFileSync("/tmp/codex-D1-work/browser-coverage.json",JSON.stringify(coverage,null,2));}
});
