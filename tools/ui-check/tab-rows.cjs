// Runs in the page. Measures with rectangles: a tab's offsetParent is the page, not its row.
exports.tabRows=()=>[...document.querySelectorAll('[role=tablist],[data-ui=object-navigation] nav')].filter(nav=>nav.clientWidth>0).map(nav=>{
 const row=nav.getBoundingClientRect(),current=nav.querySelector('[aria-current],[aria-selected=true]'),overflow=nav.scrollWidth>nav.clientWidth+1;
 const arrows=nav.parentElement?nav.parentElement.querySelectorAll(':scope>button').length:0;
 let problem='';
 if(current){const tab=current.getBoundingClientRect();if(tab.left<row.left-1||tab.right>row.right+1)problem='current tab «'+current.textContent.trim()+'» is out of view';}
 if(!problem&&overflow&&!arrows)problem='scrolls without arrows';
 return {label:nav.getAttribute('aria-label')||'tabs',problem};
});
