// Run against a7-stand.py and Vite 13176. No external requests or mutations.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {chromium} from '@playwright/test';
const root = fileURLToPath(new URL('../../../', import.meta.url));
const base = process.env.A7_BASE || 'http://127.0.0.1:13176';
const out = path.join(root, 'docs/platform/reports/A7-shots');
const interval = '2026-08-01:2026-10-31';
const shots = [];
async function main() {
  fs.mkdirSync(out, {recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
  try {
    for (const role of ['head','manager']) for (const theme of ['light','dark']) {
      const context = await browser.newContext({viewport:{width:1440,height:1000},locale:'ru-RU',reducedMotion:'reduce',serviceWorkers:'block'});
      const page = await context.newPage();
      const insightRequests=[];
      page.on('request',request=>{const url=new URL(request.url());if(url.pathname.startsWith('/api/v3/insights')) insightRequests.push(url.pathname);});
      await page.route('**/*', async route => {
        const req=route.request(), url=new URL(req.url());
        if (url.origin !== base && !['data:','blob:'].includes(url.protocol)) return route.abort();
        if (['PATCH','PUT','DELETE','POST'].includes(req.method())) return route.fulfill({json:{}});
        if (url.pathname==='/api/v3/me') {
          const res=await route.fetch(); const body=await res.json();
          body.prefs={...body.prefs,theme,direction:'b',accent:'graphite',open_tabs:[],onboarding:{dismissed:true},help_progress:Object.fromEntries(['shell','home','products','tasks','sales','reports','tables','supply','finance','team','factory','editor','settings','feedback','autopilot','new-products','insights'].map(s=>[s+'-v1','skipped']))};
          return route.fulfill({response:res,json:body});
        }
        return route.continue();
      });
      const login=await context.request.post(base+'/api/auth/local/login',{headers:{origin:base},data:{login:'a7-'+role,password:'A7-fixture-only'}});
      assert.equal(login.status(),200);
      const go=async (url) => {await page.goto(base+url);await page.locator('main').waitFor();await page.waitForTimeout(1000);};
      const shot=async name => {
        const file=path.join(out,name+'.png');await page.screenshot({path:file});
        assert.ok(fs.statSync(file).size<=300*1024,name+' is over 300 KB');shots.push(name);
      };
      await go('/insights?tab=analyses&period='+interval+'&provider=wb');
      await page.locator('.analysis-card').first().waitFor({timeout:45000});
      const count=await page.locator('.analysis-card').count();
      assert.equal(count,role==='head'?10:5);
      assert.deepEqual([...new Set(insightRequests)],['/api/v3/insights/analyses']);
      assert.ok(await page.locator('.analysis-basis').first().innerText().then(s=>s.includes('WB')&&s.includes('01.08.2026')));
      if(role==='manager') assert.equal(await page.getByRole('link',{name:'Маржинальность по каналам',exact:true}).count(),0);
      await shot(`analyses-${role}-${theme}-1440`);
      assert.equal(await page.locator('.analysis-grid').evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length),3);
      await page.setViewportSize({width:900,height:1000});
      assert.equal(await page.locator('.analysis-grid').evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length),2);
      await page.setViewportSize({width:390,height:844});
      await shot(`analyses-${role}-${theme}-390`);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await page.setViewportSize({width:1440,height:1000});
      await page.keyboard.press('Escape');
      if(role==='head'&&theme==='light') {
        await page.getByRole('link',{name:'ABC/XYZ',exact:true}).click();
        await page.locator('.analysis-matrix button').first().waitFor();
        assert.ok(page.url().includes('provider=wb'));
        assert.ok(page.url().includes('2026-08-01'));
        await page.locator('.analysis-matrix button').first().click();
        assert.equal(await page.locator('.analysis-matrix button').first().getAttribute('aria-pressed'),'true');
        await shot('abc-head-light-1440');
        await go('/sales?tab=elasticity&period='+interval+'&provider=wb');
        await page.getByText('Корреляция, а не доказательство',{exact:false}).first().waitFor();
        await shot('elasticity-head-light-1440');
        await go('/supply?tab=turnover&period='+interval+'&provider=wb');
        await page.getByText('Деньги в остатке',{exact:true}).first().waitFor();
        await shot('turnover-head-light-1440');
        await go('/sales?tab=ads&period='+interval+'&provider=wb');
        await page.getByText('ROMI, %',{exact:true}).first().waitFor();
        await page.getByRole('button',{name:'Не окупается',exact:true}).click();
        assert.equal(await page.getByRole('button',{name:'Не окупается',exact:true}).getAttribute('aria-pressed'),'true');
        await shot('ads-head-light-1440');
        for(const url of ['/sales?tab=trends','/sales?tab=funnel','/supply?tab=replenishment&ending=1','/finance?tab=unit&group=provider','/feedback?tab=insights','/sales?tab=prices&priceTab=competition']) {
          await go(url+'&period='+interval+'&provider=wb');
          assert.ok((await page.locator('main').innerText()).length>30,url);
        }
      }
      if(role==='head') {
        await go('/home');await page.locator('.analysis-card').first().waitFor();
        assert.equal(await page.locator('.analysis-card').count(),3);
        await page.setViewportSize({width:390,height:844});await shot(`home-head-${theme}-390`);
      }
      await context.close();
    }
    assert.ok(shots.length<=16);
    console.log(JSON.stringify({checks:'cards, ACL, destinations, matrix selection, ROMI filter, full analyses, home, mobile overflow',screenshots:shots.length},null,2));
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
