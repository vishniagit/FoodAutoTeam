// Runs in the page. Ignore screen-reader labels and enlarged invisible hit areas.
function buttonTextOverflow() {
 return [...document.querySelectorAll('button,[role="tab"]')].flatMap(button=>{
  const box=button.getBoundingClientRect();
  if(!box.width||!box.height||button.closest('[hidden],[inert]'))return [];
  const style=getComputedStyle(button);
  if(style.visibility==='hidden'||style.display==='none')return [];
  const walker=document.createTreeWalker(button,NodeFilter.SHOW_TEXT);
  const rects=[],labels=[];
  let node;
  while((node=walker.nextNode())){
   if(!node.textContent.trim())continue;
   let hidden=false;
   for(let element=node.parentElement;element&&element!==button;element=element.parentElement){
    const css=getComputedStyle(element),r=element.getBoundingClientRect();
    if((css.textOverflow==='ellipsis'&&(element.title||button.title))||element.matches('svg,.sr-only,[hidden]')||css.display==='none'||css.visibility==='hidden'||(r.width<=1&&r.height<=1&&['hidden','clip'].includes(css.overflow))){hidden=true;break;}
   }
   if(hidden)continue;
   const range=document.createRange();range.selectNode(node);rects.push(...range.getClientRects());labels.push(node.textContent.trim());
  }
  if(!rects.length)return [];
  const clipped=rects.some(r=>r.width>box.width+1||r.right>box.right+1||r.left<box.left-1);
  return clipped?[{text:labels.join(' ').slice(0,100),width:box.width,content:Math.max(...rects.map(r=>r.width))}]:[];
 });
}
module.exports={buttonTextOverflow};
