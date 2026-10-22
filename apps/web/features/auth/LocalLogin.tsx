'use client';
import {useEffect,useState,type FormEvent} from 'react';
import {useRouter,useSearchParams} from 'next/navigation';
import {api} from '../../lib/api';
import {localNext} from '../../lib/localNext';
import {Button,ErrorState} from '../../ui';
import styles from '../../app/(auth)/login/Login.module.css';

export function LocalLogin(){
 const router=useRouter(),params=useSearchParams();
 const [setup,setSetup]=useState(''),[login,setLogin]=useState('administrator'),[invitedLogin,setInvitedLogin]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState<Error|null>(null);
 useEffect(()=>{
  const fragment=new URLSearchParams(window.location.hash.slice(1)),token=fragment.get('setup');
  if(token){queueMicrotask(()=>{setSetup(token);setInvitedLogin(fragment.get('login')??'administrator')});window.history.replaceState(window.history.state,'',window.location.pathname+window.location.search)}
 },[]);
 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault();setError(null);
  if(password.length<12||password.length>256){setError(new Error('Пароль должен содержать от 12 до 256 символов'));return}
  if(setup&&password!==confirmation){setError(new Error('Пароли не совпадают'));return}
  setBusy(true);
  try{
   await api(setup?'/auth/local/setup':'/auth/local/login','POST',setup?{token:setup,password}:{login,password});
   setPassword('');setConfirmation('');setSetup('');
   router.replace(localNext(params.get('next')??'/',window.location.origin));
  }catch(cause){setError(cause as Error)}finally{setBusy(false)}
 }
 return <section className={styles.personal} aria-labelledby="personal-login-title"><h2 id="personal-login-title">{setup?'Задайте пароль для входа':'Личный вход'}</h2><p>{setup?'Логин: '+invitedLogin+'. Выберите свой пароль от 12 символов. Ссылка настройки сработает один раз.':'Войдите под своей учётной записью.'}</p>{error&&<ErrorState error={error}/>}<form onSubmit={event=>void submit(event)}>
  {!setup&&<label>Логин<input autoComplete="username" value={login} onChange={event=>setLogin(event.target.value)} required maxLength={80} disabled={busy}/></label>}
  <label>{setup?'Новый пароль':'Пароль'}<input type="password" autoComplete={setup?'new-password':'current-password'} value={password} onChange={event=>setPassword(event.target.value)} required minLength={12} maxLength={256} disabled={busy}/></label>
  {setup&&<label>Повторите пароль<input type="password" autoComplete="new-password" value={confirmation} onChange={event=>setConfirmation(event.target.value)} required minLength={12} maxLength={256} disabled={busy}/></label>}
  <Button type="submit" disabled={busy} aria-busy={busy}>{busy?'Подождите…':setup?'Сохранить пароль и войти':'Войти'}</Button>
 </form></section>;
}
