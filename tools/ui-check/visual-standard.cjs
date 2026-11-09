// Read-only visual coverage of an isolated production candidate. Saves an honest per-state ledger.
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'../..'),packages=fs.readdirSync(path.join(root,'node_modules/.pnpm'));
const pkg=name=>path.join(root,'node_modules/.pnpm',packages.find(p=>p.startsWith(name+'@')),'node_modules',name);
process.env.LD_LIBRARY_PATH=[path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu'),path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu'),process.env.LD_LIBRARY_PATH].filter(Boolean).join(':');
process.env.FONTCONFIG_FILE=path.join(root,'.tools/browser-libs/fonts.conf');
process.env.PLAYWRIGHT_BROWSERS_PATH=path.join(root,'.tools/browsers');
process.env.PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS='1';
const engines=require(pkg('playwright-core'));
const engine=process.env.BROWSER??'chromium';
if(!['chromium','firefox','webkit'].includes(engine))throw Error('Unsupported browser');
const ts=require(path.join(root,'node_modules/.pnpm/typescript@5.9.3/node_modules/typescript/lib/typescript.js'));
require.extensions['.ts']=(mod,file)=>mod._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,file);
const {pageRegistry}=require(path.join(root,'apps/web/lib/navigation/registry.ts'));
const {serviceTools,retainedTools}=require(path.join(root,'apps/web/lib/retainedTools.ts'));
const {pageOverflow}=require('./page-overflow.cjs'),{cardOverlap}=require('./card-overlap.cjs');
const groups={core:['home','tasks','chats','team','settings'],products:['products','new-products','content','supply'],finance:['sales','finance']};
const scope=process.argv[2]??'core',base=process.env.BASE??'http://127.0.0.1:3131';
const manifest=JSON.parse(fs.readFileSync(path.join(root,'artifacts/visual-audit-20261109/candidate.json'),'utf8'));
if(!['127.0.0.1','localhost'].includes(new URL(base).hostname))throw Error('Use the owned loopback preview; this script never signs in to production');
if(![...Object.keys(groups),'tools','examples','aliases'].includes(scope))throw Error('Unknown visual scope');
const routes=process.env.PATHS?process.env.PATHS.split(','):scope==='aliases'?retainedTools.filter(t=>!t.retained).map(t=>'/tools/'+t.id):scope==='tools'?serviceTools.map(t=>t.href):scope==='examples'?['/','/products','/finance/pnl/manual?month=2026-10','/tasks?create=1']:pageRegistry.filter(p=>groups[scope].includes(p.workspace)&&!p.redirectTo).map(p=>p.href);
const widths=(process.env.WIDTHS??(scope==='examples'?'320,390,768,820,1024,1440,1920':'1440,390')).split(',').map(Number);
const themes=(process.env.THEMES??(scope==='examples'?'light,dark':'light')).split(',');
const directory=path.join(root,'artifacts/visual-audit-20261109/implementation',process.env.RUN_LABEL??scope);fs.mkdirSync(directory,{recursive:true});
(async()=>{
 const browser=await engines[engine].launch(engine==='chromium'?{executablePath:path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome'),args:['--no-sandbox','--disable-dev-shm-usage']}:{});
 const page=await browser.newPage({viewport:{width:1440,height:1000},locale:'ru-RU',reducedMotion:'reduce'}),results=[];
 let errors=[],http=[],blocked=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('response',r=>{if(r.url().startsWith(base)&&r.status()>=400)http.push({url:new URL(r.url()).pathname,status:r.status()})});
 try{
  const proof=await page.request.get(base+'/login');const html=await proof.text();if(!proof.ok()||!(manifest.deployment_id?html.includes('data-dpl-id="'+manifest.deployment_id+'"'):html.includes(manifest.build)))throw Error('Preview build does not match the candidate manifest');
  const login=await page.request.post(base+'/api/auth/local/login',{headers:{Origin:base},data:{login:'visual-admin',password:'Synthetic-visual-standard-2026'}});if(!login.ok())throw Error('Synthetic sign-in failed: '+login.status());
  await page.route('**/api/**',route=>{if(['GET','HEAD','OPTIONS'].includes(route.request().method()))return route.continue();blocked.push({method:route.request().method(),path:new URL(route.request().url()).pathname});return route.abort('blockedbyclient')});
  for(const theme of themes)for(const width of widths)for(const href of routes){
   errors=[];http=[];blocked=[];let failure;
   await page.setViewportSize({width,height:width<500?844:1000});await page.emulateMedia({colorScheme:theme});
   try{
    await page.goto(base+href,{waitUntil:'domcontentloaded',timeout:45000});
    if(scope==='aliases'){const tool=retainedTools.find(t=>href==='/tools/'+t.id),target=new URL(tool.href,base);await page.waitForURL(url=>url.pathname===target.pathname&&[...target.searchParams].every(([key,value])=>url.searchParams.get(key)===value),{timeout:30000})}
    await page.waitForFunction(()=>!!document.querySelector('main h1')&&!Array.from(document.querySelectorAll('main .fat-skeleton')).some(e=>e.getBoundingClientRect().height&&getComputedStyle(e).visibility!=='hidden'),undefined,{timeout:30000});
    await page.evaluate(theme=>{localStorage.setItem('fat-theme',theme);document.documentElement.dataset.theme=theme;window.dispatchEvent(new Event('fat-theme-change'))},theme);
    await page.waitForTimeout(300);
   }catch(error){failure=error.message.split('\n')[0]}
   const geometry=await page.evaluate(pageOverflow),overlap=await page.evaluate(cardOverlap);
   let violations=[];
   if(!failure){await page.addScriptTag({path:path.join(pkg('axe-core'),'axe.min.js')});violations=await page.evaluate(async()=>{const result=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}});return result.violations.map(v=>({id:v.id,impact:v.impact,targets:v.nodes.map(n=>n.target),checks:v.nodes.map(n=>n.any.map(c=>({id:c.id,data:c.data})))}))})}
   const screenshot=`${theme}-${width}-${href.replace(/[^a-z0-9]+/gi,'_')}.png`;
   await page.screenshot({path:path.join(directory,screenshot),fullPage:false,mask:[page.locator('[data-sensitive]')]});
   const record={href,width,theme,build:manifest.build,deployment:manifest.deployment_id,browser:engine,failure,geometry,overlap,violations,errors:[...errors],http:[...http],blocked:[...blocked],screenshot};results.push(record);
   record.passed=!failure&&geometry.S<=width+1&&!geometry.out.length&&!overlap.issues.length&&!violations.length&&!errors.length&&!http.length;
   fs.writeFileSync(path.join(directory,'coverage.json'),JSON.stringify(results,null,2));
   if(!record.passed)process.stdout.write(JSON.stringify({href,width,theme,failure,geometry,overlap,violations,errors,http})+'\n');
  }
  const failed=results.filter(r=>!r.passed);process.stdout.write(JSON.stringify({scope,browser:engine,states:results.length,passed:results.length-failed.length,failed:failed.length,coverage:path.relative(root,path.join(directory,'coverage.json'))})+'\n');
  if(failed.length)process.exitCode=1;
 }finally{await browser.close()}
})().catch(error=>{console.error(error.message);process.exitCode=1});
