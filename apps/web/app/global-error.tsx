'use client';
import {useEffect} from 'react';
import {readTheme} from '../lib/theme';

/** Replaces the root layout, so no global styles: everything is inline. */
export default function GlobalError({error,retry}:{error:Error&{digest?:string};retry:()=>void}){
 useEffect(()=>{const theme=readTheme();if(theme==='system')document.documentElement.removeAttribute('data-theme');else document.documentElement.dataset.theme=theme},[]);
 return <html lang="ru" suppressHydrationWarning><head><title>Ошибка — FoodAutoTeam</title><style>{`
  :root{color-scheme:light dark;--error-bg:light-dark(oklch(98.4% .003 248),oklch(17.5% .02 265));--error-text:light-dark(oklch(20.8% .04 265.8),oklch(96% .006 250));--error-muted:light-dark(oklch(44.6% .037 257.3),oklch(74% .025 256));--error-accent:light-dark(oklch(51.6% .208 281.4),oklch(72% .15 282));--error-on-accent:light-dark(oklch(100% 0 0),oklch(17% .03 282))}
  :root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
  button:focus-visible{outline:3px solid var(--error-accent);outline-offset:3px}
  button:hover{filter:brightness(.96)}
 `}</style></head><body style={{margin:0,minHeight:'100dvh',display:'grid',placeItems:'center',font:'14px/1.5 system-ui,sans-serif',background:'var(--error-bg)',color:'var(--error-text)'}}>
  <main style={{maxWidth:440,padding:24}}>
   <h1 style={{fontSize:22,margin:'0 0 8px'}}>Сайт не открылся</h1>
   <p style={{margin:'0 0 16px',color:'var(--error-muted)'}}>Произошла ошибка. Данные не изменились. Повторите попытку через минуту.</p>
   <p style={{margin:'0 0 16px',color:'var(--error-muted)',fontSize:13}}>Код: {error.digest??'—'}</p>
   <button type="button" onClick={()=>retry()} style={{font:'600 13px/1.5 system-ui,sans-serif',minHeight:44,padding:'8px 16px',borderRadius:6,border:0,background:'var(--error-accent)',color:'var(--error-on-accent)',cursor:'pointer'}}>Повторить</button>
  </main>
 </body></html>;
}
