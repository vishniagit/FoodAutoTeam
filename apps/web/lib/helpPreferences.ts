// This browser's automatic explanations; clicking the info button remains available.
export const HOVER_HELP_KEY='foodautoteam:hover-help';
const listeners=new Set<()=>void>();
let fallback=true,writeFailed=false;

export function readHoverHelp():boolean{
 if(writeFailed)return fallback;
 try{return localStorage.getItem(HOVER_HELP_KEY)!=='off';}catch{return fallback;}
}
export function setHoverHelp(enabled:boolean){
 fallback=enabled;
 try{localStorage.setItem(HOVER_HELP_KEY,enabled?'on':'off');writeFailed=false;}catch{writeFailed=true;}
 for(const notify of listeners)notify();
}
function storageChanged(event:StorageEvent){
 if(event.key!==HOVER_HELP_KEY&&event.key!==null)return;
 writeFailed=false;fallback=event.newValue!=='off';
 for(const notify of listeners)notify();
}
export function subscribeHoverHelp(notify:()=>void){
 if(!listeners.size)window.addEventListener('storage',storageChanged);
 listeners.add(notify);
 return()=>{listeners.delete(notify);if(!listeners.size)window.removeEventListener('storage',storageChanged);};
}
