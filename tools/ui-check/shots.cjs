// Full-page screenshots and computed-style measurements of the given paths.
// bash tools/ui-check/run.sh shots <phase> [paths]   → artifacts/ui-shots/<phase>/<width>/<route>.png + console.txt
// bash tools/ui-check/run.sh computed <phase> [paths] → artifacts/ui-shots/<phase>/computed-<width>.json
const {open}=require('./common.cjs');
const fs=require('fs');
const path=require('path');
const MODE=process.env.MODE||'shots';
const PHASE=process.env.PHASE||'now';
const WIDTHS=(process.env.WIDTHS||'1280,390').split(',').map(Number);
const SELECTORS=['h1','h2','.fat-button','.fat-control','.fat-content select','.fat-content input:not([type=checkbox]):not([type=radio])','.fat-kpi','.fat-panel','.fat-empty','.fat-tabs a','.fat-badge','[data-ui=metrics]>article','[data-ui=metrics]>a','.fat-select'];
const PROPS=['height','paddingTop','paddingRight','borderRadius','fontSize','fontWeight','color','backgroundColor','boxShadow','gap'];
const name=p=>(p==='/'?'home':p.replace(/^\//,'').replace(/[^\w-]+/g,'_'));
(async()=>{
 const out=path.join('artifacts','ui-shots',PHASE); fs.mkdirSync(out,{recursive:true});
 const warnings=[]; const computed={};
 for(const width of WIDTHS){
  const {browser,page,base,paths}=await open(width,900);
  page.on('console',m=>{if(m.type()==='warning'||m.type()==='error')warnings.push(`${width} ${page.url().replace(base,'')} ${m.type()}: ${m.text().slice(0,160)}`);});
  page.on('pageerror',e=>warnings.push(`${width} ${page.url().replace(base,'')} pageerror: ${String(e.message).slice(0,160)}`));
  const dir=path.join(out,String(width)); fs.mkdirSync(dir,{recursive:true});
  for(const p of paths){
   await page.goto(base+p); await page.waitForTimeout(Number(process.env.WAIT||6000));
   if(MODE==='shots'){await page.screenshot({path:path.join(dir,name(p)+'.png'),fullPage:true,mask:[page.locator('[data-sensitive]')]});}
   const data=await page.evaluate(({SELECTORS,PROPS})=>{
    const res={};
    const h1=document.querySelector('h1');
    res._page={scrollHeight:document.documentElement.scrollHeight,scrollWidth:document.documentElement.scrollWidth,h1Top:h1?Math.round(h1.getBoundingClientRect().top+window.scrollY):null,h1Count:document.querySelectorAll('h1').length,selects:document.querySelectorAll('select').length,nativeSelects:document.querySelectorAll('select:not(.fat-select select)').length};
    for(const sel of SELECTORS){
     const els=[...document.querySelectorAll(sel)].slice(0,40);
     res[sel]=els.map(el=>{const cs=getComputedStyle(el);const o={};for(const k of PROPS)o[k]=cs[k];o.rect=Math.round(el.getBoundingClientRect().height);return o;});
    }
    return res;
   },{SELECTORS,PROPS});
   computed[`${width} ${p}`]=data;
  }
  await browser.close();
 }
 fs.writeFileSync(path.join(out,'console.txt'),warnings.join('\n'));
 fs.writeFileSync(path.join(out,`computed.json`),JSON.stringify(computed,null,1));
 const summary=Object.entries(computed).map(([k,v])=>`${k}: height ${v._page.scrollHeight} width ${v._page.scrollWidth} h1@${v._page.h1Top} h1s ${v._page.h1Count} selects ${v._page.selects} native ${v._page.nativeSelects}${k.startsWith('390 ')&&v._page.scrollHeight>10000?' WARNING: mobile page exceeds 10000px':''}`).join('\n');
 fs.writeFileSync(path.join(out,'summary.txt'),summary);
 console.log(summary); console.log('warnings',warnings.length);
})();
