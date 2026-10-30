'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton,Select,ErrorNote,DateInput} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {GuardedForm} from '../../ui/FormGuard';
import {DataTable} from '../../ui/DataTable';
import {calculationRoot,currency,decimal,sixPlaces,type CalculationProduct,type CostLine,type CostVersion,type SourceRow} from './calculations';
import s from './CalculationCenter.module.css';
import {HelpHeading,HelpField} from '../../ui/ContextHelp';

const names:Record<CostLine['kind'],string>={product:'Закупка товара',component:'Компонент набора',packaging:'Упаковка',assembly:'Сборка',freight:'Входящая логистика',other:'Другие затраты'};
const freshLine=(kind:CostLine['kind']='product'):CostLine=>({label:'',kind,quantity:'1',unit_price:'',unit:'шт.',source_ref:''});
export function CalculationCosts({product,asOf,sourceRow,write}:{product:CalculationProduct;asOf:string;sourceRow?:string;write:boolean}){
 const [editorRound,setEditorRound]=useState(0);
 const history=useQuery({queryKey:['calculation-costs',product.id],queryFn:()=>api<{items:CostVersion[]}>(calculationRoot+'/products/'+product.id+'/costs')});
 const source=useQuery({queryKey:['calculation-cost-source',sourceRow],enabled:!!sourceRow,queryFn:()=>api<SourceRow>(calculationRoot+'/rows/'+sourceRow)});
 if(history.isPending||sourceRow&&source.isPending)return <Skeleton/>;
 if(history.error||sourceRow&&source.error)return <ErrorState error={history.error??source.error} retry={()=>{void history.refetch();void source.refetch()}}/>;
 const row=source.data?.sku_id===product.id&&source.data?.status==='linked'?source.data:undefined;
 return <div className={s.workspace}>
  {sourceRow&&!row&&<p role="alert" className={s.warning}>Подтверждённая строка не найдена. Вернитесь к документам и проверьте связь перед сохранением.</p>}
  {write&&(!sourceRow||row)&&<CostEditor key={product.id+':'+editorRound} product={product} asOf={asOf} initial={editorRound===0?row:undefined} expected={history.data?.items[0]?.version??0} another={()=>{void history.refetch().then(()=>setEditorRound(value=>value+1))}}/>}
  <section className={s.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-calculation-costs.29b96735'}}>История стоимости</HelpHeading><p className={s.muted}>Каждая версия сохраняет дату, единицу, состав и источник. Плановая стоимость показывается отдельно от подтверждённой.</p><div className={s.history}>{history.data?.items.map(row=><details key={row.id}><summary>Версия {row.version} · {currency(row.unit_cost)} / {row.unit} · с {row.effective_on} · {row.state==='confirmed'?'подтверждено':'план'}</summary><p>{row.source_ref}</p><CostBreakdown lines={row.lines}/>{row.snapshot.dependencies.length>0&&<p className={s.muted}>Стоимость включает сохранённые версии компонентов: {row.snapshot.dependencies.map(d=>'v'+d.version+' / '+d.unit).join(', ')}</p>}</details>)}</div>{!history.data?.items.length&&<p className={s.empty}>Версий пока нет. Заполните статьи стоимости и укажите источник.</p>}</section>
 </div>;
}

function CostEditor({product,asOf,initial,expected,another}:{product:CalculationProduct;asOf:string;initial?:SourceRow;expected:number;another:()=>void}){
 const client=useQueryClient(),[baseVersion]=useState(expected),[lines,setLines]=useState<CostLine[]>(()=>[{...freshLine(),label:product.name,unit_price:initial?.payload.cost?sixPlaces(initial.payload.cost):''}]);
 const [effective,setEffective]=useState(initial?.payload.effective_on??''),[unit,setUnit]=useState(initial?.payload.unit??''),[state,setState]=useState<'planned'|'confirmed'>('planned'),[source,setSource]=useState(initial?initial.sheet+', строка '+initial.source_line:''),[notice,inline]=useNotice(),[key]=useState(()=>crypto.randomUUID());
 type Payload={expected_version:number;effective_on:string;unit:string;state:string;source_ref:string;source_row_id:string|null;lines:CostLine[];request_key:string};
 const [attempt,setAttempt]=useState<Payload|null>(null);
 const save=useMutation({mutationFn:(body:Payload)=>api<CostVersion>(calculationRoot+'/products/'+product.id+'/costs','POST',body),onSuccess:()=>{notice('Версия стоимости сохранена.');for(const key of ['calculation-overview','calculation-costs','calculation-source-rows','products-costs','finance-overview'])void client.invalidateQueries({queryKey:[key]})},onError:error=>{if([400,422].includes((error as Error&{status?:number}).status??0))setAttempt(null)}});
 const conflict=(save.error as {status?:number})?.status===409;
 const components=useQuery({queryKey:['calculation-overview',asOf],queryFn:()=>api<{items:CalculationProduct[]}>(calculationRoot+'?as_of='+asOf)});
 const [componentError,setComponentError]=useState('');
 async function chooseComponent(index:number,identity:string){if(!identity){setLines(lines.map((line,i)=>i===index?{...line,component_sku_id:null}:line));return}try{const result=await api<{items:CostVersion[]}>(calculationRoot+'/products/'+identity+'/costs');const current=result.items.filter(row=>row.effective_on<=effective&&(state==='planned'||row.state==='confirmed')).sort((a,b)=>b.effective_on.localeCompare(a.effective_on)||b.version-a.version)[0];if(!current)throw new Error('Нет стоимости компонента на выбранную дату. Сначала задайте дату и стоимость компонента.');const item=components.data?.items.find(p=>p.id===identity);setLines(lines.map((line,i)=>i===index?{...line,kind:'component',label:item?.name??line.label,component_sku_id:identity,unit_price:current.unit_cost,unit:current.unit,source_ref:current.source_ref}:line));setComponentError('')}catch(error){setComponentError((error as Error).message)}}
 function edit(index:number,key:keyof CostLine,value:string){setLines(lines.map((line,i)=>i===index?{...line,[key]:value}:line))}
 return <section className={s.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-calculation-costs.7413708d'}}>Состав стоимости</HelpHeading><GuardedForm draft={{lines,effective,unit,state,source}} busy={save.isPending} error={save.error} uncertainResult={!!attempt&&!!save.error&&!conflict} className={s.form} onSubmit={e=>{e.preventDefault();const body=attempt??{expected_version:baseVersion,effective_on:effective,unit,state,source_ref:source,source_row_id:initial?.id??null,lines:lines.map(l=>({...l,quantity:decimal(l.quantity),unit_price:decimal(l.unit_price),source_ref:l.source_ref||source})),request_key:key};setAttempt(body);return save.mutateAsync(body)}}>
  <fieldset disabled={save.isPending||!!attempt}><div className={s.fieldGrid}><DateInput help={{id:'calculation.effective'}} label="Дата действия" type="date" required value={effective} max={state==='confirmed'?asOf:undefined} onChange={e=>setEffective(e.target.value)}/><HelpField help={{id:'calculation.unit'}}>Единица продажи<input required value={unit} maxLength={100} placeholder="Например, набор 6 батончиков" onChange={e=>setUnit(e.target.value)}/></HelpField><Select help={{id:'calculation.cost-state'}} label="Статус стоимости" value={state} onChange={e=>setState(e.target.value as typeof state)}><option value="planned">Плановая</option><option value="confirmed">Подтверждена по документу</option></Select></div><p className={state==='planned'?s.warning:s.muted}>{state==='planned'?'Плановая стоимость не входит в прибыль и в карточку товара. Чтобы цена учитывалась, выберите «Подтверждена по документу».':'Подтверждённая стоимость входит в прибыль с даты действия: продажи до неё считаются по прежней цене.'}</p><HelpField help={{id:'calculation.source-ref'}}>Документ или основание<input required minLength={3} maxLength={1000} value={source} onChange={e=>setSource(e.target.value)}/></HelpField>
   {lines.map((line,index)=><div className={s.costLine} key={index}><div className={s.fieldGrid}><Select label="Статья" value={line.kind} onChange={e=>edit(index,'kind',e.target.value)}>{Object.entries(names).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select><label>Наименование<input required maxLength={200} value={line.label} onChange={e=>edit(index,'label',e.target.value)}/></label><HelpField help={{id:'calculation.norm'}}>Норма расхода<input required inputMode="decimal" value={line.quantity} onChange={e=>edit(index,'quantity',e.target.value)}/></HelpField><HelpField help={{id:'calculation.material-price'}}>Цена за единицу, ₽<input required inputMode="decimal" value={line.unit_price} onChange={e=>edit(index,'unit_price',e.target.value)}/></HelpField><HelpField help={{id:'calculation.norm'}}>Единица материала<input required value={line.unit} maxLength={60} onChange={e=>edit(index,'unit',e.target.value)}/></HelpField><label>Источник статьи<input value={line.source_ref} maxLength={1000} placeholder="Если отличается от общего" onChange={e=>edit(index,'source_ref',e.target.value)}/></label></div>{lines.length>1&&<Button type="button" variant="ghost" onClick={()=>setLines(lines.filter((_,i)=>i!==index))}>Убрать статью {index+1}</Button>}</div>)}
   {lines.map((line,index)=>line.kind==='component'?<Select key={'component-'+index} label={`Товар компонента для статьи ${index+1}`}  value={line.component_sku_id??''} onChange={e=>void chooseComponent(index,e.target.value)}><option value="">Выберите SKU компонента</option>{components.data?.items.filter(p=>p.id!==product.id).map(p=><option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}</Select>:null)}
   <Button type="button" variant="secondary" disabled={lines.length>=100} onClick={()=>setLines([...lines,freshLine('packaging')])}>Добавить упаковку или расход</Button>
  </fieldset>
  <p className={s.muted}>Норма × цена по каждой статье. Если закупочная цена уже включает упаковку, не добавляйте её повторно. Точный итог рассчитывается сервером.</p>
  {componentError&&<ErrorNote>{componentError}</ErrorNote>}{save.error&&<ErrorState error={save.error}/>} {inline}<Button type="submit" disabled={save.isPending||conflict||save.isSuccess}>{save.isPending?'Сохраняем…':attempt&&!save.isSuccess?'Повторить сохранение':'Сохранить версию стоимости'}</Button>{save.isSuccess&&<Button type="button" variant="secondary" onClick={another}>Новая версия стоимости</Button>}{conflict&&<p role="alert">Стоимость изменилась. Сверьте историю и откройте форму заново.</p>}
 </GuardedForm></section>;
}

const breakdownColumns:ColumnDef<CostLine&{amount:string}>[]=[
 {id:'label',header:'Статья',meta:{help:{id:'finance-calculation-costs.7fd6de20'}},cell:({row:{original:l}})=><>{l.label}<small>{names[l.kind]} · {l.source_ref}</small></>},
 {id:'quantity',header:'Норма',meta:{help:{id:'finance-calculation-costs.2b944228'}},cell:({row:{original:l}})=><>{l.quantity} {l.unit}</>},
 {id:'price',header:'Цена',meta:{help:{id:'finance-calculation-costs.367e2792'}},cell:({row})=>currency(row.original.unit_price)},
 {id:'amount',header:'Сумма',meta:{help:{id:'finance-calculation-costs.99d74083'}},cell:({row})=>currency(row.original.amount)}];
export function CostBreakdown({lines}:{lines:(CostLine&{amount:string})[]}){return <DataTable data={lines} columns={breakdownColumns} label="Состав себестоимости" mobileCards sortable={false}/>}
