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
}
