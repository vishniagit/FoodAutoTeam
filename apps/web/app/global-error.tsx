'use client';

/** Replaces the root layout, so no global styles: everything is inline. */
export default function GlobalError({error,retry}:{error:Error&{digest?:string};retry:()=>void}){
 return <html lang="ru"><body style={{margin:0,minHeight:'100dvh',display:'grid',placeItems:'center',font:'16px/1.5 system-ui,sans-serif',background:'#f8fafc',color:'#0f172a'}}>
  <title>Ошибка — FoodAutoTeam</title>
  <main style={{maxWidth:440,padding:24}}>
   <h1 style={{fontSize:22,margin:'0 0 8px'}}>Сайт не открылся</h1>
   <p style={{margin:'0 0 16px',color:'#475569'}}>Произошла ошибка. Данные не изменились. Повторите попытку через минуту.</p>
   <p style={{margin:'0 0 16px',color:'#64748b',fontSize:13}}>Код: {error.digest??'—'}</p>
   <button type="button" onClick={()=>retry()} style={{font:'inherit',padding:'8px 16px',borderRadius:8,border:0,background:'#5b4bd9',color:'#fff',cursor:'pointer'}}>Повторить</button>
  </main>
 </body></html>;
}
