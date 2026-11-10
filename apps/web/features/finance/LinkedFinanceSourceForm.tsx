'use client';
import {useState} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,DateInput} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import type {CashDictionary} from './cash';
import {linkedSourcesRoot,linkedSheetProfiles,teamFinanceUrl,type LinkedFinanceSource,type LinkedSourceBody} from './linkedFinanceSources';
import s from './LinkedFinanceSources.module.css';

export function LinkedFinanceSourceForm({source,accounts=[],dictionary,imports=[],onSaved}:{source?:LinkedFinanceSource;accounts?:string[];dictionary:CashDictionary;imports?:{id:string;name:string}[];onSaved:(source:LinkedFinanceSource)=>void}){
 const [base]=useState(source);
 const [name,setName]=useState(source?.name??'Финансы команды'),[url,setUrl]=useState(source?.url??''),[sheets,setSheets]=useState(source?.selected_sheets??linkedSheetProfiles.map(sheet=>sheet.name)),[mapping,setMapping]=useState<Record<string,string>>(source?.account_mapping??{}),[legacy,setLegacy]=useState('');
 const [time,setTime]=useState(source?String(source.schedule.hour).padStart(2,'0')+':'+String(source.schedule.minute).padStart(2,'0'):'09:00'),[validation,setValidation]=useState('');
 const availableAccounts=[...new Set([...accounts,...Object.keys(mapping)])];
 const save=useMutation({mutationFn:async()=>{
  let parsed:URL;try{parsed=new URL(url)}catch{throw new Error('Вставьте ссылку на Google-таблицу')}
  if(parsed.protocol!=='https:'||parsed.hostname!=='docs.google.com'||!/^\/spreadsheets\/(?:u\/\d+\/)?d\/[A-Za-z0-9_-]+/.test(parsed.pathname))throw new Error('Нужна ссылка https://docs.google.com/spreadsheets/d/…');
  if(!name.trim()||!sheets.length||!/^([01]\d|2[0-3]):[0-5]\d$/.test(time))throw new Error('Укажите название, время и хотя бы один лист');
  const [hour,minute]=time.split(':').map(Number);
  const body:LinkedSourceBody={name:name.trim(),url:url.trim(),selected_sheets:sheets,private:true,profile:'team_finance_v1',account_mapping:Object.fromEntries(Object.entries(mapping).filter(([,value])=>value)),schedule:{hour,minute,timezone:'Europe/Moscow'},...(!base&&legacy?{legacy_import_id:legacy}:{})};
  const result=await api<LinkedFinanceSource>(linkedSourcesRoot+(base?'/'+base.id:''),base?'PATCH':'POST',{...body,...(base?{version:base.version}:{})});
  return result;
 },onSuccess:onSaved});
 return <GuardedForm className={s.form} draft={{name,url,sheets,mapping,legacy,time}} busy={save.isPending} error={save.error} clean={save.isSuccess} onSubmit={async()=>{setValidation('');await save.mutateAsync()}}>
  <div className={s.notice}>По ссылке будут прочитаны выбранные листы. Таблица сохранится как источник; её содержимое не меняется. Первая проверка подготовит сравнение, которое нужно принять отдельно.</div>
  <label>Название источника<input required minLength={3} maxLength={200} value={name} onChange={event=>setName(event.target.value)} autoComplete="off"/></label>
  <label>Ссылка на Google-таблицу<input type="url" required value={url} readOnly={!!base?.initial_accepted_at} onChange={event=>setUrl(event.target.value)} maxLength={2000} placeholder="https://docs.google.com/spreadsheets/d/…/edit" autoComplete="off" spellCheck={false}/></label>
  {!base&&<Button type="button" variant="secondary" onClick={()=>setUrl(teamFinanceUrl)}>Использовать финансовую таблицу команды</Button>}
  {base?.initial_accepted_at&&<p className={s.muted}>Для другой таблицы подключите отдельный источник.</p>}
  <fieldset><legend>Какие данные читать</legend><div className={s.sheets}>{linkedSheetProfiles.map(sheet=><label key={sheet.name} className={s.check}><input type="checkbox" checked={sheets.includes(sheet.name)} onChange={event=>setSheets(current=>event.target.checked?[...current,sheet.name]:current.filter(name=>name!==sheet.name))}/><span><strong>{sheet.title}</strong><small>Лист «{sheet.name}». {sheet.note}.</small></span></label>)}</div></fieldset>
  <DateInput label="Время ежедневной проверки, Москва" type="time" required step={60} value={time} onChange={event=>setTime(event.target.value)}/>
  <p className={s.muted}>Ежедневная проверка начнётся после отдельного подтверждения. Новые строки с известными правилами будут поступать автоматически; изменения уже учтённых сумм потребуют решения.</p>
  {!base&&imports.length>0&&<Select label="Связать с ранее загруженным документом" value={legacy} onChange={event=>setLegacy(event.target.value)}><option value="">Это новый документ</option>{imports.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</Select>}
  {!base&&imports.length>0&&<p className={s.muted}>Если эта таблица уже загружалась, выберите её прежний документ для сверки существующих строк.</p>}
  {availableAccounts.length>0&&<fieldset><legend>Счета из документа</legend><div className={s.form}>{availableAccounts.map(account=><Select key={account} label={'Счёт системы для «'+account+'»'} value={mapping[account]??(dictionary.accounts.some(item=>item.code===account)?account:'')} onChange={event=>setMapping(current=>({...current,[account]:event.target.value}))}><option value="">Нужно выбрать счёт</option>{dictionary.accounts.map(item=><option key={item.code} value={item.code}>{item.name}</option>)}</Select>)}</div><p className={s.muted}>Счёт из таблицы должен соответствовать счёту в журнале. Неизвестные счета останутся на проверке.</p></fieldset>}
  {!availableAccounts.length&&<p className={s.muted}>Счета появятся в первом сравнении. При необходимости свяжите их со счетами системы до применения.</p>}
  {validation&&<p role="alert">{validation}</p>}{save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending||!sheets.length||(save.error as {status?:number}|null)?.status===409}>{save.isPending?'Готовим проверку…':base?'Сохранить и проверить':'Подключить и подготовить сравнение'}</Button>
 </GuardedForm>;
}
