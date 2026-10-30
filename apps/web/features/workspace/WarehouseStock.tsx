'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useMemo,useState,type ReactNode} from 'react';
import {TriangleAlert,Upload} from 'lucide-react';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Button,ErrorState,EmptyState,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {SupplySkeleton} from './SupplyTiles';
import compact from './StockList.module.css';
import {SearchInput} from '../../ui/SearchInput';
import styles from './Supply.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Product={code:string;name_1c:string;sku:{id:string;name:string;status:string;stock:number}|null;total:string;warehouses:Record<string,string>};
type Overview={snapshot:{id:string;as_of:string;source:string;filename:string;author:string;loaded_at:string;total:string;warnings:string[]}|null;warehouses:{name:string;total:string;articles:number}[];products:Product[];
 history:{id:string;as_of:string;source:string;filename:string;rows:number;total:string;author:string;loaded_at:string}[]};
type Report={as_of:string;rows:number;articles:number;total:string;warehouses:{name:string;rows:number;total:string}[];matched:number;unmatched:{code:string;name:string;quantity:string}[];
 changes:{code:string;name:string;before:number;after:number}[];zeroed:number;warnings:string[];dry_run:boolean;unchanged:boolean};
const SOURCE:Record<string,string>={file:'файл',api:'API',integration:'1С напрямую'};
const date=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
const base64=(f:File)=>new Promise<string>((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(String(r.result).split(',')[1]??'');r.onerror=()=>fail(r.error);r.readAsDataURL(f);});
/** Own warehouse stock from the 1C report «Ведомость по товарам на складах», matched to catalog products by article. */
/** Table columns, one per 1C warehouse; the totals row sums the rows left after the search and the filter. */
function stockColumns(warehouses:string[]):ColumnDef<Product>[]{const sum=(rows:{original:Product}[],value:(p:Product)=>string|undefined)=>number(rows.reduce((t,r)=>t+Number(value(r.original)??0),0));return [
 {id:'code',header:'Артикул',accessorKey:'code',meta:{help:{id:'workspace-warehouse-stock.049d1a26'}},footer:'Итого'},
 {id:'name_1c',header:'Номенклатура 1С',accessorKey:'name_1c',meta:{help:{id:'workspace-warehouse-stock.15040777'}}},
 {id:'sku',header:'Товар в справочнике',accessorFn:p=>p.sku?.name??'',meta:{help:{id:'workspace-warehouse-stock.a6520961'}},cell:({row:{original:p}})=>p.sku?<><Link className="fat-link" href={'/products/'+p.sku.id+'/stock'}>{p.sku.name}</Link>{p.sku.status==='archived'&&<span className="fat-muted"> · в архиве</span>}</>:<span className={compact.unknown}>нет в справочнике</span>},
 ...warehouses.map(w=>({id:'w-'+w,header:w,accessorFn:(p:Product)=>Number(p.warehouses[w]??0),meta:{numeric:true},cell:({row:{original:p}}:{row:{original:Product}})=>p.warehouses[w]?number(p.warehouses[w]):'—',footer:({table}:{table:{getFilteredRowModel:()=>{rows:{original:Product}[]}}})=>sum(table.getFilteredRowModel().rows,p=>p.warehouses[w])}) satisfies ColumnDef<Product>),
 {id:'total',header:'Итого',accessorFn:p=>Number(p.total),meta:{numeric:true,help:{id:'workspace-warehouse-stock.d27a4757'}},cell:({row:{original:p}})=><strong>{number(p.total)}</strong>,footer:({table})=>sum(table.getFilteredRowModel().rows,p=>p.total)},
];}
export function WarehouseStock(){const user=useSession(),path=usePathname(),client=useQueryClient();const write=user.permissions.includes('catalog.write');
 const [filter,setFilter]=useState<'all'|'linked'|'unknown'>('all'),[q,setQ]=useState('');const [file,setFile]=useState<{name:string;data:string}|null>(null);
 const query=useQuery({queryKey:['supply-warehouse'],queryFn:()=>api<Overview>('/v2/supply/warehouse')});
 const check=useMutation({mutationFn:(f:{name:string;data:string})=>api<Report>('/v2/supply/warehouse/file','POST',{filename:f.name,content_base64:f.data,dry_run:true})});
 const load=useMutation({mutationFn:()=>api<Report>('/v2/supply/warehouse/file','POST',{filename:file!.name,content_base64:file!.data,dry_run:false}),
  onSuccess:()=>{setFile(null);check.reset();void client.invalidateQueries({queryKey:['supply-warehouse']});}});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const data=query.data;
 const rows=useMemo(()=>{return (data?.products??[]).filter(p=>(filter==='all'||(filter==='linked')===Boolean(p.sku))&&textMatches(q,p.code,p.name_1c,p.sku?.name));},[data,filter,q]);
 const head=(primary?:ReactNode)=><EntityHeader title="Свой склад (1С)" description="Остатки из 1С по складам, сопоставленные с товарами по артикулу" primary={primary}/>,header=head();
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><SupplySkeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const pick=async(f:File|undefined)=>{if(!f)return;load.reset();const next={name:f.name,data:await base64(f)};setFile(next);check.mutate(next);};
 const report=check.data,linked=data.products.filter(p=>p.sku).length;
 const how=<p className="fat-muted">В 1С сформируйте «Ведомость по товарам на складах» с группировкой Склад → Номенклатура.Артикул → Номенклатура и сохраните как Excel (.xls или .xlsx). Подойдёт и текст отчёта (.txt). Каждая загрузка — полный снимок на дату: товар, которого нет в новом отчёте, получает нулевой остаток.</p>;
 const picker=(label:string,primary:boolean)=><label className={'fat-button '+(primary?'fat-button-primary':'fat-button-secondary')}><Upload size={16} aria-hidden="true"/>{label}<input className="fat-sr" type="file" accept=".xls,.xlsx,.txt,.csv,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/plain" onChange={e=>{void pick(e.target.files?.[0]);e.target.value='';}}/></label>;
 const progress=<>{check.isPending&&<p className="fat-muted">Проверяем файл…</p>}{check.error&&<ErrorState error={check.error}/>}{load.error&&<ErrorState error={load.error}/>}
  {load.data&&<p>Остатки на {date(load.data.as_of)} загружены: {number(load.data.matched)} товаров обновлено{load.data.unmatched.length?`, ${number(load.data.unmatched.length)} артикулов нет в справочнике`:''}.</p>}
  {report&&file&&<div>
   <p><b>{file.name}</b> · остатки на {date(report.as_of)} · {number(report.articles)} артикулов · {number(report.total)} шт.</p>
   <ul className="fat-list fat-compact">{report.warehouses.map(w=><li key={w.name}>{w.name}<small>{number(w.rows)} строк · {number(w.total)} шт.</small></li>)}</ul>
   <p>Найдено в справочнике: <b>{number(report.matched)}</b>. Нет в справочнике: <b>{number(report.unmatched.length)}</b>. Остаток изменится у {number(report.changes.length)} товаров{report.zeroed?`, из них ${number(report.zeroed)} пропали из отчёта и получат 0`:''}.</p>
   {report.warnings.map(w=><p className={styles.notice} key={w}><TriangleAlert size={17} aria-hidden="true"/>{w}</p>)}
   {report.unchanged?<p className="fat-muted">Этот отчёт уже загружен, изменений нет.</p>:<div className="fat-row"><Button disabled={load.isPending} onClick={()=>load.mutate()}>{load.isPending?'Загружаем…':'Загрузить остатки'}</Button><Button variant="secondary" onClick={()=>{setFile(null);check.reset();}}>Отмена</Button></div>}
  </div>}</>;
 const active=check.isPending||!!check.error||!!load.error||!!load.data||!!(report&&file);
 const upload=write&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'workspace-warehouse-stock.0ad260e6'}}>Загрузить остатки</HelpHeading>{how}{picker('Выбрать файл',false)}{progress}</section>;
 if(!data.snapshot)return <>{header}<Tabs active={path} items={tabs}/><div className={styles.workspace}>{upload}<EmptyState title="Остатки ещё не загружались" description="Загрузите ведомость из 1С или настройте отправку из 1С через API."/></div></>;
 const s=data.snapshot;
 return <>{head(write?picker('Загрузить из 1С',true):undefined)}<Tabs active={path} items={tabs}/><div className={styles.workspace}>
  <KpiRow visible={3} items={[{label:'Всего, шт.',help:{id:'workspace-warehouse-stock.05934804'},value:number(s.total),note:'на '+date(s.as_of)+' · '+data.warehouses.map(w=>w.name).join(', ')},{label:'Артикулов в 1С',help:{id:'workspace-warehouse-stock.6447196a'},value:number(data.products.length)},{label:'Нет в справочнике',help:{id:'workspace-warehouse-stock.5ccbb508'},value:number(data.products.length-linked),tone:data.products.length>linked?'amber':undefined}]}/>
  {write&&active&&<section className="fat-panel" aria-label="Загрузка остатков">{progress}</section>}
  {write&&<details className={compact.how}><summary>Как выгрузить остатки из 1С</summary>{how}</details>}
  <div className={styles.toolbar}><div><HelpHeading as="h2" help={{id:'workspace-warehouse-stock.5179979d'}} id="warehouse-title">Товары <span>{number(rows.length)}</span></HelpHeading><span className={styles.caption}>Остаток товара в справочнике — сумма по всем складам</span></div><SearchInput className={styles.search} label="Поиск товара" placeholder="Артикул или название" value={q} onValueChange={setQ}/></div>
  <div className={styles.filters} role="group" aria-label="Сопоставление">{([['all','Все',data.products.length],['linked','В справочнике',linked],['unknown','Нет в справочнике',data.products.length-linked]] as const).map(([value,label,count])=><button className="fat-control" key={value} type="button" aria-pressed={filter===value} onClick={()=>setFilter(value)}>{label}<span>{number(count)}</span></button>)}</div>
  <ListCount shown={rows.length} total={data.products.length}/>
  {rows.length?<section className="fat-panel fat-flush" aria-labelledby="warehouse-title"><DataTable data={rows} columns={stockColumns(data.warehouses.map(w=>w.name))} label="Остатки по складам" stickyColumn="code"/></section>
  :<EmptyState title="Нет товаров по фильтру" description="Попробуйте другое название или вернитесь ко всем товарам." action={<Button variant="secondary" onClick={()=>{setQ('');setFilter('all');}}>Сбросить поиск и фильтр</Button>}/>}
  <p className={styles.footnote}>Загружено {timestamp(s.loaded_at)} · {SOURCE[s.source]??s.source}{s.filename?` «${s.filename}»`:''}. Сопоставление — по артикулу 1С и коду товара. Артикулы, которых нет в справочнике, хранятся и сопоставятся сами, когда товар с таким кодом появится. {user.permissions.includes('integrations.read')&&<>1С может отправлять остатки сама — ключ и инструкция в <Link className="fat-link" href="/settings/onec">Настройках</Link>.</>}{data.history.length>1&&<> Предыдущие загрузки: {data.history.slice(1,4).map(h=>`${date(h.as_of)} (${number(h.total)} шт.)`).join(', ')}.</>}</p>
  {s.warnings.map(w=><p className={styles.notice} key={w}><TriangleAlert size={17} aria-hidden="true"/>{w}</p>)}
 </div></>;
}
