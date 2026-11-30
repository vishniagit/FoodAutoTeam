// Every tab row (tablist or object navigation) shows its current tab: a row that
// scrolls sideways must bring the selected tab into view and offer arrows.
// WIDTH sets the viewport (default 390). Rows hidden on this width are skipped.
const {open}=require('./common.cjs');
const {tabRows}=require('./tab-rows.cjs');
(async()=>{const width=Number(process.env.WIDTH||390),{browser,page,base,paths}=await open(width,844);let failed=0;
 for(const path of paths){await page.goto(base+path);await page.waitForTimeout(3000);
  const rows=await page.evaluate(tabRows),bad=rows.filter(r=>r.problem);failed+=bad.length?1:0;
  console.log((bad.length?'FAIL ':'ok   ')+path+(rows.length?' rows '+rows.length:'')+(bad.length?' '+bad.map(r=>r.label+': '+r.problem).join(' | '):''));}
 await browser.close();process.exit(failed?1:0);})();
