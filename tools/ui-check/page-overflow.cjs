// Serializable geometry check. Diagnostics intentionally never include row text.
exports.pageOverflow=()=>{
 const W=window.innerWidth,S=document.documentElement.scrollWidth,out=[];
 const clip=el=>{for(let e=el.parentElement;e&&e!==document.body;e=e.parentElement){const s=getComputedStyle(e),b=e.getBoundingClientRect();
  // A one-pixel clipped label is intentionally retained for screen readers.
  if(b.width<=1&&b.height<=1&&s.clipPath==='inset(50%)')return 'accessible-label';
  if(s.overflowX==='auto'||s.overflowX==='scroll')return 'scroll';
  if(s.overflowX==='hidden'||s.overflowX==='clip')return e;
 }return null;};
 for(const el of document.querySelectorAll('body *')){
  const b=el.getBoundingClientRect();if(!b.width||el.children.length||!el.checkVisibility({visibilityProperty:true}))continue;
  const box=clip(el);if(box==='scroll'||box==='accessible-label')continue;
  const edge=box?box.getBoundingClientRect().right:W;
  if(b.right>edge+2&&getComputedStyle(el).textOverflow!=='ellipsis'){out.push('cut '+el.tagName.toLowerCase()+' (right '+Math.round(b.right)+', edge '+Math.round(edge)+')');if(out.length>3)break;}
 }
 for(const w of document.querySelectorAll('.fat-table-wrap')){
  const row=w.querySelector('table.fat-sales tbody tr');
  if(row&&getComputedStyle(row).display!=='table-row'&&w.scrollWidth>w.clientWidth+2)out.push('card table '+w.scrollWidth+'>'+w.clientWidth);
 }
 return {W,S,out};
};
