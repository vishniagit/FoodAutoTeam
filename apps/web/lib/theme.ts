// The chosen theme lives in localStorage and on <html data-theme>; "system" removes the attribute.
export type Theme='system'|'light'|'dark';
export const THEME_KEY='fat-theme';
/** Runs in <head> before the first paint, so a saved dark theme never flashes light. */
export const themeScript=`(function(){try{var t=localStorage.getItem("${THEME_KEY}");if(t==="light"||t==="dark")document.documentElement.setAttribute("data-theme",t)}catch(e){}})()`;
export function readTheme():Theme{try{const value=localStorage.getItem(THEME_KEY);return value==='light'||value==='dark'?value:'system';}catch{return 'system';}}
export function applyTheme(theme:Theme){
 const root=document.documentElement;
 if(theme==='system')root.removeAttribute('data-theme');else root.setAttribute('data-theme',theme);
 try{if(theme==='system')localStorage.removeItem(THEME_KEY);else localStorage.setItem(THEME_KEY,theme);}catch{}
 window.dispatchEvent(new Event(THEME_EVENT));
}
const THEME_EVENT='fat-theme-change';
/** Re-read on a change here or in another tab. */
export function subscribeTheme(notify:()=>void){
 const fromOtherTab=(event:StorageEvent)=>{if(event.key!==THEME_KEY)return;const theme=readTheme();if(theme==='system')document.documentElement.removeAttribute('data-theme');else document.documentElement.setAttribute('data-theme',theme);notify();};
 window.addEventListener(THEME_EVENT,notify);window.addEventListener('storage',fromOtherTab);
 return()=>{window.removeEventListener(THEME_EVENT,notify);window.removeEventListener('storage',fromOtherTab);};
}
