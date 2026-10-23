'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {invalidateProductFacts} from '../../lib/productQueries';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import workspace from './ProductWorkspace.module.css';
import {ProductGuide} from './ProductGuide';
import {ProductScope} from './ProductScope';
import {scopedItems,stateCounts} from '../../lib/productContext';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select} from '../../ui';
import list from './Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import {HelpHeading,ContextHelp} from '../../ui/ContextHelp';
type Values={ingredients:string|null;allergens:string[]|null;energy_kcal:string|null;protein_g:string|null;fat_g:string|null;carbs_g:string|null;net_weight_g:string|null;shelf_life_days:number|null;
 storage:string|null;manufacturer_name:string|null;manufacturer_address:string|null;source_note:string|null;facts_confirmed:boolean};
type Item=Values&{sku_id:string;name:string;code:string;category:string;version:number;state:'empty'|'partial'|'unconfirmed'|'complete';missing:string[];missing_names:string[];energy_gap:number|null};
type Data={items:Item[];summary:Record<Item['state'],number>;allergens:string[];can:{write:boolean}};
const STATE:Record<Item['state'],[string,'neutral'|'warning'|'success'|'error']>={empty:['Не заполнено','error'],partial:['Заполнено частично','warning'],unconfirmed:['Ждёт подтверждения','warning'],complete:['Заполнено','success']};
const COMMON=['Глютен','Молоко','Яйца','Орехи','Арахис','Соя','Кунжут','Рыба','Ракообразные','Моллюски','Горчица','Сельдерей','Люпин','Диоксид серы'];
/** Energy per 100 g from protein, fat and carbohydrates: 4, 9 and 4 kcal per gram. */
export function energy(p:string,f:string,c:string){if([p,f,c].some(x=>String(x??'').trim()===''))return null;const n=[p,f,c].map(x=>Number(String(x).replace(',','.')));if(n.some(x=>!Number.isFinite(x)||x<0||x>100))return null;return Math.round(n[0]*4+n[1]*9+n[2]*4);}
/** Problems a person should see before saving: grams over 100 and energy far from the nutrients. */
export function check(v:{energy_kcal:string;protein_g:string;fat_g:string;carbs_g:string}){const out:string[]=[];const g=[v.protein_g,v.fat_g,v.carbs_g].map(x=>Number(String(x||0).replace(',','.')));
 if(g.reduce((s,x)=>s+x,0)>100)out.push('Белков, жиров и углеводов вместе больше 100 г на 100 г продукта');
 const e=energy(v.protein_g,v.fat_g,v.carbs_g);if(e!==null&&v.energy_kcal){const gap=Math.abs(Number(v.energy_kcal.replace(',','.'))-e)/Math.max(1,e);if(gap>0.15)out.push(`Энергия ${v.energy_kcal} ккал заметно расходится с расчётом по БЖУ: ${e} ккал`);}
 return out;}
