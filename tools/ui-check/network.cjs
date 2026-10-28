// Every page: API requests that failed (>= 400, or no response) or took longer than SLOW_MS
// (default 2000). Slow requests are reported, failures fail the run; OUT=file.json saves the report.
const {writeFileSync}=require('node:fs');
const {open}=require('./common.cjs');
const slowMs=Number(process.env.SLOW_MS||2000);
const endpoint=(url,base)=>url.replace(base,'').replace(/\?.*$/,'').replace(/\/[0-9a-f-]{8,}(?=\/|$)/gi,'/:id');
(async()=>{const {browser,page,base,paths}=await open(Number(process.env.WIDTH||1440),900);let current='',failed=0;const report={},slowest={};
 const entry=()=>report[current]??={failed:[],slow:[]};
 const api=(r)=>r.url().startsWith(base+'/api/');
 page.on('requestfinished',async r=>{if(!api(r))return;const page=current,res=await r.response(),ms=Math.round(r.timing().responseEnd);
  const name=r.method()+' '+endpoint(r.url(),base);
  if(res&&res.status()>=400)(report[page]??={failed:[],slow:[]}).failed.push(res.status()+' '+name);
  if(ms>slowMs)(report[page]??={failed:[],slow:[]}).slow.push(ms+' ms '+name);
  if(ms>=0&&(slowest[name]??0)<ms)slowest[name]=ms;});
 page.on('requestfailed',r=>{if(api(r)&&!/ERR_ABORTED/.test(r.failure()?.errorText??''))entry().failed.push('no response '+r.method()+' '+endpoint(r.url(),base));});
 for(const path of paths){current=path;await page.goto(base+path);await page.waitForTimeout(4500);
  const {failed:f=[],slow:s=[]}=report[path]??{};failed+=f.length?1:0;
  console.log((f.length?'FAIL ':s.length?'slow ':'ok   ')+path+[...f,...s].map(m=>'\n     '+m).join(''));}
 const top=Object.entries(slowest).sort((a,b)=>b[1]-a[1]).slice(0,10);
 console.log('\nslowest endpoints:\n'+top.map(([n,ms])=>`  ${String(ms).padStart(6)} ms  ${n}`).join('\n'));
 if(process.env.OUT)writeFileSync(process.env.OUT,JSON.stringify({slow_ms:slowMs,pages:report,slowest:Object.fromEntries(top)},null,1));
 await browser.close();process.exit(failed?1:0);})();
