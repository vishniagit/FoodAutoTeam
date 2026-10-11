'use client';
import {useEffect,useState} from 'react';
import {useSearchParams,useRouter} from 'next/navigation';
import {api} from '../../../lib/api';
import {roleNames} from '../../../lib/types';
import {Button,ErrorState} from '../../../ui';
export default function Login(){
 const [demo,setDemo]=useState(false),[role,setRole]=useState('head'),[error,setError]=useState<Error|null>(null),[busy,setBusy]=useState(false);const params=useSearchParams(),router=useRouter();
 useEffect(()=>{let active=true;api<{demo:boolean}>('/health').then(h=>{if(active)setDemo(h.demo);}).catch(e=>{if(active)setError(e);});return()=>{active=false;};},[]);
 async function login(){setBusy(true);setError(null);try{await api('/auth/demo','POST',{role});const next=params.get('next')??'/';router.replace(next.startsWith('/')&&!next.startsWith('//')&&!next.includes('\\')?next:'/');}catch(e){setError(e as Error);}finally{setBusy(false);}}
 return <main className="fat fat-login"><section className="fat-panel"><h1>FoodAutoTeam</h1><p>Рабочее пространство команды</p>{error&&<ErrorState error={error}/>}<a className="fat-button fat-button-primary" href="/api/auth/login">Войти через корпоративный аккаунт</a>{demo&&<><p>Демо-вход</p><label>Роль<select value={role} onChange={e=>setRole(e.target.value)}>{Object.entries(roleNames).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><Button variant="secondary" onClick={()=>void login()} disabled={busy}>Открыть демо</Button></>}</section></main>;
}
