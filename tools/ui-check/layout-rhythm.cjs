// Page headings, toolbar heights and readable card/form insets. Runs in the browser.
function layoutRhythm() {
  const visible = el => !el.closest(el.matches('.number-ink') ? '[hidden],[inert],.sr-only' : '[hidden],[inert],.sr-only,[aria-hidden="true"]') && el.checkVisibility({visibilityProperty:true}) && el.getBoundingClientRect().width > 1;
  const rect = el => { const r=el.getBoundingClientRect();return {x:r.x+scrollX,y:r.y+scrollY,w:r.width,h:r.height}; };
  const path = el => [el.tagName.toLowerCase(),...el.classList].join('.');
  const defects=[];
  const add=(el,detail)=>defects.push({type:'layout-rhythm',text:el.textContent.trim().slice(0,80),rect:rect(el),path:path(el),detail});
  const main=document.querySelector('main');
  if(!main)return {defects,heading:null};
  const heading=[...main.querySelectorAll('h1')].find(visible);
  for(const bar of main.querySelectorAll('.toolbar,.filter-bar,.p89-controls,.p26-layout-toolbar')) {
    if(!visible(bar))continue;
    const controls=[...bar.querySelectorAll('button:not([role="tab"]):not([role="checkbox"]):not([role="switch"]):not([role="radio"]),input:not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="hidden"]),select')].filter(el=>visible(el)&&!el.closest('.file-field,.tabs,.p6-tabs,[role="tablist"],.segmented-control')&&!el.classList.contains('size-icon'));
    const heights=controls.map(el=>el.getBoundingClientRect().height);
    if(heights.length>1&&Math.max(...heights)-Math.min(...heights)>2)add(bar,`toolbar heights: ${heights.map(v=>Math.round(v*10)/10).join(', ')} px`);
  }
  // A field is measured against its card, not its own input border. Table cells
  // and canvas text have their own density rules and do not represent form insets.
  for(const card of main.querySelectorAll('.card,.defect-card,[data-form-card]')) {
    if(!visible(card))continue;
    const cr=card.getBoundingClientRect();
    const items=[...card.querySelectorAll('.field,h2,h3,p,legend,strong,small,dt,dd,.p89-open > span,.number-ink')].filter(el=>visible(el)&&el.closest('.card,.defect-card,[data-form-card]')===card&&!el.closest('table,.empty,.chart'));
    for(const el of items){
      // Wide legends/grids are allowed to scroll inside a padded card. Measure
      // their viewport, rather than comparing off-screen text with the outer frame.
      let target=el;
      if (!el.matches('.field')) for (let parent=el.parentElement; parent && parent!==card; parent=parent.parentElement) {
        if (['auto','scroll'].includes(getComputedStyle(parent).overflowX) && parent.scrollWidth>parent.clientWidth+2) { target=parent; break; }
      }
      const r=target.getBoundingClientRect();
      const horizontal=Math.min(r.left-cr.left,cr.right-r.right);
      const vertical=Math.min(r.top-cr.top,cr.bottom-r.bottom);
      if(horizontal<11.5||vertical<11.5)add(target,`card inset: horizontal ${horizontal.toFixed(1)}, vertical ${vertical.toFixed(1)} px; minimum 12`);
    }
  }
  return {defects,heading:heading?{top:rect(heading).y,text:heading.textContent.trim(),rect:rect(heading),path:path(heading)}:null};
}
function compareHeading(current, baseline) {
  if(!current||!baseline||Math.abs(current.top-baseline.top)<=2)return [];
  return [{type:'layout-rhythm',text:current.text,rect:current.rect,path:current.path,detail:`h1 top ${current.top.toFixed(1)} px; role baseline ${baseline.top.toFixed(1)} px (tolerance 2)`}];
}
module.exports={layoutRhythm,compareHeading};
