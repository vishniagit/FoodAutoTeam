// Interaction and computed-style acceptance on the isolated D11 API.
const { fixturePassword } = require('./fixture-password.cjs');
const {chromium} = require(process.env.PW);
const assert = require('node:assert/strict');
const fs = require('node:fs');
const base = 'http://127.0.0.1:13186';
assert.ok(process.env.TMPDIR?.startsWith('/tmp/codex-D11-'));
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox']});
  const results=[];
  try {
    for (const width of [1440,390]) for (const theme of ['light','dark']) for (const density of ['compact','comfort','spacious']) {
      const context = await browser.newContext({viewport:{width,height:960},deviceScaleFactor:2,reducedMotion:'no-preference',serviceWorkers:'block'});
      await context.addInitScript(()=>{
        window.EventSource=class extends EventTarget {
          constructor(){super();setTimeout(()=>this.dispatchEvent(new MessageEvent('ready',{data:'{}'})),50);}
          close(){}
        };
      });
      await context.route('**/*',async route=>{
        const req=route.request(),url=new URL(req.url());
        if(url.origin!==base)return route.abort();
        if(url.pathname==='/api/v3/me') {
          const response=await route.fetch(),body=await response.json();
          body.prefs={...body.prefs,theme,density,accent:'graphite',appearance_v6:true,reduced_motion:false,help_progress:{'shell-v1':'skipped','settings-v1':'skipped'},onboarding:{dismissed:true}};
          return route.fulfill({response,json:body});
        }
        if(!['GET','HEAD','OPTIONS'].includes(req.method()))return route.fulfill({json:{}});
        return route.continue();
      });
      assert.equal((await context.request.post(base+'/api/auth/local/login',{headers:{origin:base},data:{login:'d11-controls',password:fixturePassword()}})).status(),200);
      const page=await context.newPage();
      await page.goto(base+'/settings?tab=profile');
      const toggle=page.getByRole('switch').first();
      await toggle.waitFor();
      const computed=await page.evaluate(()=>{
        const root=getComputedStyle(document.documentElement), s=getComputedStyle(document.querySelector('.switch'));
        return {font:getComputedStyle(document.body).fontFamily,switch:[parseFloat(s.width),parseFloat(s.height)],separator:root.getPropertyValue('--separator-width').trim(),sizes:['caption','footnote','subhead','body','headline','title3','title2','title1','large-title'].map(name=>parseFloat(root.getPropertyValue(`--type-${name}-size`)))};
      });
      assert.match(computed.font,/^-apple-system, BlinkMacSystemFont/);
      assert.deepEqual(computed.switch,width===390?[51,31]:[38,22]);
      assert.equal(computed.separator,'0.5px');
      assert.deepEqual(computed.sizes,width===390?[12,13,15,17,17,20,22,28,34]:[11,12,13,14,14,17,20,24,28]);
      await toggle.focus();
      await page.keyboard.press('Space');
      await page.waitForTimeout(250);
      assert.equal(await toggle.getAttribute('aria-checked'),'true');
      const travel=await toggle.locator('.switch-thumb').evaluate(el=>new DOMMatrix(getComputedStyle(el).transform).m41);
      assert.equal(travel,width===390?20:16);
      // This profile switch controls reduced motion itself; restore it before
      // checking the normal-motion press behavior.
      await page.keyboard.press('Space');
      await page.waitForTimeout(250);
      assert.equal(await toggle.getAttribute('aria-checked'),'false');
      const button=page.locator('.ai-toggle').first();
      const press=async()=>{
        const r=await button.boundingBox();
        await page.mouse.move(r.x+r.width/2,r.y+r.height/2);await page.mouse.down();await page.waitForTimeout(250);
        const scale=await button.evaluate(el=>new DOMMatrix(getComputedStyle(el).transform).a);
        await page.mouse.move(0,0);await page.mouse.up();return scale;
      };
      assert.ok(Math.abs(await press()-.97)<.005,'normal motion has a spring press');
      await page.emulateMedia({reducedMotion:'reduce'});
      assert.equal(await press(),1,'reduced motion keeps geometry still');
      const field=page.locator('main .select:visible').first();
      await field.focus();
      assert.equal(await field.evaluate(el=>getComputedStyle(el).outlineWidth),'3px');
      assert.equal(await field.evaluate(el=>getComputedStyle(el).borderRadius),'10px');
      const value=field.locator('.select-value');
      if(await value.count()) {
        await value.evaluate(el=>{el.textContent='Длинное название выбранного представления с дополнительными условиями и пояснениями';el.style.maxWidth='160px';});
        const fits=await value.evaluate(el=>{
          const valueRect=el.getBoundingClientRect(),controlRect=el.closest('.select').getBoundingClientRect();
          return valueRect.top>=controlRect.top && valueRect.bottom<=controlRect.bottom;
        });
        assert.equal(fits,true,'a two-line Russian value stays inside the select');
      }
      await page.keyboard.press('Control+k');
      const dialog=page.getByRole('dialog',{name:'Поиск и команды'});
      await dialog.waitFor();
      await page.keyboard.press('Escape');
      assert.equal(await dialog.count(),0,'Escape closes the focus trap');
      await button.click();
      const panel=page.locator('.unified-panel.shell-side-panel');
      await panel.waitFor();
      assert.equal(await panel.evaluate(el=>getComputedStyle(el).borderRadius),width===390?'20px 20px 0px 0px':'20px');
      assert.match(await panel.evaluate(el=>getComputedStyle(el).backdropFilter),/blur\(20px\)/);
      await page.keyboard.press('Escape');
      results.push({width,theme,density,...computed,travel});
      await context.close();
    }
  }finally{await browser.close();fs.writeFileSync(process.env.TMPDIR+'/controls.json',JSON.stringify(results,null,2));}
  console.log(`PASS: ${results.length} combinations; typography, Retina separator, switch keyboard/travel, focus, press, reduced motion and dialog Escape`);
})().catch(error=>{console.error(error);process.exitCode=1;});