type FoodNumbers={energy_kcal:string;protein_g:string;fat_g:string;carbs_g:string;net_weight_g:string;shelf_life_days:string};
export function numberProblems(v:FoodNumbers){
 const out:Partial<Record<keyof FoodNumbers,string>>={};
 const rules:[keyof FoodNumbers,string,number,number][]=[['energy_kcal','Энергия',0,10000],['protein_g','Белки',0,100],['fat_g','Жиры',0,100],['carbs_g','Углеводы',0,100],['net_weight_g','Вес нетто',0,10000000],['shelf_life_days','Срок годности',1,3650]];
 for(const [key,label,min,max]of rules){const raw=v[key].trim();if(!raw)continue;const integer=key==='shelf_life_days',n=Number(raw.replace(',','.'));
  if(!(integer?/^\d+$/:/^\d+(?:[.,]\d{1,2})?$/).test(raw)||!Number.isFinite(n)||n<min||n>max||key==='net_weight_g'&&n===0)out[key]=label+': '+(integer?'целое число от 1 до 3650':key==='net_weight_g'?'положительное число до 10 000 000, до двух знаков после запятой':'число от '+min+' до '+max+', до двух знаков после запятой');
 }
 return out;
}
/** Food information by product: what is filled in, missing and confirmed. */
export function Specs(props:{sku?:string}={}){return <SpecsWorkspace key={props.sku??'all'} {...props}/>;}
function SpecsWorkspace({sku}:{sku?:string}={}){const client=useQueryClient();const [view,setView]=useState(sku?'all':'attention');const [q,setQ]=useState('');const [edit,setEdit]=useState<Item|null>(null);
 const query=useQuery({queryKey:['specs'],queryFn:()=>api<Data>('/v2/products/specs')});
 const header=<EntityHeader title="Пищевая информация" description="Состав, аллергены, КБЖУ на 100 г, вес, срок годности, хранение и производитель — то, что попадает на упаковку и в карточку"/>;
 if(query.isPending)return <>{header}{sku&&<ProductScope sku={sku}/>}{!sku&&<ProductGuide section="specs"/>}<Skeleton/></>;
 if(!query.data)return <>{header}{sku&&<ProductScope sku={sku}/>}{!sku&&<ProductGuide section="specs"/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data,selected=scopedItems(all.items,sku);
 const d={...all,items:selected,summary:sku?stateCounts(selected,Object.keys(all.summary) as Item['state'][]):all.summary},s=d.summary;
 const groups:[string,string,(i:Item)=>boolean][]=[['attention','Нужно дозаполнить',i=>i.state!=='complete'],['complete','Заполнено',i=>i.state==='complete'],['all','Все',()=>true]];
 const shown=d.items.filter(i=>!sku||i.sku_id===sku).filter(groups.find(g=>g[0]===view)![2]).filter(i=>textMatches(q,i.name,i.code,i.category,(i.allergens??[]).join(' ')));
 return <>{header}{sku&&<ProductScope sku={sku}/>}{!sku&&<ProductGuide section="specs"/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <div data-ui="metrics" className={workspace.metrics}><article data-bad={s.empty>0} data-help-anchor><span>Не заполнено<ContextHelp help={{id:'products-specs.fact-c280c40d',context:{...responseHelpContext(d),value:s.empty,unit:'number'}}}/></span><strong data-ui="metric-value">{s.empty}</strong></article><article data-warn={s.partial>0} data-help-anchor><span>Частично<ContextHelp help={{id:'products-specs.fact-804e2540',context:{...responseHelpContext(d),value:s.partial,unit:'number'}}}/></span><strong data-ui="metric-value">{s.partial}</strong></article>
   <article data-warn={s.unconfirmed>0} data-help-anchor><span>Ждёт подтверждения<ContextHelp help={{id:'products-specs.fact-7ac8761f',context:{...responseHelpContext(d),value:s.unconfirmed,unit:'number'}}}/></span><strong data-ui="metric-value">{s.unconfirmed}</strong></article><article data-help-anchor><span>Заполнено<ContextHelp help={{id:'products-specs.fact-0a8462df',context:{...responseHelpContext(d),value:s.complete,unit:'number'}}}/></span><strong data-ui="metric-value">{s.complete}</strong></article></div>
  <ListToolbar label="Поиск товара" placeholder="Товар, артикул, категория или аллерген" search={q} onSearch={setQ} view={view} onView={setView} views={groups.map(([key,title,match])=>[key,title,d.items.filter(match).length])} shown={shown.length} total={d.items.length} initialView={sku?'all':'attention'} reset={()=>{setQ('');setView(sku?'all':'attention')}}/>
  {sku&&<p className="fat-muted">Показан один товар · <Link className="fat-link" href="/products/specs">все товары</Link></p>}
  <p className="fat-muted">Данные берите с упаковки или из технических условий производителя. «Подтверждаю» ставит тот, кто сверил данные с источником, — без этого информация считается черновой.</p>
  {shown.length?<ul className={list.list}>{shown.map(i=>{const [label,tone]=STATE[i.state];return <li key={i.sku_id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/products/'+i.sku_id}><strong>{i.name}</strong></Link><Badge tone={tone}>{label}</Badge>{i.energy_gap!==null&&i.energy_gap>15&&<Badge tone="warning">Энергия не сходится с БЖУ</Badge>}</div>
   <small className={list.meta}><span>{i.code}</span><span>{i.category}</span>{i.net_weight_g&&<span>{Number(i.net_weight_g)} г</span>}{i.shelf_life_days&&<span>годен {i.shelf_life_days} дн.</span>}</small><small className={list.meta}>Аллергены: {i.allergens===null?'не указаны':i.allergens.length?i.allergens.join(', '):'нет'}</small>
   {(i.energy_kcal!==null||i.protein_g!==null)&&<small className={own.counts}><span>На 100 г: <b>{i.energy_kcal??'—'}</b> ккал</span><span>Б <b>{i.protein_g??'—'}</b></span><span>Ж <b>{i.fat_g??'—'}</b></span><span>У <b>{i.carbs_g??'—'}</b></span></small>}
   {i.missing_names.length>0&&i.state!=='empty'&&<p className={list.next}>Не хватает: {i.missing_names.join(', ')}</p>}
  </div><div className={list.actions}>{d.can.write&&<Button variant={i.state==='complete'?'secondary':'primary'} onClick={()=>setEdit(i)}>{i.state==='empty'?'Заполнить':'Изменить'}</Button>}</div></li>;})}</ul>
   :<EmptyState title={!d.items.length?(sku?'Товар не найден':'Товаров пока нет'):q.trim()?'Товары не найдены':view==='attention'?'Дозаполнять нечего':'Заполненных товаров пока нет'} description={!d.items.length?'Откройте каталог и проверьте доступные товары.':q.trim()?'Измените запрос или снимите фильтр состояния.':'Посмотрите все товары и их пищевую информацию.'} action={d.items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all')}}>Показать все товары</Button>:<Link className="fat-button fat-button-secondary" href="/products">Открыть каталог</Link>}/>}
  <Dialog open={!!edit} onOpenChange={o=>{if(!o)setEdit(null);}} title={'Пищевая информация · '+(edit?.name??'')}>{edit&&<Editor item={edit} data={d} done={()=>{setEdit(null);void invalidateProductFacts(client,edit!.sku_id);}}/>}</Dialog>
 </>;}
const text=(x:string|number|null|undefined)=>x==null?'':String(x);
function Editor({item,data,done}:{item:Item;data:Data;done:()=>void}){
 const from=(i:Values)=>({ingredients:text(i.ingredients),allergens:i.allergens??[],energy_kcal:text(i.energy_kcal),protein_g:text(i.protein_g),fat_g:text(i.fat_g),carbs_g:text(i.carbs_g),net_weight_g:text(i.net_weight_g),
  shelf_life_days:text(i.shelf_life_days),storage:text(i.storage),manufacturer_name:text(i.manufacturer_name),manufacturer_address:text(i.manufacturer_address),source_note:text(i.source_note),facts_confirmed:i.facts_confirmed,none:Array.isArray(i.allergens)&&i.allergens.length===0});
 const [v,setV]=useState(()=>from(item));const [other,setOther]=useState('');
 const set=(k:'ingredients'|'energy_kcal'|'protein_g'|'fat_g'|'carbs_g'|'net_weight_g'|'shelf_life_days'|'storage'|'manufacturer_name'|'manufacturer_address'|'source_note')=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value,facts_confirmed:false});
 const toggle=(a:string)=>setV({...v,none:false,facts_confirmed:false,allergens:v.allergens.includes(a)?v.allergens.filter(x=>x!==a):[...v.allergens,a]});
 const warn=check(v),calc=energy(v.protein_g,v.fat_g,v.carbs_g),numericErrors=numberProblems(v),badNumbers=Object.keys(numericErrors).length>0;
 const required:[string,boolean][]=[['состав',!!v.ingredients.trim()],['аллергены',v.none||v.allergens.length>0],['энергия',!!v.energy_kcal.trim()],['белки',!!v.protein_g.trim()],['жиры',!!v.fat_g.trim()],['углеводы',!!v.carbs_g.trim()],['вес',!!v.net_weight_g.trim()],['срок годности',!!v.shelf_life_days.trim()],['хранение',!!v.storage.trim()],['производитель',!!v.manufacturer_name.trim()],['адрес производителя',!!v.manufacturer_address.trim()],['источник',!!v.source_note.trim()]];
 const missing=required.filter(([,ok])=>!ok).map(([label])=>label),canConfirm=!badNumbers&&!missing.length;
 const donors=data.items.filter(i=>i.sku_id!==item.sku_id&&i.state!=='empty');
 const num=(x:string)=>x.trim()===''?null:x.trim().replace(',','.');
 const save=useMutation({mutationFn:()=>api('/food-specs/'+item.sku_id,'PUT',{version:item.version,ingredients:v.ingredients.trim()||null,allergens:v.none?[]:v.allergens.length?v.allergens:null,
  energy_kcal:num(v.energy_kcal),protein_g:num(v.protein_g),fat_g:num(v.fat_g),carbs_g:num(v.carbs_g),net_weight_g:num(v.net_weight_g),shelf_life_days:v.shelf_life_days.trim()?Number(v.shelf_life_days):null,
  storage:v.storage.trim()||null,manufacturer_name:v.manufacturer_name.trim()||null,manufacturer_address:v.manufacturer_address.trim()||null,source_note:v.source_note.trim()||null,facts_confirmed:v.facts_confirmed}),onSuccess:done});
 const extra=[...new Set([...data.allergens,...v.allergens])].filter(a=>!COMMON.includes(a));
 return <GuardedForm draft={{v,other}} busy={save.isPending} error={save.error} reviewHref={"/products/specs?sku="+item.sku_id} className={own.form} onSubmit={e=>{e.preventDefault();if(!badNumbers)return save.mutateAsync();}}>
  {donors.length>0&&<div className={own.tools}><Select label="Скопировать с товара" value={other} onChange={e=>setOther(e.target.value)}><option value="">Выберите похожий товар</option>{donors.map(i=><option key={i.sku_id} value={i.sku_id}>{i.name}</option>)}</Select>
   <Button type="button" variant="secondary" disabled={!other} onClick={()=>{const src=data.items.find(i=>i.sku_id===other);if(src)setV({...from(src),net_weight_g:v.net_weight_g||text(src.net_weight_g),facts_confirmed:false});}}>Скопировать</Button></div>}
  <HelpHeading as="h3" help={{id:'products-specs.b987be21'}}>Состав и аллергены</HelpHeading><label>Состав<textarea rows={3} value={v.ingredients} onChange={set('ingredients')} maxLength={4000} placeholder="Как на упаковке, по убыванию доли"/></label>
  <fieldset className={own.part}><legend>Аллергены</legend><div className={own.chipsRow}>{[...COMMON,...extra].map(a=><label key={a} className={own.check}><input type="checkbox" checked={v.allergens.includes(a)} onChange={()=>toggle(a)}/>{a}</label>)}</div>
   <label className={own.check}><input type="checkbox" checked={v.none} onChange={e=>setV({...v,none:e.target.checked,allergens:e.target.checked?[]:v.allergens,facts_confirmed:false})}/>Аллергенов нет</label></fieldset>
  <fieldset className={own.part}><legend>На 100 г продукта</legend><div className={own.four}>
   <label>Энергия, ккал<input inputMode="decimal" value={v.energy_kcal} onChange={set('energy_kcal')}/></label><label>Белки, г<input inputMode="decimal" value={v.protein_g} onChange={set('protein_g')}/></label>
   <label>Жиры, г<input inputMode="decimal" value={v.fat_g} onChange={set('fat_g')}/></label><label>Углеводы, г<input inputMode="decimal" value={v.carbs_g} onChange={set('carbs_g')}/></label></div>
   {calc!==null&&<p className="fat-muted">По БЖУ получается {calc} ккал. {!v.energy_kcal&&<button type="button" className={"fat-link-button "+(own.link)} onClick={()=>setV({...v,energy_kcal:String(calc),facts_confirmed:false})}>Подставить</button>}</p>}</fieldset>
  {warn.map(w=><p key={w} className={own.warn}>{w}</p>)}
  <HelpHeading as="h3" help={{id:'products-specs.2205618a'}}>Упаковка и хранение</HelpHeading><div className={styles.pair}><label>Вес нетто, г<input inputMode="decimal" value={v.net_weight_g} onChange={set('net_weight_g')}/></label><label>Срок годности, дней<input type="number" min={1} max={3650} value={v.shelf_life_days} onChange={set('shelf_life_days')}/></label></div>
  <label>Условия хранения<input value={v.storage} onChange={set('storage')} maxLength={2000} placeholder="Например: при температуре от +5 до +25 °C"/></label>
  <HelpHeading as="h3" help={{id:'products-specs.3d1e69ec'}}>Производитель и подтверждение</HelpHeading><div className={styles.pair}><label>Производитель<input value={v.manufacturer_name} onChange={set('manufacturer_name')} maxLength={300}/></label><label>Адрес производителя<input value={v.manufacturer_address} onChange={set('manufacturer_address')} maxLength={1000}/></label></div>
  <label>Откуда данные<input value={v.source_note} onChange={set('source_note')} maxLength={2000} placeholder="Например: ТУ производителя, фото упаковки от 10.10"/></label>
  {Object.values(numericErrors).map(message=><p key={message} className={own.warn} role="alert">{message}</p>)}{missing.length>0&&<p className="fat-muted">Для подтверждения заполните: {missing.join(', ')}. Сейчас можно сохранить черновик.</p>}<label className={own.check}><input type="checkbox" checked={v.facts_confirmed} disabled={!v.facts_confirmed&&!canConfirm} onChange={e=>{if(!e.target.checked||canConfirm)setV({...v,facts_confirmed:e.target.checked})}}/>Подтверждаю: лично сверил данные с указанным источником</label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||badNumbers}>Сохранить{v.facts_confirmed?' и подтвердить':' черновик'}</Button></GuardedForm>;}
