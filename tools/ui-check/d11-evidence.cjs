// Local D11 fixture only. Captures eight surfaces at both widths and themes.
const { fixturePassword } = require('./fixture-password.cjs');
const { chromium } = require(process.env.PW);
const fs = require('node:fs');
const assert = require('node:assert/strict');
const base = 'http://127.0.0.1:13186';
const directory = process.env.TMPDIR;
assert.ok(directory?.startsWith('/tmp/codex-D11-'));
const phase = process.env.PHASE || 'after';
assert.ok(['before', 'after'].includes(phase));
fs.mkdirSync(`${directory}/${phase}`, {recursive:true});
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CH, args:['--no-sandbox','--disable-dev-shm-usage']});
  const results = [];
  try {
    for (const width of [1440, 390]) for (const theme of ['light', 'dark']) {
      const context = await browser.newContext({viewport:{width,height:960}, locale:'ru-RU', reducedMotion:'reduce', serviceWorkers:'block'});
      // A stable local ready event avoids reconnect toasts in the visual fixture.
      await context.addInitScript(()=>{
        window.EventSource=class extends EventTarget {
          constructor(){super();setTimeout(()=>this.dispatchEvent(new MessageEvent('ready',{data:'{}'})),50);}
          close(){}
        };
      });
      await context.route('**/*', async route => {
        const request = route.request(), url = new URL(request.url());
        if (url.origin !== base) return route.abort();
        if (url.pathname === '/api/v3/events') return route.fulfill({contentType:'text/event-stream',body:': fixture\n\n'});
        if (url.pathname === '/api/v3/me') {
          const response = await route.fetch();
          const body = await response.json();
          body.prefs = {...body.prefs, theme, accent:'graphite', density:'comfort', reduced_motion:true, open_tabs:[], help_progress:Object.fromEntries(['shell','home','tasks','products','sales','finance','settings'].map(s=>[s+'-v1','skipped'])), onboarding:{dismissed:true}};
          return route.fulfill({response,json:body});
        }
        if (!['GET','HEAD','OPTIONS'].includes(request.method()) && !['/api/v3/reports/query','/api/v3/reports/chart-guidance'].includes(url.pathname)) return route.fulfill({json:{}});
        return route.continue();
      });
      const login = await context.request.post(base+'/api/auth/local/login', {headers:{origin:base},data:{login:'d11-shots',password:fixturePassword()}});
      assert.equal(login.status(),200);
      const page = await context.newPage();
      for (const [screen,route] of Object.entries({home:'/home',tasks:'/tasks?view=all',products:'/products',sales:'/sales?tab=overview',finance:'/finance',settings:'/settings?tab=profile',dialog:'/tasks?view=all',menu:'/tasks?view=all'})) {
        if (process.env.SCREENS && !process.env.SCREENS.split(',').includes(screen)) continue;
        console.log(`${phase}: ${screen}/${width}/${theme}`);
        await page.goto(base+route);
        await page.locator('main').waitFor();
        await page.locator('main h1:visible').first().waitFor();
        await page.waitForTimeout(1800);
        if (screen === 'dialog') {
          await page.getByRole('button',{name:'Создать задачу',exact:true}).click();
          await page.getByRole('dialog',{name:'Создать задачу',exact:true}).waitFor();
          await page.locator('.dialog .skeleton,.dialog [aria-busy="true"]').first().waitFor({state:'hidden',timeout:15000});
        }
        if (screen === 'menu') {
          await page.locator('.p31-status:visible').first().click({button:'right'});
          await page.locator('.p31-status-menu').waitFor();
        }
        if (screen === 'sales') await page.locator('.chart-figure').first().scrollIntoViewIfNeeded();
        await page.screenshot({path:`${directory}/${phase}/${screen}-${width}-${theme}.png`,animations:'disabled'});
        const geometry = await page.evaluate(() => {
          const css = selector => { const el=[...document.querySelectorAll(selector)].find(e=>e.checkVisibility());if(!el)return null;const s=getComputedStyle(el);return {size:s.fontSize,weight:s.fontWeight,radius:s.borderRadius,height:s.height,background:s.backgroundColor,backdrop:s.backdropFilter};};
          return {overflow:document.documentElement.scrollWidth>innerWidth, body:css('body'),heading:css('main h1'),button:css('.button.size-default'),card:css('.card'),dialog:css('.dialog'),menu:css('.p31-status-menu')};
        });
        if (phase === 'before') results.push({screen,width,theme,geometry});
        if (phase === 'after') {
          assert.equal(geometry.overflow,false,`${screen}/${width}/${theme}: horizontal overflow`);
          assert.equal(geometry.body.size,width===390?'17px':'14px');
          assert.equal(geometry.heading.size,width===390?'34px':'28px');
          if (geometry.dialog) assert.equal(geometry.dialog.radius,width===390?'20px 20px 0px 0px':'20px');
          if (geometry.menu) assert.equal(geometry.menu.radius,'12px');
          if (process.env.AXE) {
            await page.addScriptTag({path:process.env.AXE});
            const violations = await page.evaluate(async()=> (await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)})));
            results.push({screen,width,theme,geometry,violations});
          } else results.push({screen,width,theme,geometry});
        }
      }
      await context.close();
    }
  } finally {await browser.close();fs.writeFileSync(`${directory}/${phase}-evidence.json`,JSON.stringify(results,null,2));}
  console.log(`${phase}: captured ${results.length} states; ${results.reduce((n,r)=>n+(r.violations?.length||0),0)} axe violations`);
})().catch(error=>{console.error(error);process.exitCode=1;});
