// Serializable browser check. Reports geometry and element paths, never row text.
exports.cardOverlap=()=>{
 const issues=[];let checked=0;
 const folded=element=>{for(let ancestor=element.parentElement;ancestor;ancestor=ancestor.parentElement){if(ancestor.tagName==='DETAILS'&&!ancestor.open&&!ancestor.querySelector(':scope > summary')?.contains(element))return true}return false};
 const cards=document.querySelectorAll('.fat-sales tbody tr,.fat-unit tbody tr,.fat-pnl tbody tr,[data-ui="record-card"]');
 for(const [index,card] of [...cards].entries()){
  const bounds=card.getBoundingClientRect(),style=getComputedStyle(card);
  if(!bounds.width||!bounds.height||style.visibility==='hidden'||style.display==='none'||folded(card))continue;
  if(card.tagName==='TR'&&style.display==='table-row')continue;
  checked++;
  const selector=card.tagName.toLowerCase()+'['+index+']';
  if(card.tagName==='TR'&&(style.overflowX!=='visible'||style.overflowY!=='visible'))issues.push({card:selector,reason:'row clips content',overflow:style.overflow});
  for(const child of card.querySelectorAll('*')){
   const box=child.getBoundingClientRect(),css=getComputedStyle(child);
   if(!box.width||!box.height||css.visibility==='hidden'||css.display==='none'||folded(child))continue;
   if(box.bottom>bounds.bottom+1)issues.push({card:selector,element:child.tagName.toLowerCase(),reason:'content below card',excess:Math.round((box.bottom-bounds.bottom)*10)/10});
  }
 }
 return {checked,issues};
};
