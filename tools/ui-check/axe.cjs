// axe-core WCAG 2 A/AA on each page (desktop); prints violations per page.
const fs=require('fs');const {open}=require('./common.cjs');
(async()=>{const {browser,page,base,paths}=await open(1440,900);const axe=fs.readFileSync(process.env.AXE,'utf8');let failed=0;
 for(const path of paths){await page.goto(base+path);await page.waitForTimeout(4500);await page.addScriptTag({content:axe});
  const v=await page.evaluate(async()=>(await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa']}})).violations.map(v=>v.id+'('+v.nodes.length+'): '+v.nodes.slice(0,2).map(n=>n.target.join(' ')).join(', ')));
  failed+=v.length?1:0;console.log((v.length?'FAIL ':'ok   ')+path+(v.length?' '+v.join(' | '):''));}
 await browser.close();process.exit(failed?1:0);})();
