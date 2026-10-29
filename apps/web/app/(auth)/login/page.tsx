'use client';
import {useEffect,useState} from 'react';
import {useSearchParams,useRouter} from 'next/navigation';
import {api} from '../../../lib/api';
import {localNext} from '../../../lib/localNext';
import {roleNames} from '../../../lib/types';
import {Button,ErrorState,Select} from '../../../ui';
import {Sprout,Package,TrendingUp,ListTodo,ArrowRight} from 'lucide-react';
import styles from './Login.module.css';
import {LocalLogin} from '../../../features/auth/LocalLogin';
export default function Login(){
 const [demo,setDemo]=useState(false),[oidc,setOidc]=useState(false),[role,setRole]=useState('head'),[error,setError]=useState<Error|null>(null),[busy,setBusy]=useState(false);const params=useSearchParams(),router=useRouter();
 useEffect(()=>{let active=true;api<{demo:boolean;oidc?:boolean}>('/health').then(h=>{if(active){setDemo(h.demo);setOidc(Boolean(h.oidc));}}).catch(e=>{if(active)setError(e);});return()=>{active=false;};},[]);
 async function login(){setBusy(true);setError(null);try{await api('/auth/demo','POST',{role});router.replace(localNext(params.get('next')??'/',window.location.origin));}catch(e){setError(e as Error);}finally{setBusy(false);}}
 return <main className={`fat ${styles.login}`}>
  <aside className={styles.introduction} aria-label="FoodAutoTeam">
   <div className={styles.brand}><Sprout size={29} aria-hidden="true"/>FoodAutoTeam</div>
   <div className={styles.overview}><span className={styles.eyebrow}>ПРОДУКТОВАЯ КОМАНДА</span><h2>От товара<br/> к продажам</h2><p>Ассортимент, покупатели и работа команды в одном пространстве.</p>
    <ul className={styles.features}>{[{icon:Package,title:'Товары и разработки',note:'От идеи до готового ассортимента'},{icon:TrendingUp,title:'Продажи и покупатели',note:'Каналы продаж, сделки и обратная связь'},{icon:ListTodo,title:'Задачи и решения',note:'Приоритеты, сроки и ответственность'}].map(({icon:Icon,title,note})=><li key={title}><span><Icon size={20} aria-hidden="true"/></span><div><strong>{title}</strong><small>{note}</small></div></li>)}</ul>
   </div>
   <span className={styles.footer}>Рабочее пространство FoodAutoTeam</span>
  </aside>
  <section className={styles.access} aria-labelledby="login-title"><div className={styles.panel}>
   <span className={styles.eyebrow}>ДОБРО ПОЖАЛОВАТЬ</span><h1 id="login-title">Войти в рабочее пространство</h1><p className={styles.description}>Продолжите работу с товарами, продажами и задачами вашей команды.</p>
   {error&&<ErrorState error={error}/>}
   <LocalLogin/>
   {oidc&&<a className="fat-button fat-button-primary" href="/api/auth/login">Войти через корпоративный аккаунт<ArrowRight size={17} aria-hidden="true"/></a>}
   {demo&&<div className={styles.demo}><h2>Демо-вход</h2><p>Выберите роль, чтобы посмотреть доступные ей разделы.</p><Select label="Роль" value={role} onChange={e=>setRole(e.target.value)}>{Object.entries(roleNames).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select><Button variant="secondary" onClick={()=>void login()} disabled={busy} aria-busy={busy}>Открыть демо<ArrowRight size={17} aria-hidden="true"/></Button></div>}
  </div></section>
 </main>;
}
