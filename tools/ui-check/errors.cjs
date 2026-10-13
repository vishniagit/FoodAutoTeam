// Every page: uncaught errors, console errors and failed requests (>= 400).
const {open}=require('./common.cjs');
(async()=>{const {browser,page,base,paths}=await open(Number(process.env.WIDTH||1440),900);let failed=0,current='';const found={};
 const add=(m)=>{(found[current]??=new Set()).add(m.slice(0,220));};
 page.on('pageerror',e=>add('JS '+e.message));
 page.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))add('console '+m.text());});
 page.on('response',r=>{if(r.status()>=400&&!r.url().includes('/_next/'))add(r.status()+' '+r.request().method()+' '+r.url().replace(base,''));});
 for(const path of paths){current=path;await page.goto(base+path);await page.waitForTimeout(4500);
  const f=[...(found[path]??[])];failed+=f.length?1:0;console.log((f.length?'FAIL ':'ok   ')+path+(f.length?'\n     '+f.join('\n     '):''));}
 await browser.close();process.exit(failed?1:0);})();
