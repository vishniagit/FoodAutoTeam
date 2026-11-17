const fs=require('fs'),path=require('path');
const root=process.cwd();
let source=fs.readFileSync('tools/ui-check/sweep.cjs','utf8');
source=source.replace(/require\('\.\/([^']+)'\)/g,(_,file)=>`require(${JSON.stringify(path.join(root,'tools/ui-check',file))})`);
source=source.replace("path.join(__dirname, '../../apps/platform/src/experience/section-routing.ts')",JSON.stringify(path.join(root,'apps/platform/src/experience/section-routing.ts')));
source=source.replace('for (const role of ROLES) await sweepRole(role);',`browser = await launch();
  for (const role of ROLES) {
    const auth=await browser.newContext();
    const resp=await auth.request.post(BASE+'/api/auth/local/login',{headers:{origin:process.env.AUTH_ORIGIN||BASE},data:{login:process.env[role.toUpperCase()+'_LOGIN'],password:process.env[role.toUpperCase()+'_PASSWORD']}});
    if(!resp.ok())throw Error('M6 login status '+resp.status());
    sessions.set(role,await auth.cookies());await auth.close();
  }
  const work=ROLES.flatMap(role=>THEMES.flatMap(theme=>WIDTHS.map(width=>({role,theme,width}))));let next=0;
  await Promise.all(Array.from({length:Number(process.env.M6_CONCURRENCY||1)},async()=>{while(next<work.length){const {role,theme,width}=work[next++];await sweepCombo(role,theme,width);writeResults();}}));`);
// Add the repository's nested button-text detector without changing sweep detectors.
source=source.replace("const {chromium} = require(process.env.PW);",`const {chromium} = require(process.env.PW);\nconst {buttonTextOverflow}=require(${JSON.stringify(path.join(root,'tools/ui-check/button-text.cjs'))});`);
source=source.replace("const actualTheme = await page.evaluate",`found.push(...(await page.evaluate(buttonTextOverflow)).map(d=>({type:'button-text',text:d.text,detail:d.content+' > '+d.width,rect:{x:0,y:0,w:10,h:10},path:'button'})));\n          const actualTheme = await page.evaluate`);
// Canonical routes already visit section tabs; also inspect nested tab lists
// outside Tab.Content (for example the report kind picker in a details step).
if(process.env.M6_ALL_TABS){
  const start=source.indexOf("        const tabSelector = route.includes"), end=source.indexOf("        const states =",start);
  if(start<0||end<0)throw Error('M6 nested-tab enumeration changed');
  source=source.slice(0,start)+`        const tabSelector='main [role="tab"],main .p6-tabs button';
        const tabs=await page.locator(tabSelector).evaluateAll((els,canonical)=>{
          const outer=[...document.querySelectorAll('main [role="tablist"]')].find(el=>el.checkVisibility({visibilityProperty:true}));
          return els.map((t,i)=>({i,name:t.textContent.trim().slice(0,40),visible:t.checkVisibility({visibilityProperty:true}),outer:canonical&&t.closest('[role="tablist"]')===outer})).filter(t=>t.name&&t.visible&&!t.outer);
        },route.includes('?tab=')&&new URL(route,BASE).pathname.split('/').filter(Boolean).length===1);
`+source.slice(end);
}
if(process.env.M6_ALL_TABS){
  source=source.replace('if (tab.i >= 0) {', `if (tab.i >= 0) {
            if(new URL(route,BASE).pathname.split('/').filter(Boolean).length>1){
              await page.goto(BASE+route,{waitUntil:'domcontentloaded'});await settle(page);await restoreSession(route);
            }`);
}
if(process.env.RESUME){
 const prev=process.env.RESUME;
 source=source.replace('const coverage = [];',`const coverage=JSON.parse(fs.readFileSync(${JSON.stringify(prev+'/coverage.json')},'utf8'));`);
 source=source.replace('const defects = [];',`const defects=JSON.parse(fs.readFileSync(${JSON.stringify(prev+'/defects.json')},'utf8'));`);
 source=source.replace('let next=0;',`let next=0;const completed=new Set(coverage.filter(c=>!process.env.M6_ALL_TABS&&c.route.startsWith('/tables/')).map(c=>[c.role,c.theme,c.width].join('|')));for(let i=work.length-1;i>=0;i--)if(completed.has([work[i].role,work[i].theme,work[i].width].join('|')))work.splice(i,1);`);
 source=source.replace('const started = Date.now();',`if(coverage.some(c=>c.role===role&&c.theme===theme&&c.width===width&&c.route===route&&c.tab===tab.name))continue;
          const started=Date.now();`);
}
source=source.replace("if (actualTheme !== theme) found.push", "if (actualTheme !== theme) throw new Error('M6 stand/theme unavailable; state not counted');\n          if (actualTheme !== theme) found.push");
fs.writeFileSync('/tmp/codex-M6-work/sweep-parallel.cjs',source);
