// At 390 px: the page must not scroll sideways, nothing may be cut off by an
// overflow:hidden box, and card tables (.fat-sales) must fit their frame.
// Wide data tables may scroll inside .fat-table-wrap.
const {open}=require('./common.cjs');
(async()=>{const {browser,page,base,paths}=await open(390,844);let failed=0;
 for(const path of paths){await page.goto(base+path);await page.waitForTimeout(4500);
  const r=await page.evaluate(()=>{const W=390,S=document.documentElement.scrollWidth,out=[];
   const clip=el=>{for(let e=el.parentElement;e&&e!==document.body;e=e.parentElement){const s=getComputedStyle(e);if(s.overflowX==='auto'||s.overflowX==='scroll')return 'scroll';if(s.overflowX==='hidden'||s.overflowX==='clip')return e;}return null;};
   for(const el of document.querySelectorAll('body *')){const b=el.getBoundingClientRect();if(!b.width||el.children.length)continue;const box=clip(el);if(box==='scroll')continue;
    const edge=box?box.getBoundingClientRect().right:W;if(b.right>edge+2&&getComputedStyle(el).textOverflow!=='ellipsis'){out.push('cut '+el.tagName.toLowerCase()+' (right '+Math.round(b.right)+', edge '+Math.round(edge)+')');if(out.length>3)break;}}
   for(const w of document.querySelectorAll('.fat-table-wrap')){const t=w.querySelector('table.fat-sales');if(t&&w.scrollWidth>w.clientWidth+2)out.push('card table '+w.scrollWidth+'>'+w.clientWidth);}
   return {W,S,out};});
  const bad=r.S>r.W+1||r.out.length;failed+=bad?1:0;console.log((bad?'FAIL ':'ok   ')+path+(r.S>r.W+1?' page '+r.S+'>'+r.W:'')+(r.out.length?' '+r.out.join(' | '):''));}
 await browser.close();process.exit(failed?1:0);})();
