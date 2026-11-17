// Capture Q9 review frames against q9-stand.py only; never use a live origin.
const {chromium}=require(process.env.PW);
const fs=require('node:fs');
const path=require('node:path');
const BASE='http://127.0.0.1:13182';
const OUT=path.join(__dirname,'../../docs/platform/reports/Q9-shots');
const shots=[
 ...['light','dark'].flatMap(theme=>[
  ['products','/products','head',theme,1440],
  ['tasks','/tasks','head',theme,1440],
  ['fields','/settings?tab=fields','head',theme,1440],
  ['expenses','/finance?tab=expenses','head',theme,1440],
  ['supply','/supply','head',theme,1440],
 ]),
 ['products','/products','manager','dark',390],
 ['tasks','/tasks','manager','light',390],
 ['fields','/settings?tab=fields','manager','light',390],
 ['supplier','/supply?tab=suppliers&selected=q9-supplier','head','light',1440],
];
(async()=>{
 fs.mkdirSync(OUT,{recursive:true});
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-dev-shm-usage']});
 const sessions=new Map(),results=[];
 try {
  for(const [name,route,role,theme,width] of shots){
   const context=await browser.newContext({viewport:{width,height:900},locale:'ru-RU',serviceWorkers:'block',reducedMotion:'reduce'});
   if(sessions.has(role))await context.addCookies(sessions.get(role));
   else{
    const login=await context.request.post(BASE+'/api/auth/local/login',{headers:{origin:BASE},data:{login:'q9-'+role,password:'Q9-fixture-only'}});
    if(!login.ok())throw Error('Fixture login failed');sessions.set(role,await context.cookies());
   }
   const page=await context.newPage();
   await page.route('**/*',r=>{const u=new URL(r.request().url());return ['127.0.0.1','localhost'].includes(u.hostname)||['data:','blob:'].includes(u.protocol)?r.continue():r.abort();});
   await page.route('**/api/v3/events',r=>r.fulfill({contentType:'text/event-stream',body:': Q9 shots\n\n'}));
   await page.route('**/api/v3/me',async r=>{
    const response=await r.fetch(),me=await response.json();
    await r.fulfill({response,json:{...me,prefs:{...me.prefs,theme,direction:'b',density:'comfort',reduced_motion:true,open_tabs:[],views_migrated:{products:true,tasks:true},task_fields:['labels','product','due','assignee','cf_q9_task'],help_progress:Object.fromEntries(['shell','products','tasks','settings','finance','supply'].map(s=>[s+'-v1','skipped']))}}});
   });
   await page.route('**/api/v3/me/prefs',r=>r.fulfill({json:{}}));
   await page.goto(BASE+route,{waitUntil:'domcontentloaded'});
   await page.locator('main').waitFor();await page.waitForTimeout(700);
   await page.evaluate(()=>{scrollTo(0,0);document.querySelector('main')?.scrollTo(0,0);});
   if(await page.locator('main [aria-busy="true"]').count())await page.waitForTimeout(1000);
   if(await page.evaluate(()=>document.documentElement.dataset.theme)!==theme)throw Error('Incorrect capture theme');
   if(process.env.AXE){await page.evaluate(fs.readFileSync(process.env.AXE,'utf8'));const violations=await page.evaluate(async()=>(await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>v.id));if(violations.length)throw Error(route+': '+violations.join(','));}
   const file=`${name}-${role}-${theme}-${width}.png`;
   await page.screenshot({path:path.join(OUT,file)});
   const bytes=fs.statSync(path.join(OUT,file)).size;
   if(bytes>300*1024)throw Error(file+' exceeds 300 KiB');
   results.push({file,route,role,theme,width,bytes,axe:0});
   await context.close();
  }
 } finally {await browser.close();}
 fs.writeFileSync(path.join(OUT,'index.json'),JSON.stringify(results,null,2)+'\n');
 console.log('Q9 screenshots:',results.length,'; axe: 0');
})().catch(e=>{console.error(e);process.exitCode=1;});
