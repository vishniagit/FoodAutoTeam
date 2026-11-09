/** Keep the active financial input above the save bar, bottom navigation and software keyboard. */
export function keepPnlInputVisible(input:HTMLInputElement){
 if(!input.isConnected||document.activeElement!==input)return;
 const field=input.getBoundingClientRect();if(!field.width||!field.height)return;
 const viewport=window.visualViewport,viewportTop=viewport?.offsetTop??0,viewportBottom=viewportTop+(viewport?.height??window.innerHeight);
 let top=viewportTop+12,bottom=viewportBottom-12;
 const header=document.querySelector('.fat-topbar')?.getBoundingClientRect();
 if(header&&header.height&&header.top<=viewportTop)top=Math.max(top,header.bottom+12);
 for(const element of document.querySelectorAll('.fat-mobile,[aria-label="Сохранение P&L"]')){
  const box=element.getBoundingClientRect();
  if(box.width&&box.height&&box.top<viewportBottom&&box.bottom>viewportTop)bottom=Math.min(bottom,box.top-12);
 }
 if(bottom-top<field.height)return;
 const shift=field.bottom>bottom?field.bottom-bottom:field.top<top?field.top-top:0;
 if(!shift)return;
 for(let parent=input.parentElement;parent&&parent!==document.body;parent=parent.parentElement){
  if(/auto|scroll/.test(getComputedStyle(parent).overflowY)&&parent.scrollHeight>parent.clientHeight+1){parent.scrollBy({top:shift,behavior:'instant'});return}
 }
 window.scrollBy({top:shift,behavior:'instant'});
}
