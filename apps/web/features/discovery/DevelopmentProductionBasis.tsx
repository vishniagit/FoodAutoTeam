'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,DateInput,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import styles from './Research.module.css';

type Kind='contract'|'packaging';
type Ground={state:string;label:string;reason:string;mode?:string|null;external_verified:false};
type Dossier={id:string;version:number;stage:string;context_hash?:string;production_basis?:Record<Kind,Ground>};
type Choice={reference_id:string;reference_version:number;label:string};
const names:Record<Kind,string>={contract:'Подписанный договор',packaging:'Утверждённая упаковка'};

export function DevelopmentProductionBasis({row,done}:{row:Dossier;done:()=>void}){
 const user=useSession(),[kind,setKind]=useState<Kind|null>(null);
 if(!['economics','approval','production','receipt','launched'].includes(row.stage))return null;
 const canRecord=row.stage!=='launched'&&user.permissions.some(p=>['ideas.write','procurement.write'].includes(p));
 return <section className={styles.panel} aria-label="Основания производства"><h3>Основания производства</h3>{row.stage==='launched'&&(['contract','packaging'] as const).some(key=>row.production_basis?.[key]?.state!=='current')&&<p role="status" className={styles.notice}>Запуск зарегистрирован ранее. Пакет оснований производства не подтверждён полностью; исторический результат сохраняется.</p>}<p className={styles.muted}>Сверьте документ и его версию. Изменённое основание требует повторной проверки.</p>
  {(['contract','packaging'] as const).map(key=>{const ground=row.production_basis?.[key];return <div className={styles.heading} key={key}><div><strong>{names[key]}</strong><p className={styles.muted}>{ground?.reason??'Добавьте основание'}</p><span className={styles.state} data-tone={ground?.state==='current'?'success':'warning'}>{ground?.state==='current'?'Основание актуально':ground?.state==='stale'?'Требуется повторная сверка':'Не подтверждено'}</span></div>{canRecord&&<Button variant="secondary" onClick={()=>setKind(key)}>Сверить {key==='contract'?'договор':'упаковку'}</Button>}</div>})}
  <GuardedDialog open={kind!==null} onOpenChange={open=>{if(!open)setKind(null)}} title={kind?names[kind]:'Основание производства'}>{kind&&<BasisForm row={row} kind={kind} done={()=>{setKind(null);done()}}/>}</GuardedDialog>
 </section>;
}

function BasisForm({row,kind,done}:{row:Dossier;kind:Kind;done:()=>void}){
 const [base,setBase]=useState(row),[mode,setMode]=useState('registered'),[identity,setIdentity]=useState(''),[note,setNote]=useState(''),[document,setDocument]=useState(''),[revision,setRevision]=useState(''),[person,setPerson]=useState(''),[observed,setObserved]=useState(''),[confirmed,setConfirmed]=useState(false),[uncertain,setUncertain]=useState(false);
 const command=useRef<Record<string,unknown>|null>(null);
 const query=useQuery({queryKey:['development-basis-options',base.id],queryFn:()=>api<Record<Kind,Choice[]>>('/v2/development-options/production-basis?dossier_id='+encodeURIComponent(base.id))});
 const choices=query.data?.[kind]??[];
 const save=useMutation({mutationFn:()=>{
  if(!command.current){const selected=choices.find(c=>c.reference_id===identity);command.current={version:base.version,kind,mode,context_hash:base.context_hash,request_key:crypto.randomUUID(),source_note:note.trim(),...(mode==='registered'?{reference_id:identity,reference_version:selected?.reference_version}:{document_ref:document.trim(),document_version:revision.trim(),decided_by:person.trim(),observed_on:observed,confirmed})}}
  return api('/v2/development/'+base.id+'/production-basis','POST',command.current);
 },onSuccess:done,onError:error=>{const status=(error as {status?:number}).status;if(status&&status<500&&status!==408){command.current=null;setUncertain(false)}else setUncertain(true)}});
 const refresh=useMutation({mutationFn:()=>api<Dossier>('/v2/development/'+base.id),onSuccess:async current=>{await query.refetch();setBase(current);setIdentity('');setConfirmed(false);setUncertain(false);command.current=null;save.reset();}});
 const conflict=(save.error as {status?:number}|null)?.status===409;
 const valid=!!base.context_hash&&note.trim().length>=3&&(mode==='registered'?choices.some(c=>c.reference_id===identity):document.trim()&&revision.trim()&&person.trim()&&observed&&confirmed);
 return <GuardedForm draft={{mode,identity,note,document,revision,person,observed,confirmed,uncertain}} busy={save.isPending||refresh.isPending} uncertainResult={uncertain} error={save.error} reviewHref={'/products/development?dossier='+base.id} className={styles.form} onSubmit={()=>save.mutateAsync()}>
  <fieldset disabled={save.isPending||uncertain}><Select label="Основание" value={mode} onChange={e=>setMode(e.target.value)}><option value="registered">Документ в приложении</option><option value="manual">Внешний документ — ручная сверка</option></Select>
   {mode==='registered'?<>{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<Select label="Текущий документ" value={identity} onChange={e=>setIdentity(e.target.value)} required><option value="">Выберите документ</option>{choices.map(c=><option key={c.reference_id} value={c.reference_id}>{c.label} · версия {c.reference_version}</option>)}</Select>}{!query.isPending&&!choices.length&&<p>Подходящих документов нет. <Link className="fat-link" href={kind==='contract'?'/supply/contracts':'/tools/packaging'} target="_blank" rel="noopener noreferrer">Открыть {kind==='contract'?'договоры':'упаковку'}</Link> или выберите ручную сверку внешнего документа.</p>}</>:<><p className={styles.notice}>Вы подтверждаете результат сверки лично. Подлинность и актуальность внешнего документа автоматически не проверяются.</p><label>Документ или ссылка<input value={document} onChange={e=>setDocument(e.target.value)} maxLength={1000} required/></label><label>Версия документа<input value={revision} onChange={e=>setRevision(e.target.value)} maxLength={100} required/></label><label>Кем подписан или утверждён<input value={person} onChange={e=>setPerson(e.target.value)} maxLength={200} required/></label><DateInput label="Дата сверки" value={observed} onChange={e=>setObserved(e.target.value)} required/><label className={styles.check}><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>Подтверждаю, что {kind==='contract'?'договор подписан':'эта версия упаковки утверждена'}</label></>}
   <label>Результат сверки<textarea value={note} onChange={e=>setNote(e.target.value)} rows={3} minLength={3} maxLength={2000} required/></label>
  </fieldset>
  {conflict&&<Button type="button" variant="secondary" disabled={refresh.isPending} onClick={()=>refresh.mutate()}>Обновить основания, сохранив поля</Button>}{refresh.error&&<ErrorState error={refresh.error}/>}
  {uncertain&&<p role="status">Ответ не получен. Повтор использует исходные данные и тот же ключ подтверждения.</p>}{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||refresh.isPending||conflict||!valid}>{uncertain?'Повторить исходный запрос':'Сохранить основание'}</Button>
 </GuardedForm>;
}
