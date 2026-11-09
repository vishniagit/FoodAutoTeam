// Native browser zoom in a disposable Chromium profile. No user's browser or extension profile is touched.
// Capture the compositor without a CSS-pixel clip at native zoom. The loopback fixture contains synthetic data only.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),packages=fs.readdirSync(path.join(root,'node_modules/.pnpm'));
const pkg=name=>path.join(root,'node_modules/.pnpm',packages.find(p=>p.startsWith(name+'@')),'node_modules',name);
process.env.LD_LIBRARY_PATH=[path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu'),path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu')].join(':');process.env.FONTCONFIG_FILE=path.join(root,'.tools/browser-libs/fonts.conf');
const {chromium}=require(pkg('playwright-core')),{pageOverflow}=require('./page-overflow.cjs');
const directory=path.join(root,'artifacts/visual-audit-20261109/implementation/native-zoom');fs.mkdirSync(directory,{recursive:true});
const profile=fs.mkdtempSync(path.join(directory,'profile-')),extension=path.join(profile,'test-extension');fs.mkdirSync(extension);
fs.writeFileSync(path.join(extension,'manifest.json'),JSON.stringify({manifest_version:3,name:'Owned preview zoom check',version:'1.0',host_permissions:['http://127.0.0.1/*'],background:{service_worker:'worker.js'}}));
fs.writeFileSync(path.join(extension,'worker.js'),'chrome.runtime.onInstalled.addListener(()=>{});');
const base='http://127.0.0.1:3131';
(async()=>{
 const context=await chromium.launchPersistentContext(profile,{executablePath:path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome'),headless:true,viewport:{width:1280,height:900},locale:'ru-RU',reducedMotion:'reduce',args:['--no-sandbox','--disable-dev-shm-usage','--disable-extensions-except='+extension,'--load-extension='+extension]});
 const results=[];
 try{
  const worker=context.serviceWorkers()[0]??await context.waitForEvent('serviceworker',{timeout:15000});
  const page=context.pages()[0]??await context.newPage();page.on('dialog',dialog=>dialog.accept());const login=await context.request.post(base+'/api/auth/local/login',{headers:{Origin:base},data:{login:'visual-admin',password:'Synthetic-visual-standard-2026'}});assert(login.ok());
  for(const theme of ['light','dark'])for(const zoom of [2,4])for(const href of ['/','/products','/finance/pnl/manual?month=2026-10','/tasks?create=1']){
   let failure,metrics,geometry,editing,violations=[];
   try{
    await page.goto(base+href,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>!!document.querySelector('main h1')&&!Array.from(document.querySelectorAll('main .fat-skeleton')).some(e=>e.getBoundingClientRect().height),undefined,{timeout:30000});
    const native=await worker.evaluate(async value=>{const tabs=await chrome.tabs.query({url:'http://127.0.0.1/*'}),tab=tabs.find(t=>t.url.startsWith('http://127.0.0.1:3131/'));if(!tab)throw Error('Owned preview tab missing');await chrome.tabs.setZoomSettings(tab.id,{mode:'automatic',scope:'per-tab'});await chrome.tabs.setZoom(tab.id,value);return chrome.tabs.getZoom(tab.id)},zoom);assert(Math.abs(native-zoom)<1e-8);
    await page.emulateMedia({colorScheme:theme});await page.evaluate(value=>{localStorage.setItem('fat-theme',value);document.documentElement.dataset.theme=value;window.dispatchEvent(new Event('fat-theme-change'))},theme);await page.evaluate(()=>document.fonts.ready);await page.waitForTimeout(600);
    metrics=await page.evaluate(()=>({width:innerWidth,dpr:devicePixelRatio,visualScale:visualViewport.scale}));assert(Math.abs(metrics.width-1280/zoom)<=1,JSON.stringify(metrics));assert(Math.abs(metrics.visualScale-1)<1e-8);
    if(href.includes('/pnl/manual')){const input=page.locator('input[id^="pnl-amount-"]:not([disabled])').first();await input.fill('201,01');await page.waitForTimeout(150);editing=await input.evaluate(element=>{const field=element.getBoundingClientRect(),nav=document.querySelector('.fat-mobile').getBoundingClientRect(),header=document.querySelector('.fat-topbar').getBoundingClientRect();return {top:field.top,bottom:field.bottom,navTop:nav.height?nav.top:innerHeight,headerBottom:header.bottom,value:element.value,focused:document.activeElement===element}});assert(editing.top>=editing.headerBottom&&editing.bottom<=editing.navTop,JSON.stringify(editing));assert.equal(editing.value,'201,01');assert(editing.focused)}
    geometry=await page.evaluate(pageOverflow);assert(geometry.S<=geometry.W+1,JSON.stringify(geometry));assert.deepEqual(geometry.out,[]);
    await page.addScriptTag({path:path.join(pkg('axe-core'),'axe.min.js')});violations=await page.evaluate(async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}});return r.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))});assert.deepEqual(violations,[]);
   }catch(error){failure=error.message}
   const screenshot=theme+'-'+Math.round(zoom*100)+'-'+href.replace(/[^a-z0-9]+/gi,'_')+'.png';await page.bringToFront();const cdp=await context.newCDPSession(page);const shot=await cdp.send('Page.captureScreenshot',{format:'png',fromSurface:true,captureBeyondViewport:false});fs.writeFileSync(path.join(directory,screenshot),Buffer.from(shot.data,'base64'));await cdp.detach();results.push({href,theme,zoom,metrics,editing,geometry,violations,failure,passed:!failure,screenshot});fs.writeFileSync(path.join(directory,'coverage.json'),JSON.stringify(results,null,2));
  }
  const failed=results.filter(r=>!r.passed);console.log(JSON.stringify({states:results.length,passed:results.length-failed.length,failed}));if(failed.length)process.exitCode=1;
 }finally{await context.close()}
})().catch(error=>{console.error(error.message);process.exitCode=1});
