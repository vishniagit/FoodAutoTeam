'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {productHref} from '../../lib/productContext';
import {productWorkspaceHref} from '../products/productWorkspace';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSupplyRequest} from './useSupplyRequest';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select} from '../../ui';
import list from './SupplyOperations.module.css';
import {SupplyDialog as Dialog,SupplySummary,SupplyToolbar,useSupplyGuard,useSupplyScope,supplyMatches} from './SupplyWorkspace';
import styles from './Suppliers.module.css';
import own from './Lots.module.css';
import {ProductScope} from '../products/ProductScope';
import {Upload} from 'lucide-react';
import {useNotice} from '../../ui/Toast';
type Disposal={id:string;version:number;reference:string;quantity:number;reason:string;way:string;status:string;status_name:string;actions:('approve'|'reject'|'execute')[]};
type Lot={id:string;version:number;lot:string;state:'ok'|'soon'|'expired'|'quarantine'|'empty';sku_id:string;sku_name:string;sku_code:string;supplier:string;order_id:string;received_on:string;
 received:number;defective:number;remaining:number;expires_on:string;days_left:number;life_left:number;quarantine_reason:string;note:string;cost:{unit:string;status:string}|null;actions:('quarantine'|'release'|'dispose')[];disposals:Disposal[]};
type Data={items:Lot[];summary:{soon:number;expired:number;quarantine:number;ok:number;pending:number};soon_days:number;today:string;can:{write:boolean;approve:boolean;costs:boolean}};
type Ask={lot:Lot;kind:'quarantine'|'release'|'dispose'}|{lot:Lot;disposal:Disposal;kind:'approve'|'reject'|'execute'};
const STATE:Record<Lot['state'],[string,'neutral'|'warning'|'success'|'error']>={ok:['В запасе','success'],soon:['Скоро истекает','warning'],expired:['Срок истёк','error'],quarantine:['Карантин','error'],empty:['Закончилась','neutral']};
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short',year:'numeric'});
/** Words for the days left until the expiry date. */
export function left(days:number){if(days<0)return `истёк ${-days} дн. назад`;if(days===0)return 'истекает сегодня';return `осталось ${days} дн.`;}
/** Units still free to write off: the remainder minus open write-off requests. */
export function free(l:{remaining:number;disposals:{quantity:number;status:string}[]}){return Math.max(0,l.remaining-l.disposals.filter(d=>d.status==='pending'||d.status==='approved').reduce((s,d)=>s+d.quantity,0));}
/** A request number people can read: СП-ГГММДД-xxxx. */
export function reference(today:string,seed:string){return 'СП-'+today.slice(2).replace(/-/g,'')+'-'+seed.slice(0,4).toUpperCase();}
/** Lots on the own warehouse by shelf life, quarantine and write-offs. */
export function Lots(props:{lot?:string;disposal?:string;sku?:string}={}){const scope=useSupplyScope();return <LotsWorkspace key={scope+'|'+(props.sku??'all')+':'+(props.lot??'')+':'+(props.disposal??'')} {...props}/>;}
function LotsWorkspace({lot,disposal,sku}:{lot?:string;disposal?:string;sku?:string}={}){const scope=useSupplyScope(),params=useSearchParams(),client=useQueryClient();const [proof,setProof]=useState<Lot|null>(null);const focus=!!(lot||disposal);const [view,setView]=useState(focus||sku?'all':'attention');const [ask,setAsk]=useState<Ask|null>(null);const [q,setQ]=useState('');
 const query=useQuery({queryKey:['lots',scope],queryFn:()=>api<Data>('/v2/supply/lots')});
 const header=<EntityHeader title="Партии и сроки годности" description="Что осталось от каждой принятой партии, сколько срока годности осталось, карантин и списания" action={<Link className="fat-button fat-button-secondary" href={sku?'/supply/orders?sku='+encodeURIComponent(sku):'/supply/orders'}>Заказы поставщикам</Link>}/>;
 if(query.isPending)return <>{header}{sku&&<ProductScope sku={sku}/>}<Skeleton/></>;
 if(!query.data)return <>{header}{sku&&<ProductScope sku={sku}/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data,items=all.items.filter(item=>(!sku||item.sku_id===sku)&&(!focus||item.id===lot||item.disposals.some(x=>x.id===disposal)));
 const units=(state:Lot['state'])=>items.filter(item=>item.state===state).reduce((sum,item)=>sum+item.remaining,0);
 const d={...all,items,summary:sku||focus?{soon:units('soon'),expired:units('expired'),quarantine:units('quarantine'),ok:units('ok'),pending:items.reduce((sum,item)=>sum+item.disposals.filter(x=>['pending','approved'].includes(x.status)).length,0)}:all.summary},s=d.summary;
 const groups:[string,string,(l:Lot)=>boolean][]=[['attention','Требуют внимания',l=>l.state==='soon'||l.state==='expired'||l.state==='quarantine'||l.disposals.some(x=>x.status==='pending'||x.status==='approved')],
  ['stock','Доступны к отгрузке',l=>l.state==='ok'||l.state==='soon'],['quarantine','Карантин',l=>l.state==='quarantine'],['expired','Просрочены',l=>l.state==='expired'],['empty','Закончились',l=>l.state==='empty'],['all','Все',()=>true]];
 const shown=d.items.filter(l=>!focus||l.id===lot||l.disposals.some(x=>x.id===disposal)).filter(l=>focus||!sku||l.sku_id===sku).filter(groups.find(g=>g[0]===view)![2]).filter(l=>supplyMatches(q,l.sku_name,l.sku_code,l.lot,l.supplier));
 return <>{header}{sku&&<ProductScope sku={sku}/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {(!sku||d.items.length>0)&&<SupplySummary items={[{label:`Истекают за ${d.soon_days} дней, шт.`,value:s.soon,tone:'warning'},{label:'Срок истёк, шт.',value:s.expired,tone:'error'},{label:'На карантине, шт.',value:s.quarantine,tone:'error'},{label:'Годный запас, шт.',value:s.ok,tone:'success'},{label:'Заявок на списание',value:s.pending,tone:'warning'}]}/>}
  {focus&&<p className="fat-muted">Показана одна партия · <Link className="fat-link" href="/supply/lots">все партии</Link></p>}
  {!focus&&sku&&<p className="fat-muted">Партии одного товара · <Link className="fat-link" href="/supply/lots">все партии</Link></p>}
  <SupplyToolbar label="Поиск партии" placeholder="Товар, партия или поставщик" search={q} onSearch={setQ} view={view} onView={setView} views={groups.map(([k,label,f])=>[k,label,d.items.filter(f).length])} shown={shown.length} total={d.items.length} initialView={focus||sku?'all':'attention'} reset={()=>{setQ('');setView(focus||sku?'all':'attention')}}/>
  <details className={own.flowHelp}><summary>Карантин, списание и остаток — в чём разница</summary><p className="fat-muted">Партия появляется при приёмке заказа поставщика. Сомнительную партию переводят на карантин — её нельзя отгружать. Списывают партию на карантине или с истёкшим сроком: заявку согласует и проводит руководитель, остаток товара уменьшается.</p></details>
  {shown.length?<ul className={list.list}>{shown.map(l=>{const [label,tone]=STATE[l.state];return <li key={l.id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={productHref(l.sku_id,params,'stock')}><strong>{l.sku_name}</strong></Link><Badge tone={tone}>{label}</Badge></div>
   <small className={list.meta}><span>Партия {l.lot}</span><span>{l.sku_code}</span><Link className="fat-link" href={'/supply/orders/'+l.order_id}>{l.supplier}</Link><span>Принята {day(l.received_on)}</span></small>
   <div className={own.life}><div className={own.bar} data-state={l.state} role="img" aria-label={`Осталось ${l.life_left} % срока годности`}><span style={{width:l.life_left+'%'}}/></div>
    <small>Годен до {day(l.expires_on)} · {left(l.days_left)} · {l.life_left} % срока</small></div>
   <small className={own.counts}><span>Остаток <b>{l.remaining}</b> из {l.received}</span>{l.defective>0&&<span>Брак при приёмке <b>{l.defective}</b></span>}{d.can.costs&&<Link className="fat-link" href={productWorkspaceHref('/finance/lot-costs?lot='+encodeURIComponent(l.id),l.sku_id,params)}>{l.cost?`Себестоимость ${Number(l.cost.unit).toLocaleString('ru-RU',{minimumFractionDigits:2})} ₽/шт.${l.cost.status==='draft'?' (черновик)':''}`:'Себестоимость не рассчитана'}</Link>}</small>
   <p className={own.next}>Следующий шаг: {l.disposals.some(x=>x.status==='pending')?'руководителю нужно рассмотреть заявку на списание.':l.disposals.some(x=>x.status==='approved')?'проведите согласованное списание по подтверждающему документу.':l.state==='expired'?'оформите списание просроченного остатка.':l.state==='quarantine'?'проверьте качество: верните годное в запас или оформите списание.':l.state==='soon'?'проверьте срок: успеет ли товар продаться и пройти приёмку площадки.':l.state==='empty'?'партия израсходована; история остаётся доступна.':'партия доступна; планируйте отгрузку с учётом срока годности.'}</p>
   {l.quarantine_reason&&<p className={own.warn}>Карантин: {l.quarantine_reason}</p>}
   {l.disposals.length>0&&<ul className={styles.history}>{l.disposals.map(x=><li key={x.id}><b>{x.reference}</b> · {x.way.toLowerCase()} {x.quantity} шт. · {x.status_name} · {x.reason}
    {x.actions.map(a=><button key={a} type="button" className={"fat-link-button "+(own.link)} onClick={()=>setAsk({lot:l,disposal:x,kind:a})}>{{approve:'согласовать',reject:'отклонить',execute:'провести'}[a]}</button>)}</li>)}</ul>}
  </div><div className={list.actions}>{l.actions.map(a=><Button key={a} variant={a==='dispose'?'primary':'secondary'} onClick={()=>setAsk({lot:l,kind:a})}>{{quarantine:'На карантин',release:'Вернуть в запас',dispose:'Списать'}[a]}</Button>)}<Button variant="secondary" onClick={()=>setProof(l)}>Фото и штрихкод</Button></div></li>;})}</ul>
   :<EmptyState title={d.items.length?'Партий по этому фильтру нет':'Партий пока нет'} description={d.items.length?'Проверьте другие состояния или сбросьте поиск.':'Партии появятся после приёмки заказов поставщикам.'} action={d.items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all');}}>Показать все партии</Button>:<Link className="fat-button fat-button-secondary" href={sku?'/supply/orders?sku='+encodeURIComponent(sku):'/supply/orders'}>Перейти к приёмке заказов</Link>}/>}
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={ask?{quarantine:'Карантин партии',release:'Вернуть в запас',dispose:'Заявка на списание',approve:'Согласовать списание',reject:'Отклонить списание',execute:'Провести списание'}[ask.kind]:''}>
   {ask&&<Form ask={ask} today={d.today} done={()=>{setAsk(null);for(const key of ['lots','products','product-stock','product-supply','supply-recommendations','supply-warehouse','tasks-v2','day'])void client.invalidateQueries({queryKey:[key]});}}/>}</Dialog>
  <Dialog open={!!proof} onOpenChange={o=>{if(!o)setProof(null);}} title={'Подтверждение приёмки · партия '+(proof?.lot??'')}>{proof&&<Evidence lot={proof}/>}</Dialog>
 </>;}
type Proof={context:{receipt_version:number;sku_version:number;registered_ean:string|null;sku_name:string};items:{id:string;attachment_id:string|null;note:string;created_at:string;snapshot:{barcode?:{state?:string;value?:string}|null}}[];
 photos:{id:string;file_name:string;size:number}[];can_record:boolean};
const STATES:Record<string,string>={matched:'штрихкод совпал с товаром',mismatch:'штрихкод не совпал с товаром',invalid:'штрихкод не похож на EAN-13',unavailable:'у товара нет штрихкода в карточке'};
/** Reads a picked photo as base64 without the data URL prefix. */
export function base64(dataUrl:string){const i=dataUrl.indexOf(',');return i>=0?dataUrl.slice(i+1):dataUrl;}
function Evidence({lot}:{lot:Lot}){const scope=useSupplyScope(),client=useQueryClient();
 const query=useQuery({queryKey:['receipt-evidence',scope,lot.id],queryFn:()=>api<Proof>('/receipt-evidence/'+lot.id)});
 const [v,setV]=useState({barcode:'',note:'',file:null as null|{name:string;type:string;data:string}});const [check,setCheck]=useState<string|null>(null);const [notice,inline]=useNotice(),[fileError,setFileError]=useState(''),[reading,setReading]=useState(false);
 const preview=useMutation({mutationFn:()=>api<{state:string}>('/receipt-evidence/'+lot.id+'/barcode-preview','POST',{barcode:v.barcode.trim()}),onSuccess:r=>setCheck(r.state)});
 const identity=useSupplyRequest();
 const save=useMutation({mutationFn:()=>api('/receipt-evidence/'+lot.id+'/record','POST',identity({receipt_version:query.data!.context.receipt_version,sku_version:query.data!.context.sku_version,note:v.note.trim(),
  barcode:v.barcode.trim()||null,...(v.file?{file_name:v.file.name,mime_type:v.file.type,content_base64:v.file.data}:{})})),onSuccess:()=>{notice('Подтверждение сохранено.');setV({barcode:'',note:'',file:null});setCheck(null);void client.invalidateQueries({queryKey:['receipt-evidence',scope,lot.id]});}});
 useSupplyGuard(v,save.isPending||reading||preview.isPending);
 const pick=(f:File|undefined)=>{if(!f||reading||save.isPending)return;setFileError('');notice('');if(!['image/png','image/jpeg'].includes(f.type)){setFileError('Поддерживаются только PNG и JPEG.');return;}if(!f.size||f.size>5*1024*1024){setFileError('Выберите непустой файл до 5 МБ.');return;}setReading(true);const r=new FileReader();r.onload=()=>{setV(x=>({...x,file:{name:f.name,type:f.type,data:base64(String(r.result))}}));setReading(false);};r.onerror=()=>{setReading(false);setFileError('Не удалось прочитать файл. Выберите его повторно.');};r.readAsDataURL(f);};
 if(query.isPending)return <Skeleton/>;if(!query.data)return <ErrorState error={query.error}/>;
 const d=query.data,photo=(id:string|null)=>d.photos.find(p=>p.id===id);
 return <div className={own.form}>
  <p><b>{d.context.sku_name}</b> · партия {lot.lot} · штрихкод в карточке: {d.context.registered_ean??'не указан'}</p>
  {d.items.length>0?<ul className={styles.history}>{d.items.map(i=><li key={i.id}>{new Date(i.created_at).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})} · {i.note}
   {i.snapshot?.barcode?.state&&<> · {STATES[i.snapshot.barcode.state]??i.snapshot.barcode.state}</>}{photo(i.attachment_id)&&<> · <a className="fat-link" href={'/api/receipt-evidence/'+lot.id+'/photos/'+i.attachment_id+'/download'}>фото</a></>}</li>)}</ul>
   :<p className="fat-muted">Подтверждений приёмки ещё нет.</p>}
  {d.can_record&&<form className={own.form} onSubmit={e=>{e.preventDefault();if(!save.isPending&&!reading){notice('');save.mutate();}}}><fieldset className={list.fields} disabled={save.isPending}>
   <div className={own.tools}><HelpField help={{id:'receipt.evidence'}}>Штрихкод с упаковки<input value={v.barcode} inputMode="numeric" maxLength={13} onChange={e=>{setV({...v,barcode:e.target.value});setCheck(null);}} placeholder="13 цифр"/></HelpField>
    <Button type="button" variant="secondary" disabled={!v.barcode.trim()||preview.isPending} onClick={()=>preview.mutate()}>Проверить</Button></div>
   {preview.error&&<ErrorState error={preview.error}/>}{check&&<p className={check==='matched'?own.okLine:own.warn}>{STATES[check]??check}</p>}
   <HelpField help={{id:'receipt.evidence'}} className="fat-upload">Фото акта или упаковки<span className="fat-button fat-button-secondary"><Upload size={16} aria-hidden="true"/>Выбрать файл</span><input className="fat-sr" type="file" accept="image/png,image/jpeg" disabled={reading||save.isPending} onChange={e=>{pick(e.target.files?.[0]);e.target.value='';}}/></HelpField>
   {reading&&<p role="status">Читаем файл…</p>}{fileError&&<p role="alert" className={own.warn}>{fileError}</p>}{v.file&&<div className="fat-row"><span className={own.fileNote}>Выбрано: {v.file.name}</span><Button type="button" variant="ghost" onClick={()=>setV({...v,file:null})}>Убрать файл</Button></div>}
   <HelpField help={{id:'receipt.evidence'}}>Что подтверждаем<textarea rows={2} value={v.note} onChange={e=>setV({...v,note:e.target.value})} required minLength={3} maxLength={2000} placeholder="Например: пересчитали коробки, упаковка целая"/></HelpField>
   {!v.barcode.trim()&&!v.file&&<p className="fat-muted">Нужен штрихкод или фото.</p>}
   {save.error&&<ErrorState error={save.error}/>}{inline}
   <Button type="submit" disabled={save.isPending||reading||(!v.barcode.trim()&&!v.file)}>Сохранить подтверждение</Button></fieldset></form>}
 </div>;}
function Form({ask,today,done}:{ask:Ask;today:string;done:()=>void}){const l=ask.lot,max=free(l);
 const [v,setV]=useState({reason:'',quantity:String(max),way:'destruction',doc:''});
 const [disposalReference]=useState(()=>reference(today,crypto.randomUUID()));
 const save=useMutation({mutationFn:()=>{if(ask.kind==='quarantine'||ask.kind==='release')return api('/inventory/lots/'+l.id+'/quarantine','PUT',{version:l.version,active:ask.kind==='quarantine',reason:v.reason.trim()});
  if(ask.kind==='dispose')return api('/inventory/disposals','POST',{reference:disposalReference,receipt_id:l.id,receipt_version:l.version,quantity:Number(v.quantity),reason:v.reason.trim(),disposition:v.way});
  if(!('disposal' in ask))throw new Error('Заявка не выбрана');
  return api('/inventory/disposals/'+ask.disposal.id,'PATCH',{version:ask.disposal.version,action:ask.kind,reason:v.reason.trim(),execution_reference:v.doc.trim()});},onSuccess:done});
 useSupplyGuard(v,save.isPending);
 return <form onSubmit={e=>{e.preventDefault();if(!save.isPending)save.mutate();}}><fieldset className={list.fields} disabled={save.isPending}>
  <p><b>{l.sku_name}</b> · партия {l.lot} · остаток {l.remaining} шт. · годен до {day(l.expires_on)}</p>
  {ask.kind==='quarantine'&&<p className="fat-muted">Партию нельзя будет отгружать, закупщику придёт задача разобраться.</p>}
  {ask.kind==='dispose'&&<><div className={styles.pair}><HelpField help={{id:'receipt.writeoff'}}>Сколько списать, шт.<input type="number" min={1} max={max} value={v.quantity} onChange={e=>setV({...v,quantity:e.target.value})} required/></HelpField>
   <Select label="Как" value={v.way} onChange={e=>setV({...v,way:e.target.value})}><option value="destruction">Уничтожение</option><option value="supplier_return">Возврат поставщику</option><option value="other">Другое</option></Select></div>
   <p className="fat-muted">Руководитель получит задачу согласовать списание. Остаток уменьшится, когда списание проведут.</p></>}
  {'disposal' in ask&&<p>Заявка {ask.disposal.reference}: {ask.disposal.way.toLowerCase()} {ask.disposal.quantity} шт. — {ask.disposal.reason}</p>}
  {ask.kind==='execute'&&<HelpField help={{id:'receipt.writeoff'}}>Подтверждающий документ<input value={v.doc} onChange={e=>setV({...v,doc:e.target.value})} required minLength={3} maxLength={200} placeholder="Например: акт уничтожения 12"/></HelpField>}
  <label>{ask.kind==='quarantine'?'Почему на карантин':ask.kind==='release'?'Почему партия годная':ask.kind==='dispose'?'Причина списания':'Комментарий'}<textarea rows={2} value={v.reason} onChange={e=>setV({...v,reason:e.target.value})} required minLength={3} maxLength={2000}/></label>
  {save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending}>{{quarantine:'Перевести на карантин',release:'Вернуть в запас',dispose:'Создать заявку',approve:'Согласовать',reject:'Отклонить',execute:'Провести списание'}[ask.kind]}</Button></fieldset></form>;}

import {HelpField} from '../../ui/ContextHelp';
