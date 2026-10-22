// At 390 px: the page must not scroll sideways, nothing may be cut off by an
// overflow:hidden box, and card tables (.fat-sales) must fit their frame.
// Wide data tables may scroll inside .fat-table-wrap.
const {open}=require('./common.cjs');
const {pageOverflow}=require('./page-overflow.cjs');
(async()=>{const {browser,page,base,paths}=await open(390,844);let failed=0;
 for(const path of paths){await page.goto(base+path);await page.waitForTimeout(4500);
  const r=await page.evaluate(pageOverflow);
  const bad=r.S>r.W+1||r.out.length;failed+=bad?1:0;console.log((bad?'FAIL ':'ok   ')+path+(r.S>r.W+1?' page '+r.S+'>'+r.W:'')+(r.out.length?' '+r.out.join(' | '):''));}
 await browser.close();process.exit(failed?1:0);})();
