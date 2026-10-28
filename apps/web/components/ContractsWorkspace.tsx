'use client';
import {useCallback,useEffect,useState} from 'react';
import {api} from '../lib/api';
import {User,date} from '../lib/types';
import {Dialog} from './Dialog';
import {AttachmentsWorkspace} from './AttachmentsWorkspace';
import {Select,Button} from '../ui';
import {HelpHeading} from '../ui/ContextHelp';
type Clause='payment'|'quality'|'liability'|'delivery';
type Deviation={clause:Clause;source_quote:string;comment:string;severe:boolean};
type Contract={id:string;supplier_id:string;supplier_name:string;supplier_status:string;reference:string;title:string;source_text:string;terms:Record<Clause,string>;deviations:Deviation[];status:string;reason:string;approved_by:string|null;signed_reference:string;signed_on:string|null;version:number;history:{action:string;actor:string;at:string;version:number;reason:string}[]};
type Supplier={id:string;name:string;status:string;version:number};
const labels:Record<string,string>={draft:'Черновик',review:'На согласовании',approved:'Согласован внутри команды',rejected:'Отклонён',signed:'Подписание зафиксировано',created:'Создан',edited:'Изменён',submit:'Передан на согласование',approve:'Согласован',reject:'Отклонён',sign:'Подписание зафиксировано'};
const clauses:Record<Clause,string>={payment:'Оплата',quality:'Качество',liability:'Ответственность',delivery:'Поставка'};
type Editor={kind:'edit'|'submit'|'approve'|'reject'|'sign';row?:Contract};
type ContractsWorkspaceProps={user:User;notify?:(message:string)=>void;onChange?:()=>Promise<void>};
export function ContractsWorkspace(props:ContractsWorkspaceProps){
 const resource='';
 const [session,setSession]=useState({user:props.user,resource,key:0});
 if(session.user!==props.user||session.resource!==resource)setSession({user:props.user,resource,key:session.key+1});
 return <ContractsWorkspaceSession key={session.key} {...props}/>;
}
function ContractsWorkspaceSession({user,notify,onChange}:ContractsWorkspaceProps){
 const [rows,setRows]=useState<Contract[]>([]),[suppliers,setSuppliers]=useState<Supplier[]>([]),[editor,setEditor]=useState<Editor|null>(null),[detail,setDetail]=useState<Contract|null>(null),[deviations,setDeviations]=useState<Deviation[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const write=user.permissions.includes('suppliers.write'),manager=user.roles.some(r=>['head','admin'].includes(r));
 const load=useCallback(async()=>{const [r,s]=await Promise.all([api<Contract[]>('/contracts'),api<Supplier[]>('/suppliers')]);setRows(r);setSuppliers(s);},[]);
 useEffect(()=>{let active=true;Promise.all([api<Contract[]>('/contracts'),api<Supplier[]>('/suppliers')]).then(([r,s])=>{if(active){setRows(r);setSuppliers(s);}}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[]);
 function open(e:Editor){setError('');setEditor(e);setDeviations(e.row?.deviations||[]);}
 async function save(event:React.FormEvent<HTMLFormElement>){event.preventDefault();if(!editor)return;const f=new FormData(event.currentTarget);setBusy(true);setError('');try{
  const row=editor.row;
  if(editor.kind==='edit'){
   const terms=Object.fromEntries(Object.keys(clauses).map(k=>[k,String(f.get(k)||'')]));
   const body={supplier_id:row?.supplier_id||f.get('supplier_id'),reference:f.get('reference'),title:f.get('title'),source_text:f.get('source_text'),terms,deviations,...(row?{version:row.version}:{})};
   await api('/contracts'+(row?'/'+row.id:''),row?'PUT':'POST',body);
  }else{
   const supplier=suppliers.find(s=>s.id===row!.supplier_id);
   await api('/contracts/'+row!.id+'/decision','POST',{version:row!.version,action:editor.kind,reason:f.get('reason')||'',signed_reference:f.get('signed_reference')||'',signed_on:f.get('signed_on')||null,activate_supplier:f.get('activate_supplier')==='on',supplier_version:supplier?.version});
  }
  setEditor(null);await load();await onChange?.();notify?.('Договор обновлён');
 }catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 function updateDeviation(index:number,key:keyof Deviation,value:string|boolean){setDeviations(items=>items.map((item,i)=>i===index?{...item,[key]:value}:item));}
 return <>
  <div className="ledger-toolbar"><Button variant="primary" className="primary" disabled={!write||busy||!suppliers.some(s=>s.status!=='blocked')} onClick={()=>open({kind:'edit'})}>Новый договор</Button><p>Ручное сравнение условий и замечаний с цитатами исходного текста. Согласование внутри команды.</p></div>
  {error&&<div className="error" role="alert">{error}</div>}
  <div className="contracts-grid">{rows.map(row=><article className="panel contract-card" key={row.id}><div className="contract-heading"><span className="sample-status">{labels[row.status]}</span><small>Версия {row.version}</small></div><h2>{row.reference} · {row.title}</h2><p>{row.supplier_name}</p><p>{row.deviations.length} замечаний · {row.deviations.filter(d=>d.severe).length} существенных</p>{row.reason&&<p>{row.reason}</p>}{row.signed_on&&<p>Дата подписания: {row.signed_on} · {row.signed_reference}</p>}<div className="row-actions"><Button variant="secondary" className="secondary" onClick={()=>setDetail(row)}>Условия и история</Button>{write&&row.status!=='signed'&&<Button variant="secondary" className="secondary" disabled={busy} onClick={()=>open({kind:'edit',row})}>Редактировать</Button>}{write&&['draft','rejected'].includes(row.status)&&<Button variant="primary" className="primary" disabled={busy} onClick={()=>open({kind:'submit',row})}>На согласование</Button>}{manager&&row.status==='review'&&<><Button variant="primary" className="primary" disabled={busy} onClick={()=>open({kind:'approve',row})}>Согласовать</Button><Button variant="danger" className="secondary" disabled={busy} onClick={()=>open({kind:'reject',row})}>Отклонить</Button></>}{manager&&row.status==='approved'&&<Button variant="primary" className="primary" disabled={busy} onClick={()=>open({kind:'sign',row})}>Зафиксировать подписание</Button>}</div></article>)}</div>
  {!rows.length&&<section className="panel empty">Договоров пока нет. Добавьте поставщика, текст договора и условия для ручной проверки.</section>}
  {detail&&<Dialog title={detail.reference+' · '+detail.title} onClose={()=>setDetail(null)}><AttachmentsWorkspace user={user} objectType="contract" objectId={detail.id} objectVersion={detail.version} onChange={async()=>{const updated=await api<Contract[]>('/contracts');setRows(updated);setDetail(updated.find(row=>row.id===detail.id)||null);await onChange?.();}}/><dl className="contract-terms">{(Object.keys(clauses) as Clause[]).map(k=><div key={k}><dt>{clauses[k]}</dt><dd>{detail.terms[k]}</dd></div>)}</dl><HelpHeading as="h3" help={{id:'contracts-workspace.2852212b'}}>Ручные замечания</HelpHeading>{detail.deviations.map((d,i)=><div className="contract-deviation" key={i}><strong>{clauses[d.clause]}{d.severe?' · существенное':''}</strong><blockquote>{d.source_quote}</blockquote><p>{d.comment}</p></div>)}{!detail.deviations.length&&<p>Замечания не внесены. Это не подтверждает полноту проверки.</p>}<details><summary>Исходный текст договора</summary><pre className="contract-source">{detail.source_text}</pre></details><HelpHeading as="h3" help={{id:'contracts-workspace.d5fec747'}}>История</HelpHeading>{detail.history.map(h=><p key={h.version}>{labels[h.action]} · {date(h.at)} · {h.actor}{h.reason&&' · '+h.reason}</p>)}</Dialog>}
  {editor&&<Dialog title={editor.kind==='edit'?(editor.row?'Редактировать договор':'Новый договор'):labels[editor.kind]} onClose={()=>setEditor(null)}><form onSubmit={save}><div className="operation-fields">
   {editor.kind==='edit'&&<><Select label="Поставщик" name="supplier_id" disabled={!!editor.row} defaultValue={editor.row?.supplier_id} required>{suppliers.filter(s=>s.status!=='blocked'||s.id===editor.row?.supplier_id).map(s=><option value={s.id} key={s.id}>{s.name}</option>)}</Select><label>Реквизиты договора<input name="reference" required minLength={3} maxLength={200} defaultValue={editor.row?.reference}/></label><label>Название<input name="title" required minLength={3} maxLength={200} defaultValue={editor.row?.title}/></label><label>Исходный текст<textarea className="contract-source-input" name="source_text" required minLength={10} maxLength={100000} defaultValue={editor.row?.source_text}/></label>{(Object.keys(clauses) as Clause[]).map(k=><label key={k}>{clauses[k]} · условия для проверки<textarea name={k} required minLength={3} maxLength={4000} defaultValue={editor.row?.terms[k]}/></label>)}<HelpHeading as="h3" help={{id:'contracts-workspace.91ade9f4'}}>Замечания проверяющего</HelpHeading>{deviations.map((d,i)=><fieldset className="contract-deviation" key={i}><legend>Замечание {i+1}</legend><Select label="Раздел" value={d.clause} onChange={e=>updateDeviation(i,'clause',e.target.value)}>{(Object.keys(clauses) as Clause[]).map(k=><option key={k} value={k}>{clauses[k]}</option>)}</Select><label>Точная цитата из исходного текста<textarea required minLength={3} maxLength={2000} value={d.source_quote} onChange={e=>updateDeviation(i,'source_quote',e.target.value)}/></label><label>Комментарий<textarea required minLength={3} maxLength={2000} value={d.comment} onChange={e=>updateDeviation(i,'comment',e.target.value)}/></label><label className="contract-checkbox"><input type="checkbox" checked={d.severe} onChange={e=>updateDeviation(i,'severe',e.target.checked)}/>Существенное замечание</label><button type="button" className="fat-button fat-button-danger secondary" onClick={()=>setDeviations(items=>items.filter((_,n)=>n!==i))}>Удалить замечание</button></fieldset>)}<Button variant="secondary" className="secondary" type="button" disabled={deviations.length>=50} onClick={()=>setDeviations(items=>[...items,{clause:'payment',source_quote:'',comment:'',severe:false}])}>Добавить замечание</Button>{editor.row&&<p>Изменение сбросит согласование и вернёт договор в черновик.</p>}</>}
   {editor.kind==='submit'&&<p>Руководитель получит задачу ручного согласования. Внесено замечаний: {editor.row!.deviations.length}.</p>}
   {editor.kind==='approve'&&<p>Подтвердите внутреннее согласование текущей версии. Существенных замечаний: {editor.row!.deviations.filter(d=>d.severe).length}. Это действие не подписывает договор.</p>}
   {['approve','reject'].includes(editor.kind)&&<label>Обоснование<textarea name="reason" required={editor.kind==='reject'} minLength={editor.kind==='reject'?3:undefined} maxLength={2000}/></label>}
   {editor.kind==='sign'&&<><p>Зафиксируйте факт подписания вне приложения. Электронная подпись и отправка документов не выполняются.</p><label>Реквизиты подписанного экземпляра<input name="signed_reference" required minLength={3} maxLength={200}/></label><label>Фактическая дата подписания<input type="date" name="signed_on" required max={new Date().toISOString().slice(0,10)}/></label>{editor.row!.supplier_status==='contract'&&<label className="contract-checkbox"><input type="checkbox" name="activate_supplier"/>Перевести поставщика с этапа «Договор» в «Активен»</label>}</>}
  </div>{error&&<div className="error" role="alert">{error}</div>}<Button variant="primary" className="primary" type="submit" disabled={busy}>Сохранить</Button></form></Dialog>}
 </>;
}
